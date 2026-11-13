"""OpenAPI-based authentication detection and credential helpers for no-config scans."""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import re
import unittest.mock
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any, Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urljoin, urlsplit
from urllib.request import Request, urlopen

from psycopg import sql

from writeskew.core.models import IdentityMode, Route
from writeskew.discovery.openapi import resolve_schema, routes_from_openapi

HTTP_METHODS = frozenset({"get", "put", "post", "delete", "options", "head", "patch", "trace"})
SIGNUP_PATHS_PRIORITY = ("/signup", "/register", "/users")
SIGNUP_SEGMENTS_PRIORITY = ("signup", "register", "users")
KNOWN_SIGNUP_FIELDS = frozenset({"email", "password", "name", "full_name", "username"})

DEFAULT_HTTP_TIMEOUT = 5.0
HASH_PREFIX_LENGTH = 16
DEFAULT_PBKDF2_ITERATIONS = 29_000

PASSWORD_COLUMN_PRIORITY = ("hashed_password", "password_hash", "password")
BOOL_TRUE_DEFAULTS = frozenset({"is_active", "active", "is_verified", "verified"})
BOOL_FALSE_DEFAULTS = frozenset({"is_superuser", "is_admin", "superuser"})

_PLACEHOLDER_EXACT = frozenset(
    {
        "changeme",
        "change-me",
        "change_me",
        "replace-me",
        "replace_me",
        "replaceme",
        "todo",
        "fixme",
        "secret",
        "example",
        "sample",
        "dummy",
        "none",
        "null",
        "your-api-key",
        "your_api_key",
        "your-key-here",
        "your_key_here",
        "your-token-here",
        "your_token_here",
        "put-your-key-here",
        "insert-key-here",
    }
)
_PLACEHOLDER_PREFIXES = ("your-", "your_", "put-your", "put_your", "enter-", "enter_", "insert-")
_SECRET_VAR_KEYWORDS = ("KEY", "TOKEN", "SECRET", "API")

_ENV_LINE_RE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$")
_WSHEX_RE = re.compile(r"WSHEX:([0-9a-fA-F]*)")


class OpenAPIUnavailableError(Exception):
    """Raised when the target OpenAPI specification cannot be fetched or parsed."""


class HostMismatchError(ValueError):
    """Raised when an HTTP request targets a host or scheme other than base_url."""


class DetectedAuthKind(StrEnum):
    """Authentication mechanism inferred from an OpenAPI specification."""

    NONE = "none"
    OAUTH2_PASSWORD = "oauth2-password"
    API_KEY = "api-key"
    UNSUPPORTED = "unsupported"


class HashScheme(StrEnum):
    """Supported password hash formats for direct database seeding fallback."""

    DJANGO_PBKDF2_SHA256 = "pbkdf2_sha256"
    PASSLIB_PBKDF2_SHA256 = "passlib_pbkdf2_sha256"


@dataclass(frozen=True)
class HttpResponse:
    """Minimal HTTP response returned by HttpRequester callables."""

    status: int
    body: bytes
    headers: dict[str, str] = field(default_factory=dict)

    def text(self) -> str:
        """Decode body bytes as UTF-8 with replacement on invalid bytes."""
        return self.body.decode("utf-8", errors="replace")

    def json(self) -> Any:
        """Parse the response body as JSON."""
        return json.loads(self.body.decode("utf-8"))


class HttpRequester(Protocol):
    """Callable interface for sandbox HTTP requests (stdlib urllib or test doubles)."""

    def __call__(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        body: bytes | None = None,
        timeout: float = DEFAULT_HTTP_TIMEOUT,
    ) -> HttpResponse: ...


@dataclass(frozen=True)
class SignupRouteSpec:
    """A usable JSON sign-up endpoint discovered in OpenAPI."""

    method: str
    path: str
    url: str
    fields: tuple[str, ...]


@dataclass(frozen=True)
class DetectedAuth:
    """Result of analyzing an OpenAPI specification for authentication handling."""

    kind: DetectedAuthKind
    scheme_name: str | None = None
    token_url: str | None = None
    signup_route: SignupRouteSpec | None = None
    signup_note: str | None = None
    api_key_header: str | None = None
    reason: str = ""


@dataclass(frozen=True)
class GeneratedCredentials:
    """Deterministic throwaway credentials for a synthetic test user."""

    index: int
    email: str
    username: str
    name: str
    password: str


@dataclass(frozen=True)
class ColumnMeta:
    """Metadata describing a column on public.users."""

    name: str
    data_type: str
    is_nullable: bool
    has_default: bool
    is_identity: bool


def is_same_host_url(base_url: str, target_url: str) -> bool:
    """Return True if target_url shares scheme and netloc with base_url."""
    base = urlsplit(base_url)
    target = urlsplit(target_url)
    return (
        bool(base.scheme)
        and bool(base.netloc)
        and target.scheme.lower() == base.scheme.lower()
        and target.netloc.lower() == base.netloc.lower()
    )


def resolve_same_host_url(base_url: str, target_url: str) -> tuple[str | None, str | None]:
    """Resolve a URL relative to base_url and verify it stays on the same host and scheme.

    Returns:
        ``(resolved_url, error_reason)``. ``resolved_url`` is None on external or invalid URLs.
    """
    cleaned = target_url.strip()
    if not cleaned:
        return None, "Empty URL in OpenAPI auth definition."

    base = urlsplit(base_url)
    if base.scheme.lower() not in ("http", "https") or not base.netloc:
        return None, f"Invalid sandbox base_url '{base_url}'."

    parsed = urlsplit(cleaned)
    if parsed.scheme or parsed.netloc:
        if not is_same_host_url(base_url, cleaned):
            host_label = parsed.netloc or parsed.scheme
            return (
                None,
                f"URL '{cleaned}' targets external host '{host_label}' "
                f"(sandbox target is '{base.netloc}').",
            )
        normalized = parsed._replace(fragment="").geturl()
        return normalized, None

    base_for_join = base_url if base_url.endswith("/") else f"{base_url}/"
    joined = urljoin(base_for_join, cleaned)
    joined_parts = urlsplit(joined)
    if not is_same_host_url(base_url, joined):
        return (
            None,
            f"Resolved URL '{joined}' leaves sandbox host '{base.netloc}'.",
        )
    return joined_parts._replace(fragment="").geturl(), None


def urllib_http_request(
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    body: bytes | None = None,
    timeout: float = DEFAULT_HTTP_TIMEOUT,
) -> HttpResponse:
    """Perform an HTTP request using Python's stdlib urllib with an explicit timeout."""
    parsed = urlsplit(url)
    if parsed.scheme.lower() not in ("http", "https"):
        raise HostMismatchError(f"Unsupported URL scheme in '{url}'.")

    req = Request(url, data=body, method=method.upper())
    for key, value in (headers or {}).items():
        req.add_header(key, value)

    try:
        with urlopen(req, timeout=timeout) as resp:
            resp_headers = {k.lower(): v for k, v in resp.headers.items()}
            return HttpResponse(status=int(resp.status), body=resp.read(), headers=resp_headers)
    except HTTPError as exc:
        err_body = exc.read() if exc.fp is not None else b""
        err_headers = {k.lower(): v for k, v in exc.headers.items()} if exc.headers else {}
        return HttpResponse(status=int(exc.code), body=err_body, headers=err_headers)


_DRIVER_HTTP_SCRIPT = """
import base64, json, sys, urllib.error, urllib.request
payload = json.loads(sys.stdin.read())
body = base64.b64decode(payload["body_b64"]) if payload.get("body_b64") else None
req = urllib.request.Request(payload["url"], data=body, method=payload["method"])
for k, v in (payload.get("headers") or {}).items():
    req.add_header(k, v)
try:
    with urllib.request.urlopen(req, timeout=float(payload.get("timeout", 5.0))) as r:
        out = {
            "ok": True,
            "status": int(r.status),
            "body_b64": base64.b64encode(r.read()).decode("ascii"),
            "headers": {k.lower(): v for k, v in r.headers.items()},
        }
except urllib.error.HTTPError as e:
    err_bytes = e.read() if e.fp is not None else b""
    out = {
        "ok": True,
        "status": int(e.code),
        "body_b64": base64.b64encode(err_bytes).decode("ascii"),
        "headers": {k.lower(): v for k, v in e.headers.items()} if e.headers else {},
    }
except Exception as exc:
    out = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
print(json.dumps(out))
""".strip()


def make_driver_http_requester(sandbox: Any) -> HttpRequester:
    """Build an HttpRequester that executes requests inside DockerSandbox's driver container."""

    def _request(
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        body: bytes | None = None,
        timeout: float = DEFAULT_HTTP_TIMEOUT,
    ) -> HttpResponse:
        request_payload = {
            "method": method.upper(),
            "url": url,
            "headers": headers or {},
            "body_b64": base64.b64encode(body).decode("ascii") if body is not None else None,
            "timeout": timeout,
        }
        wrapper = (
            "import io, sys\n"
            + f"_req = {json.dumps(json.dumps(request_payload))}\n"
            + f"_code = {json.dumps(_DRIVER_HTTP_SCRIPT)}\n"
            + "sys.stdin = io.StringIO(_req)\n"
            + "exec(_code)\n"
        )
        proc = sandbox.exec_in_service(
            "driver",
            ["python", "-"],
            check=False,
            capture_output=True,
            input_data=wrapper,
        )
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()
            raise OSError(f"Driver HTTP execution failed: {detail}")
        try:
            result = json.loads((proc.stdout or "").strip())
        except json.JSONDecodeError as exc:
            raise OSError(f"Invalid response from driver HTTP helper: {exc}") from exc
        if not isinstance(result, dict) or not result.get("ok"):
            raise OSError(str((result or {}).get("error", "Unknown driver HTTP error")))
        return HttpResponse(
            status=int(result["status"]),
            body=base64.b64decode(result.get("body_b64") or ""),
            headers={str(k).lower(): str(v) for k, v in (result.get("headers") or {}).items()},
        )

    return _request


def resolve_http_requester(
    sandbox: Any,
    http_requester: HttpRequester | None = None,
) -> HttpRequester | None:
    """Choose the appropriate HttpRequester for a sandbox, or None if unavailable.

    Returns None for unconfigured mocks whose ``base_url`` is not a real string.
    """
    if http_requester is not None:
        return http_requester

    base_url = getattr(sandbox, "base_url", None)
    if not isinstance(base_url, str) or not base_url.strip():
        return None

    exec_in_service = getattr(sandbox, "exec_in_service", None)
    if callable(exec_in_service) and not isinstance(exec_in_service, unittest.mock.Base):
        return make_driver_http_requester(sandbox)

    return urllib_http_request


def fetch_openapi_via(
    base_url: str,
    http_requester: HttpRequester,
    *,
    timeout: float = DEFAULT_HTTP_TIMEOUT,
) -> dict[str, Any]:
    """Fetch and decode /openapi.json via http_requester, validating host safety."""
    openapi_url, err = resolve_same_host_url(base_url, "/openapi.json")
    if openapi_url is None:
        raise OpenAPIUnavailableError(err or "Could not build /openapi.json URL.")

    try:
        resp = http_requester("GET", openapi_url, timeout=timeout)
    except (OSError, URLError, TimeoutError, ValueError) as exc:
        raise OpenAPIUnavailableError(f"Failed to fetch {openapi_url}: {exc}") from exc

    if resp.status != 200:
        raise OpenAPIUnavailableError(f"{openapi_url} returned HTTP {resp.status}.")

    try:
        spec = resp.json()
    except (ValueError, UnicodeDecodeError) as exc:
        raise OpenAPIUnavailableError(f"{openapi_url} returned invalid JSON: {exc}") from exc

    if not isinstance(spec, dict):
        raise OpenAPIUnavailableError(f"{openapi_url} did not return a JSON object.")

    return spec


def _collect_referenced_schemes(spec: dict[str, Any]) -> list[str]:
    """Collect deduplicated security scheme names actively referenced by operations."""
    global_security = spec.get("security")
    paths = spec.get("paths") or {}
    if not isinstance(paths, dict):
        paths = {}

    seen: set[str] = set()
    ordered: list[str] = []
    found_operations = False

    def _add_from_security_list(sec_list: Any) -> None:
        if not isinstance(sec_list, list):
            return
        for req in sec_list:
            if not isinstance(req, dict):
                continue
            for name in req:
                if isinstance(name, str) and name not in seen:
                    seen.add(name)
                    ordered.append(name)

    for path_item in paths.values():
        if not isinstance(path_item, dict):
            continue
        for method_name, op in path_item.items():
            if method_name.lower() not in HTTP_METHODS or not isinstance(op, dict):
                continue
            found_operations = True
            effective = op.get("security", global_security)
            _add_from_security_list(effective)

    if not found_operations:
        _add_from_security_list(global_security)

    return ordered


def _merge_object_schema(schema: Any, spec: dict[str, Any]) -> dict[str, Any] | None:
    """Resolve $ref and flatten single-level allOf object schemas."""
    resolved = resolve_schema(schema, spec)
    if not isinstance(resolved, dict):
        return None
    if "allOf" in resolved and isinstance(resolved["allOf"], list):
        merged_props: dict[str, Any] = {}
        merged_req: list[str] = []
        for sub in resolved["allOf"]:
            sub_resolved = _merge_object_schema(sub, spec)
            if not sub_resolved:
                continue
            props = sub_resolved.get("properties")
            if isinstance(props, dict):
                merged_props.update(props)
            req = sub_resolved.get("required")
            if isinstance(req, list):
                merged_req.extend(str(r) for r in req)
        base_props = resolved.get("properties")
        if isinstance(base_props, dict):
            merged_props.update(base_props)
        base_req = resolved.get("required")
        if isinstance(base_req, list):
            merged_req.extend(str(r) for r in base_req)
        return {
            **resolved,
            "type": "object",
            "properties": merged_props,
            "required": list(dict.fromkeys(merged_req)),
        }
    return resolved


def _signup_candidate_rank(path: str) -> tuple[int, int, str] | None:
    """Score a route path if it matches (/signup, /register, /users) or suffix thereof."""
    normalized = "/" + path.strip().strip("/")
    if not normalized or "{" in normalized or "}" in normalized:
        return None
    if normalized in SIGNUP_PATHS_PRIORITY:
        return (0, SIGNUP_PATHS_PRIORITY.index(normalized), normalized)
    segments = [seg.lower() for seg in normalized.split("/") if seg]
    if segments and segments[-1] in SIGNUP_SEGMENTS_PRIORITY:
        return (1, SIGNUP_SEGMENTS_PRIORITY.index(segments[-1]), normalized)
    return None


def find_signup_route(
    spec: dict[str, Any],
    base_url: str,
) -> tuple[SignupRouteSpec | None, str | None]:
    """Find a usable POST sign-up route accepting email + password JSON fields.

    Returns:
        ``(SignupRouteSpec, note)`` where ``note`` explains why candidates were skipped if None.
    """
    try:
        routes: list[Route] = routes_from_openapi(spec)
    except Exception as exc:
        return None, f"Could not inspect routes for sign-up discovery: {exc}"

    candidates: list[tuple[tuple[int, int, str], Route]] = []
    for route in routes:
        if route.method.upper() != "POST" or route.path_params:
            continue
        rank = _signup_candidate_rank(route.path)
        if rank is not None:
            candidates.append((rank, route))

    candidates.sort(key=lambda item: item[0])
    rejection_notes: list[str] = []

    for _, route in candidates:
        schema = _merge_object_schema(route.request_schema, spec)
        if not schema or not isinstance(schema.get("properties"), dict):
            rejection_notes.append(f"POST {route.path} has no object JSON request schema")
            continue
        props = schema["properties"]
        if "email" not in props or "password" not in props:
            rejection_notes.append(
                f"POST {route.path} schema lacks required 'email' and 'password' fields"
            )
            continue
        required = {str(r) for r in (schema.get("required") or [])}
        unknown_required = sorted(required - KNOWN_SIGNUP_FIELDS)
        if unknown_required:
            joined = ", ".join(unknown_required)
            rejection_notes.append(f"POST {route.path} requires unsupported field(s): {joined}")
            continue

        resolved_url, err = resolve_same_host_url(base_url, route.path)
        if resolved_url is None:
            rejection_notes.append(err or f"POST {route.path} could not resolve against base_url")
            continue

        field_order = ("email", "password", "name", "full_name", "username")
        fields = tuple(name for name in field_order if name in props)
        signup_spec = SignupRouteSpec(
            method="POST",
            path=route.path,
            url=resolved_url,
            fields=fields,
        )
        return signup_spec, None

    if rejection_notes:
        return None, "; ".join(rejection_notes)
    return None, "no POST /signup, /register, or /users route with email + password found"


def inspect_openapi_auth(spec: dict[str, Any], base_url: str) -> DetectedAuth:
    """Purely analyze an OpenAPI dict to determine how identities should be obtained."""
    referenced = _collect_referenced_schemes(spec)
    if not referenced:
        return DetectedAuth(
            kind=DetectedAuthKind.NONE,
            reason="No OpenAPI security scheme is referenced by any operation.",
        )

    components = spec.get("components")
    schemes = components.get("securitySchemes") if isinstance(components, dict) else None
    if not isinstance(schemes, dict):
        schemes = {}

    if len(referenced) > 1:
        names = ", ".join(referenced)
        return DetectedAuth(
            kind=DetectedAuthKind.UNSUPPORTED,
            scheme_name=referenced[0],
            reason=(
                f"Multiple OpenAPI security schemes referenced ({names}); add [auth] explicitly."
            ),
        )

    scheme_name = referenced[0]
    scheme_obj = schemes.get(scheme_name)
    if not isinstance(scheme_obj, dict):
        return DetectedAuth(
            kind=DetectedAuthKind.UNSUPPORTED,
            scheme_name=scheme_name,
            reason=(
                f"OpenAPI security scheme '{scheme_name}' is missing from "
                "components.securitySchemes."
            ),
        )

    scheme_type = str(scheme_obj.get("type") or "").strip()

    if scheme_type == "oauth2":
        flows = scheme_obj.get("flows")
        if not isinstance(flows, dict):
            return DetectedAuth(
                kind=DetectedAuthKind.UNSUPPORTED,
                scheme_name=scheme_name,
                reason=f"OAuth2 scheme '{scheme_name}' defines no flows.",
            )
        password_flow = flows.get("password")
        if not isinstance(password_flow, dict) or not password_flow.get("tokenUrl"):
            flow_names = ", ".join(sorted(str(k) for k in flows)) or "none"
            return DetectedAuth(
                kind=DetectedAuthKind.UNSUPPORTED,
                scheme_name=scheme_name,
                reason=(
                    f"OAuth2 scheme '{scheme_name}' uses unsupported flow(s) ({flow_names}); "
                    "only password flow with tokenUrl is supported."
                ),
            )

        raw_token_url = str(password_flow["tokenUrl"])
        token_url, url_err = resolve_same_host_url(base_url, raw_token_url)
        if token_url is None:
            return DetectedAuth(
                kind=DetectedAuthKind.UNSUPPORTED,
                scheme_name=scheme_name,
                reason=url_err or f"Invalid OAuth2 tokenUrl '{raw_token_url}'.",
            )

        signup_route, signup_note = find_signup_route(spec, base_url)
        return DetectedAuth(
            kind=DetectedAuthKind.OAUTH2_PASSWORD,
            scheme_name=scheme_name,
            token_url=token_url,
            signup_route=signup_route,
            signup_note=signup_note,
            reason=(
                f"Detected OAuth2 password flow '{scheme_name}' with tokenUrl '{raw_token_url}'."
            ),
        )

    if scheme_type == "apiKey":
        location = str(scheme_obj.get("in") or "").strip().lower()
        header_name = str(scheme_obj.get("name") or "").strip()
        if location != "header" or not header_name:
            return DetectedAuth(
                kind=DetectedAuthKind.UNSUPPORTED,
                scheme_name=scheme_name,
                reason=(
                    f"API key scheme '{scheme_name}' uses 'in={location or 'unknown'}'; "
                    "only header API keys are supported."
                ),
            )
        return DetectedAuth(
            kind=DetectedAuthKind.API_KEY,
            scheme_name=scheme_name,
            api_key_header=header_name,
            reason=f"Detected header API key scheme '{scheme_name}' ({header_name}).",
        )

    if scheme_type == "http":
        http_scheme = str(scheme_obj.get("scheme") or "unknown").strip()
        return DetectedAuth(
            kind=DetectedAuthKind.UNSUPPORTED,
            scheme_name=scheme_name,
            reason=(
                f"HTTP '{http_scheme}' security scheme '{scheme_name}' provides no tokenUrl; "
                "configure [auth] in writeskew.toml."
            ),
        )

    return DetectedAuth(
        kind=DetectedAuthKind.UNSUPPORTED,
        scheme_name=scheme_name,
        reason=(
            f"OpenAPI security scheme '{scheme_name}' of type '{scheme_type or 'unknown'}' "
            "is not supported without [auth]."
        ),
    )


def _strip_quotes_and_inline_comment(raw_val: str) -> str:
    """Parse an env assignment right-hand side, stripping quotes and unquoted comments."""
    val = raw_val.strip()
    if not val:
        return ""
    if val[0] in ('"', "'"):
        quote = val[0]
        end = val.find(quote, 1)
        if end != -1:
            return val[1:end]
        return val[1:].strip()
    if " #" in val:
        val = val.split(" #", 1)[0].rstrip()
    return val


def is_placeholder_secret(value: str) -> bool:
    """Return True when an env value looks unset or like a template placeholder."""
    stripped = value.strip()
    if not stripped:
        return True
    if (
        (stripped.startswith("<") and stripped.endswith(">"))
        or (stripped.startswith("${") and stripped.endswith("}"))
        or (stripped.startswith("{{") and stripped.endswith("}}"))
    ):
        return True
    lowered = stripped.lower()
    if lowered in _PLACEHOLDER_EXACT:
        return True
    if lowered.startswith(_PLACEHOLDER_PREFIXES):
        return True
    return len(set(lowered)) == 1 and lowered[0] in ("x", "*", "?", ".") and len(lowered) >= 3


def parse_env_example(text: str) -> dict[str, str]:
    """Parse a .env.example file into non-placeholder secret/key/token/API env vars."""
    parsed: dict[str, str] = {}
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        match = _ENV_LINE_RE.match(stripped)
        if not match:
            continue
        key = match.group(1)
        upper_key = key.upper()
        if not any(kw in upper_key for kw in _SECRET_VAR_KEYWORDS):
            continue
        value = _strip_quotes_and_inline_comment(match.group(2))
        if not is_placeholder_secret(value):
            parsed[key] = value
    return parsed


def load_env_example_keys(app_dir: Any) -> dict[str, str]:
    """Read ONLY <app_dir>/.env.example (never .env) for non-placeholder key/token values."""
    if app_dir is None or isinstance(app_dir, unittest.mock.Base):
        return {}
    try:
        candidate = Path(app_dir) / ".env.example"
        if not candidate.is_file():
            return {}
        return parse_env_example(candidate.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return {}


def pick_api_key_value(header_name: str, env_vars: dict[str, str]) -> str | None:
    """Select the API key value from parsed .env.example variables for a header name."""
    if not env_vars:
        return None
    upper_map = {k.upper(): v for k, v in env_vars.items() if not is_placeholder_secret(v)}
    if not upper_map:
        return None

    normalized_header = re.sub(r"[^A-Za-z0-9]+", "_", header_name.strip()).strip("_").upper()
    candidates = [normalized_header]
    if normalized_header.startswith("X_"):
        candidates.append(normalized_header[2:])
    candidates.extend(
        [
            "API_KEY",
            "APP_API_KEY",
            "SERVICE_API_KEY",
            "CLIENT_API_KEY",
            "X_API_KEY",
            "API_TOKEN",
        ]
    )
    for key in candidates:
        if key and key in upper_map:
            return upper_map[key]

    api_key_matches = [
        v for k, v in upper_map.items() if k.endswith("_API_KEY") or "APIKEY" in k or "API_KEY" in k
    ]
    if len(api_key_matches) == 1:
        return api_key_matches[0]
    return None


def derive_credentials(index: int, scope: str = "writeskew-v1") -> GeneratedCredentials:
    """Deterministically derive synthetic email, username, name, and password for user index."""
    if index < 0:
        raise ValueError(f"User index must be >= 0, got {index}")
    digest = hashlib.sha256(f"{scope}:{index}".encode()).hexdigest()
    return GeneratedCredentials(
        index=index,
        email=f"writeskew-user-{index}@example.com",
        username=f"writeskew_user_{index}",
        name=f"Writeskew User {index}",
        password=f"Ws!{digest[:20]}9aA",
    )


def build_signup_payload(creds: GeneratedCredentials, route: SignupRouteSpec) -> dict[str, str]:
    """Build JSON body for a sign-up request using only fields accepted by the route."""
    values = {
        "email": creds.email,
        "password": creds.password,
        "name": creds.name,
        "full_name": creds.name,
        "username": creds.username,
    }
    return {field_name: values[field_name] for field_name in route.fields if field_name in values}


def _ab64_encode(data: bytes) -> str:
    """Encode bytes using Passlib's adapted base64 alphabet ('.' for '+', no '=' padding)."""
    return base64.b64encode(data).decode("ascii").rstrip("=").replace("+", ".")


def detect_hash_scheme(prefix: str) -> tuple[HashScheme | None, str | None]:
    """Identify a supported password hash scheme from at most a 16-char DB prefix.

    Returns:
        ``(HashScheme, None)`` when supported, or ``(None, reason)`` otherwise.
    """
    sample = prefix[:HASH_PREFIX_LENGTH]
    if not sample.strip():
        return None, "empty password hash value in users table"
    if sample.startswith("pbkdf2_sha256$"):
        return HashScheme.DJANGO_PBKDF2_SHA256, None
    if sample.startswith("$pbkdf2-sha256$"):
        return HashScheme.PASSLIB_PBKDF2_SHA256, None
    if sample.startswith(("$2a$", "$2b$", "$2y$")):
        return None, "bcrypt password hash scheme is not supported for DB user seeding"
    if sample.startswith("$argon2"):
        return None, "argon2 password hash scheme is not supported for DB user seeding"
    if sample.startswith("$scrypt$"):
        return None, "scrypt password hash scheme is not supported for DB user seeding"
    return None, "unrecognized password hash prefix in users table"


def generate_password_hash(
    password: str,
    scheme: HashScheme,
    *,
    salt_seed: str,
    iterations: int = DEFAULT_PBKDF2_ITERATIONS,
) -> str:
    """Hash a synthetic password deterministically in a supported PBKDF2-SHA256 format."""
    raw_seed = hashlib.sha256(f"salt:{salt_seed}".encode()).digest()
    if scheme is HashScheme.DJANGO_PBKDF2_SHA256:
        salt_str = base64.b32encode(raw_seed[:10]).decode("ascii").rstrip("=")[:12]
        dk = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            salt_str.encode("utf-8"),
            iterations,
        )
        digest_b64 = base64.b64encode(dk).decode("ascii")
        return f"pbkdf2_sha256${iterations}${salt_str}${digest_b64}"

    if scheme is HashScheme.PASSLIB_PBKDF2_SHA256:
        salt_bytes = raw_seed[:16]
        salt_ab64 = _ab64_encode(salt_bytes)
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt_bytes, iterations)
        digest_ab64 = _ab64_encode(dk)
        return f"$pbkdf2-sha256${iterations}${salt_ab64}${digest_ab64}"

    raise ValueError(f"Unsupported hash scheme: {scheme}")


def login_oauth2_password(
    http_requester: HttpRequester,
    token_url: str,
    username: str,
    password: str,
    *,
    timeout: float = DEFAULT_HTTP_TIMEOUT,
) -> tuple[str, str]:
    """Authenticate at token_url using OAuth2 password grant and return ``(token_type, token)``.

    Raises:
        ValueError: On HTTP failure or missing ``access_token`` (without echoing credentials).
    """
    form_bytes = urlencode(
        {
            "grant_type": "password",
            "username": username,
            "password": password,
        }
    ).encode("utf-8")
    try:
        resp = http_requester(
            "POST",
            token_url,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            body=form_bytes,
            timeout=timeout,
        )
    except (OSError, URLError, TimeoutError, ValueError) as exc:
        raise ValueError(f"OAuth2 token request to {token_url} failed: {exc}") from exc

    if resp.status < 200 or resp.status >= 300:
        raise ValueError(f"OAuth2 token endpoint {token_url} returned HTTP {resp.status}.")

    try:
        payload = resp.json()
    except (ValueError, UnicodeDecodeError) as exc:
        raise ValueError(f"OAuth2 token endpoint {token_url} returned invalid JSON.") from exc

    if not isinstance(payload, dict) or not payload.get("access_token"):
        raise ValueError(f"OAuth2 token endpoint {token_url} response lacked 'access_token'.")

    access_token = str(payload["access_token"])
    raw_type = str(payload.get("token_type") or "Bearer").strip()
    token_type = "Bearer" if raw_type.lower() == "bearer" or not raw_type else raw_type
    return token_type, access_token


def is_idempotent_signup_response(resp: HttpResponse) -> bool:
    """Return True if sign-up created the user or indicates the synthetic user already exists."""
    if resp.status in (200, 201, 204, 409):
        return True
    if resp.status in (400, 422):
        lowered = resp.text().lower()
        markers = ("already", "exists", "duplicate", "unique", "taken")
        return any(word in lowered for word in markers)
    return False


def analyze_users_table(
    columns: list[ColumnMeta],
    pk_columns: list[str],
    *,
    has_unsupported_unique: bool = False,
) -> tuple[bool, str | None, tuple[str, ...], str | None]:
    """Validate whether public.users has a simple insertable shape for OAuth2 user seeding.

    Returns:
        ``(is_insertable, password_col, insert_columns, reason)``
    """
    if not columns:
        return False, None, (), "table public.users does not exist"
    if len(pk_columns) > 1:
        return False, None, (), "public.users has a composite primary key"
    if has_unsupported_unique:
        return False, None, (), "public.users has a composite or non-identity unique constraint"

    col_map = {c.name: c for c in columns}
    if len(pk_columns) == 1:
        pk_col = col_map.get(pk_columns[0])
        if (
            pk_col is not None
            and not pk_col.has_default
            and not pk_col.is_identity
            and pk_col.name not in ("email", "username")
        ):
            return (
                False,
                None,
                (),
                f"public.users primary key '{pk_col.name}' has no default/identity generator",
            )

    pw_col: str | None = None
    for candidate in PASSWORD_COLUMN_PRIORITY:
        if candidate in col_map:
            pw_col = candidate
            break
    if pw_col is None:
        return False, None, (), "public.users has no recognized password column"

    if "email" not in col_map and "username" not in col_map:
        return False, None, (), "public.users has neither 'email' nor 'username' column"

    fillable_identity = {"email", "username", "name", "full_name"}
    bool_defaults = BOOL_TRUE_DEFAULTS | BOOL_FALSE_DEFAULTS
    unsupported: list[str] = []
    insert_cols: list[str] = []

    for col in columns:
        if col.is_identity:
            continue
        if col.name == pw_col or col.name in fillable_identity:
            insert_cols.append(col.name)
        elif col.name in bool_defaults and "bool" in col.data_type.lower():
            if not col.has_default:
                insert_cols.append(col.name)
        elif not col.is_nullable and not col.has_default:
            unsupported.append(col.name)

    if unsupported:
        joined = ", ".join(unsupported)
        return (
            False,
            None,
            (),
            f"public.users has non-null column(s) without defaults: {joined}",
        )

    return True, pw_col, tuple(insert_cols), None


def build_hash_prefix_sql(pw_col: str) -> sql.Composed:
    """Build SQL reading ONLY the first 16 chars of one password column row."""
    return sql.SQL(
        "SELECT left({col}::text, {limit_len}) FROM {schema}.{table} "
        "WHERE {col} IS NOT NULL LIMIT 1"
    ).format(
        col=sql.Identifier(pw_col),
        limit_len=sql.Literal(HASH_PREFIX_LENGTH),
        schema=sql.Identifier("public"),
        table=sql.Identifier("users"),
    )


def build_user_insert_values(
    insert_cols: tuple[str, ...],
    creds: GeneratedCredentials,
    pw_col: str,
    pw_hash: str,
) -> tuple[sql.Composed, tuple[Any, ...]]:
    """Build parameterized ``INSERT INTO public.users ... ON CONFLICT DO NOTHING``."""
    value_map: dict[str, Any] = {
        pw_col: pw_hash,
        "email": creds.email,
        "username": creds.username,
        "name": creds.name,
        "full_name": creds.name,
    }
    for col in insert_cols:
        if col in BOOL_TRUE_DEFAULTS:
            value_map[col] = True
        elif col in BOOL_FALSE_DEFAULTS:
            value_map[col] = False

    col_idents = sql.SQL(", ").join(sql.Identifier(c) for c in insert_cols)
    placeholders = sql.SQL(", ").join(sql.Placeholder() for _ in insert_cols)
    stmt = sql.SQL(
        "INSERT INTO {schema}.{table} ({cols}) VALUES ({vals}) ON CONFLICT DO NOTHING"
    ).format(
        schema=sql.Identifier("public"),
        table=sql.Identifier("users"),
        cols=col_idents,
        vals=placeholders,
    )
    params = tuple(value_map[c] for c in insert_cols)
    return stmt, params


def _build_literal_insert_sql(
    insert_cols: tuple[str, ...],
    creds: GeneratedCredentials,
    pw_col: str,
    pw_hash: str,
) -> str:
    """Render an ``INSERT ... ON CONFLICT DO NOTHING`` statement via psycopg.sql literals."""
    _, params = build_user_insert_values(insert_cols, creds, pw_col, pw_hash)
    col_idents = sql.SQL(", ").join(sql.Identifier(c) for c in insert_cols)
    lit_vals = sql.SQL(", ").join(sql.Literal(v) for v in params)
    stmt = sql.SQL(
        "INSERT INTO {schema}.{table} ({cols}) VALUES ({vals}) ON CONFLICT DO NOTHING;"
    ).format(
        schema=sql.Identifier("public"),
        table=sql.Identifier("users"),
        cols=col_idents,
        vals=lit_vals,
    )
    return stmt.as_string(None)


def _decode_wshex_json(stdout: str) -> Any:
    """Extract JSON encoded inside a WSHEX:<hex> marker from exec_in_db output."""
    match = _WSHEX_RE.search(stdout)
    if not match:
        raise ValueError("Missing WSHEX marker in DB output.")
    raw = bytes.fromhex(match.group(1)).decode("utf-8")
    return json.loads(raw)


def _is_real_method(obj: Any, attr: str) -> bool:
    """True when obj.attr is callable and neither obj nor obj.attr is a Mock."""
    if isinstance(obj, unittest.mock.Base):
        return False
    member = getattr(obj, attr, None)
    return callable(member) and not isinstance(member, unittest.mock.Base)


def _run_exec_in_db(sandbox: Any, sql_text: str) -> str:
    """Execute SQL via DockerSandbox.exec_in_db (psql) or direct mock exec_in_db(sql)."""
    db_dsn = getattr(sandbox, "db_dsn", None)
    if isinstance(db_dsn, str) and db_dsn.strip():
        from .snapshot import psql_command

        cmd = f"{psql_command(db_dsn)} -A -t"
        proc = sandbox.exec_in_db(cmd, input_data=sql_text)
        return proc.stdout if hasattr(proc, "stdout") else str(proc)
    res = sandbox.exec_in_db(sql_text)
    return res.stdout if hasattr(res, "stdout") else str(res)


_METADATA_CTE = """
WITH cols AS (
    SELECT
        c.column_name,
        c.data_type,
        (c.is_nullable = 'YES') AS is_nullable,
        (c.column_default IS NOT NULL) AS has_default,
        (c.is_identity = 'YES') AS is_identity,
        c.ordinal_position
    FROM information_schema.columns c
    WHERE c.table_schema = 'public' AND c.table_name = 'users'
    ORDER BY c.ordinal_position
),
pk AS (
    SELECT a.attname AS col_name
    FROM pg_index i
    JOIN pg_class tbl ON tbl.oid = i.indrelid
    JOIN pg_namespace ns ON ns.oid = tbl.relnamespace
    JOIN pg_attribute a ON a.attrelid = tbl.oid AND a.attnum = ANY(i.indkey)
    WHERE ns.nspname = 'public' AND tbl.relname = 'users' AND i.indisprimary
),
uniq AS (
    SELECT (
        SELECT array_agg(a.attname ORDER BY a.attnum)
        FROM pg_attribute a
        WHERE a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey)
    ) AS col_names
    FROM pg_index i
    JOIN pg_class tbl ON tbl.oid = i.indrelid
    JOIN pg_namespace ns ON ns.oid = tbl.relnamespace
    WHERE ns.nspname = 'public'
      AND tbl.relname = 'users'
      AND i.indisunique
      AND NOT i.indisprimary
)
""".strip()

_METADATA_JSON_EXPR = """
json_build_object(
    'columns', coalesce((SELECT json_agg(cols ORDER BY ordinal_position) FROM cols), '[]'::json),
    'pk', coalesce((SELECT json_agg(col_name) FROM pk), '[]'::json),
    'uniques', coalesce((SELECT json_agg(uniq) FROM uniq), '[]'::json)
)::text
""".strip()

_METADATA_SQL = f"{_METADATA_CTE}\nSELECT {_METADATA_JSON_EXPR}"
_METADATA_HEX_SQL = (
    f"{_METADATA_CTE}\nSELECT 'WSHEX:' || encode(convert_to({_METADATA_JSON_EXPR}, 'UTF8'), 'hex');"
)


def _parse_metadata_payload(meta: dict[str, Any]) -> tuple[list[ColumnMeta], list[str], bool]:
    """Convert raw metadata JSON from Postgres into typed structures."""
    columns = [
        ColumnMeta(
            name=str(row["column_name"]),
            data_type=str(row["data_type"]),
            is_nullable=bool(row["is_nullable"]),
            has_default=bool(row["has_default"]),
            is_identity=bool(row["is_identity"]),
        )
        for row in (meta.get("columns") or [])
    ]
    pk_cols = [str(x) for x in (meta.get("pk") or [])]
    allowed_unique = {"email", "username"}
    bad_unique = False
    for uniq in meta.get("uniques") or []:
        names = [str(x) for x in (uniq.get("col_names") or [])]
        if len(names) != 1 or names[0] not in allowed_unique:
            bad_unique = True
            break
    return columns, pk_cols, bad_unique


def can_access_db(sandbox: Any) -> bool:
    """Return True if sandbox exposes a non-mocked DB execution or connection method."""
    return _is_real_method(sandbox, "exec_in_db") or _is_real_method(sandbox, "connect")


def inspect_and_seed_users_db(
    sandbox: Any,
    target_users: int,
    *,
    dry_run: bool = False,
) -> tuple[bool, str | None, bool]:
    """Inspect public.users password hash scheme and optionally seed synthetic users.

    Only reads a 16-char prefix of a single password column row. Never loads full hashes.

    Returns:
        ``(supported, reason, prefer_username_login)`` where ``prefer_username_login`` is True
        when ``email`` is absent and ``username`` should be sent to tokenUrl.
    """
    use_exec_db = _is_real_method(sandbox, "exec_in_db")
    use_connect = _is_real_method(sandbox, "connect") and not use_exec_db

    if not use_exec_db and not use_connect:
        return False, "database connection unavailable to inspect password hash scheme", False

    try:
        if use_exec_db:
            meta_raw = _decode_wshex_json(_run_exec_in_db(sandbox, _METADATA_HEX_SQL))
        else:
            with sandbox.connect() as conn, conn.cursor() as cur:
                cur.execute(_METADATA_SQL)
                row = cur.fetchone()
                meta_raw = json.loads(row[0]) if row and row[0] else {}
    except Exception as exc:
        return False, f"failed to inspect public.users metadata ({exc})", False

    columns, pk_cols, bad_unique = _parse_metadata_payload(meta_raw)
    insertable, pw_col, insert_cols, shape_reason = analyze_users_table(
        columns,
        pk_cols,
        has_unsupported_unique=bad_unique,
    )
    if not insertable or pw_col is None:
        return False, shape_reason or "public.users table shape is unsupported", False

    col_names = {c.name for c in columns}
    prefer_username = "email" not in col_names and "username" in col_names

    try:
        if use_exec_db:
            prefix_inner = build_hash_prefix_sql(pw_col).as_string(None)
            prefix_sql = (
                "SELECT 'WSHEX:' || encode(convert_to(coalesce(to_json(("
                + prefix_inner
                + "))::text, 'null'), 'UTF8'), 'hex');"
            )
            prefix_val = _decode_wshex_json(_run_exec_in_db(sandbox, prefix_sql))
        else:
            with sandbox.connect() as conn, conn.cursor() as cur:
                cur.execute(build_hash_prefix_sql(pw_col))
                row = cur.fetchone()
                prefix_val = row[0] if row else None
    except Exception as exc:
        return False, f"failed to sample password hash prefix ({exc})", prefer_username

    if not isinstance(prefix_val, str):
        return (
            False,
            "public.users has no existing user row to detect password hash scheme",
            prefer_username,
        )

    scheme, scheme_reason = detect_hash_scheme(prefix_val)
    if scheme is None:
        return False, scheme_reason or "unrecognized password hash scheme", prefer_username

    if dry_run or target_users <= 0:
        return True, None, prefer_username

    try:
        if use_exec_db:
            stmts: list[str] = ["BEGIN;"]
            for idx in range(target_users):
                creds = derive_credentials(idx)
                pw_hash = generate_password_hash(
                    creds.password,
                    scheme,
                    salt_seed=f"{creds.email}:{idx}",
                )
                stmts.append(_build_literal_insert_sql(insert_cols, creds, pw_col, pw_hash))
            stmts.append("COMMIT;")
            _run_exec_in_db(sandbox, "\n".join(stmts))
        else:
            with sandbox.connect() as conn:
                with conn.cursor() as cur:
                    for idx in range(target_users):
                        creds = derive_credentials(idx)
                        pw_hash = generate_password_hash(
                            creds.password,
                            scheme,
                            salt_seed=f"{creds.email}:{idx}",
                        )
                        stmt, params = build_user_insert_values(
                            insert_cols,
                            creds,
                            pw_col,
                            pw_hash,
                        )
                        cur.execute(stmt, params)
                conn.commit()
    except Exception as exc:
        return False, f"failed to insert synthetic users ({exc})", prefer_username

    return True, None, prefer_username


_detect_logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class NoConfigIdentityResult:
    """Outcome of no-config identity discovery and login resolution."""

    headers: list[dict[str, str]] | None = None
    missing_auth_detail: str | None = None
    warn_message: str | None = None
    info_message: str | None = None
    openapi_unavailable: bool = False
    unavailable_note: str | None = None


def seed_oauth_users(
    sandbox: Any,
    target_users: int,
    *,
    http_requester: HttpRequester | None = None,
) -> None:
    """Seed up to target_users synthetic accounts during seed() when [auth] is absent."""
    if target_users <= 0:
        return

    requester = resolve_http_requester(sandbox, http_requester)
    base_url = getattr(sandbox, "base_url", None)
    if requester is None or not isinstance(base_url, str) or not base_url.strip():
        return

    try:
        spec = fetch_openapi_via(base_url, requester)
    except OpenAPIUnavailableError as exc:
        _detect_logger.debug("Skipping no-config OAuth2 seeding; OpenAPI unavailable: %s", exc)
        return

    detected = inspect_openapi_auth(spec, base_url)
    if detected.kind is not DetectedAuthKind.OAUTH2_PASSWORD:
        return

    if detected.signup_route is not None:
        route = detected.signup_route
        for idx in range(target_users):
            creds = derive_credentials(idx)
            payload = build_signup_payload(creds, route)
            body = json.dumps(payload).encode("utf-8")
            try:
                resp = requester(
                    route.method,
                    route.url,
                    headers={"Content-Type": "application/json"},
                    body=body,
                    timeout=DEFAULT_HTTP_TIMEOUT,
                )
            except (OSError, URLError, TimeoutError, ValueError) as exc:
                _detect_logger.warning("Sign-up request to %s failed: %s", route.path, exc)
                return
            if not is_idempotent_signup_response(resp):
                _detect_logger.warning(
                    "Sign-up request to %s returned HTTP %s; skipping remaining seed users.",
                    route.path,
                    resp.status,
                )
                return
        return

    seeded, reason, _ = inspect_and_seed_users_db(sandbox, target_users, dry_run=False)
    if not seeded and reason:
        _detect_logger.info("Skipping DB OAuth2 user seeding: %s", reason)


def detect_no_config_identities(
    sandbox: Any,
    n: int,
    mode: IdentityMode,
    *,
    http_requester: HttpRequester | None = None,
    env_keys: dict[str, str] | None = None,
) -> NoConfigIdentityResult:
    """Resolve request headers without [auth] via OpenAPI inspection and login/env lookup."""
    requester = resolve_http_requester(sandbox, http_requester)
    base_url = getattr(sandbox, "base_url", None)
    if requester is None or not isinstance(base_url, str) or not base_url.strip():
        return NoConfigIdentityResult(
            openapi_unavailable=True,
            unavailable_note="sandbox base_url is not configured",
        )

    try:
        spec = fetch_openapi_via(base_url, requester)
    except OpenAPIUnavailableError as exc:
        return NoConfigIdentityResult(
            openapi_unavailable=True,
            unavailable_note=str(exc),
        )

    detected = inspect_openapi_auth(spec, base_url)

    if detected.kind is DetectedAuthKind.NONE:
        return NoConfigIdentityResult(
            headers=[{} for _ in range(n)],
            info_message=detected.reason,
        )

    if detected.kind is DetectedAuthKind.API_KEY:
        header_name = detected.api_key_header or ""
        merged_env = dict(load_env_example_keys(getattr(sandbox, "app_dir", None)))
        sandbox_env = getattr(sandbox, "env_keys", None)
        if isinstance(sandbox_env, dict):
            merged_env.update({str(k): str(v) for k, v in sandbox_env.items()})
        if env_keys:
            merged_env.update(env_keys)

        api_key = pick_api_key_value(header_name, merged_env)
        if api_key is None:
            return NoConfigIdentityResult(
                missing_auth_detail=(
                    f"{detected.reason} No usable non-placeholder API key was found in "
                    ".env.example."
                )
            )
        warn_msg: str | None = None
        if mode is IdentityMode.MANY_USERS:
            warn_msg = (
                f"Detected header API key scheme '{detected.scheme_name}' ({header_name}); "
                "reusing fixed key from .env.example across all copies "
                "(distinct users are not supported in many-users mode)."
            )
        return NoConfigIdentityResult(
            headers=[{header_name: api_key} for _ in range(n)],
            warn_message=warn_msg,
        )

    if detected.kind is DetectedAuthKind.OAUTH2_PASSWORD:
        token_url = detected.token_url or ""
        prefer_username = False
        if detected.signup_route is None:
            supported, reason, prefer_username = inspect_and_seed_users_db(
                sandbox,
                0,
                dry_run=True,
            )
            if not supported:
                notes = "; ".join(part for part in (detected.signup_note, reason) if part)
                return NoConfigIdentityResult(
                    missing_auth_detail=(
                        f"{detected.reason} Cannot provision users automatically ({notes})."
                    )
                )

        if mode is IdentityMode.SAME_USER:
            creds = derive_credentials(0)
            login_id = creds.username if prefer_username else creds.email
            try:
                token_type, token = login_oauth2_password(
                    requester,
                    token_url,
                    login_id,
                    creds.password,
                )
            except ValueError as exc:
                return NoConfigIdentityResult(missing_auth_detail=f"{detected.reason} {exc}")
            header_val = f"{token_type} {token}"
            return NoConfigIdentityResult(headers=[{"Authorization": header_val} for _ in range(n)])

        headers: list[dict[str, str]] = []
        for idx in range(n):
            creds = derive_credentials(idx)
            login_id = creds.username if prefer_username else creds.email
            try:
                token_type, token = login_oauth2_password(
                    requester,
                    token_url,
                    login_id,
                    creds.password,
                )
            except ValueError as exc:
                return NoConfigIdentityResult(missing_auth_detail=f"{detected.reason} {exc}")
            headers.append({"Authorization": f"{token_type} {token}"})
        return NoConfigIdentityResult(headers=headers)

    return NoConfigIdentityResult(
        missing_auth_detail=detected.reason or "Unsupported OpenAPI authentication configuration."
    )
