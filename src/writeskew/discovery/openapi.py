"""OpenAPI 3.x schema mapping (FR-1).

Turns an OpenAPI specification into Route objects, resolving request body
schemas against local components/schemas, detecting data-changing methods,
and checking for authentication requirements.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
import uuid
from typing import Any

from writeskew.core.models import Route

HTTP_METHODS = {"get", "post", "put", "patch", "delete", "head", "options", "trace"}
DATA_CHANGING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def fetch_openapi(base_url: str, timeout: float = 5.0) -> dict[str, Any]:
    """Fetch the OpenAPI JSON document from an application's base URL."""
    url = base_url if base_url.endswith("/openapi.json") else f"{base_url.rstrip('/')}/openapi.json"
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        charset = resp.headers.get_content_charset() or "utf-8"
        data = resp.read().decode(charset)
        return json.loads(data)


def resolve_ref(ref: str, spec: dict[str, Any]) -> dict[str, Any]:
    """Resolve a local JSON pointer (e.g. '#/components/schemas/Item') against spec."""
    if not ref.startswith("#/"):
        raise ValueError(f"Only local $ref is supported, got: {ref!r}")
    parts = ref[2:].split("/")
    curr: Any = spec
    for part in parts:
        key = part.replace("~1", "/").replace("~0", "~")
        if not isinstance(curr, dict) or key not in curr:
            raise KeyError(f"Missing $ref target: {ref}")
        curr = curr[key]
    if not isinstance(curr, dict):
        raise ValueError(f"Expected dict at $ref target {ref}, got {type(curr).__name__}")
    return curr


def resolve_schema(schema: Any, spec: dict[str, Any], seen: set[str] | None = None) -> Any:
    """Recursively resolve $ref references in a schema dictionary against spec."""
    if seen is None:
        seen = set()
    if isinstance(schema, dict):
        if "$ref" in schema:
            ref = schema["$ref"]
            if ref in seen:
                return schema  # Circular reference protection
            target = resolve_ref(ref, spec)
            resolved_target = resolve_schema(target, spec, seen | {ref})
            # Merge any sibling properties over target if present (OpenAPI 3.1)
            result = dict(resolved_target)
            for k, v in schema.items():
                if k != "$ref":
                    result[k] = resolve_schema(v, spec, seen)
            return result
        return {k: resolve_schema(v, spec, seen) for k, v in schema.items()}
    elif isinstance(schema, list):
        return [resolve_schema(item, spec, seen) for item in schema]
    return schema


def extract_example_body(
    content_info: dict[str, Any], resolved_schema: dict[str, Any] | None
) -> dict[str, Any] | None:
    """Extract an example body from media type or schema, if present."""
    # 1. Media type level example / examples
    if "example" in content_info and isinstance(content_info["example"], dict):
        return content_info["example"]
    if (
        "examples" in content_info
        and isinstance(content_info["examples"], dict)
        and content_info["examples"]
    ):
        first_ex = next(iter(content_info["examples"].values()))
        if isinstance(first_ex, dict):
            if "value" in first_ex and isinstance(first_ex["value"], dict):
                return first_ex["value"]
            return first_ex

    # 2. Schema level example / examples / default
    if resolved_schema:
        if "example" in resolved_schema and isinstance(resolved_schema["example"], dict):
            return resolved_schema["example"]
        if "examples" in resolved_schema:
            exs = resolved_schema["examples"]
            if isinstance(exs, list) and exs and isinstance(exs[0], dict):
                return exs[0]
            if isinstance(exs, dict) and exs:
                first_ex = next(iter(exs.values()))
                if isinstance(first_ex, dict):
                    val = first_ex.get("value")
                    return val if isinstance(val, dict) else first_ex
        if "default" in resolved_schema and isinstance(resolved_schema["default"], dict):
            return resolved_schema["default"]

    return None


def routes_from_openapi(spec: dict[str, Any]) -> list[Route]:
    """Parse an OpenAPI 3.x document and return a list of Route objects."""
    routes: list[Route] = []
    doc_security = spec.get("security")
    doc_has_security = bool(doc_security and any(bool(s) for s in doc_security))

    paths = spec.get("paths", {})
    for path, path_item in paths.items():
        if not isinstance(path_item, dict):
            continue

        path_level_params = path_item.get("parameters", [])

        for key, op in path_item.items():
            method_lower = key.lower()
            if method_lower not in HTTP_METHODS or not isinstance(op, dict):
                continue

            method = method_lower.upper()
            changes_data = method in DATA_CHANGING_METHODS
            operation_id = op.get("operationId")

            # Combine path-level and operation-level parameters
            op_params = op.get("parameters", [])
            all_params = list(path_level_params) + list(op_params)

            # Path params & headers
            path_params: dict[str, Any] = {}
            headers: dict[str, str] = {}
            for p in all_params:
                if isinstance(p, dict):
                    if "$ref" in p:
                        p = resolve_schema(p, spec)
                        if not isinstance(p, dict):
                            continue
                    p_in = p.get("in")
                    p_name = str(p.get("name", ""))
                    if p_in == "path" and p_name:
                        path_params[p_name] = p.get("schema", {})
                    elif p_in == "header" and p_name.lower() == "idempotency-key":
                        headers[p_name] = f"ws-{uuid.uuid4()}"

            # Authentication requirement
            needs_auth = False
            if "security" in op:
                op_sec = op.get("security")
                if op_sec and any(bool(s) for s in op_sec):
                    needs_auth = True
            elif doc_has_security:
                needs_auth = True

            # Also check Authorization header parameter
            if not needs_auth:
                for p in all_params:
                    if (
                        isinstance(p, dict)
                        and p.get("in") == "header"
                        and str(p.get("name", "")).lower() == "authorization"
                        and p.get("required")
                    ):
                        needs_auth = True
                        break

            # Request schema and example body
            request_schema: dict[str, Any] | None = None
            example_body: dict[str, Any] | None = None

            req_body = op.get("requestBody")
            if isinstance(req_body, dict):
                content = req_body.get("content", {})
                json_content = content.get("application/json")
                if not json_content:
                    for ct, ct_info in content.items():
                        if "json" in ct.lower():
                            json_content = ct_info
                            break
                if not json_content and content:
                    for ct in ("application/x-www-form-urlencoded", "multipart/form-data"):
                        if ct in content:
                            json_content = content[ct]
                            break
                    if not json_content:
                        json_content = next(iter(content.values()), None)

                if isinstance(json_content, dict):
                    raw_schema = json_content.get("schema")
                    if isinstance(raw_schema, dict):
                        request_schema = resolve_schema(raw_schema, spec)
                    example_body = extract_example_body(json_content, request_schema)

            routes.append(
                Route(
                    method=method,
                    path=path,
                    operation_id=operation_id,
                    changes_data=changes_data,
                    request_schema=request_schema,
                    example_body=example_body,
                    path_params=path_params,
                    headers=headers,
                    needs_auth=needs_auth,
                )
            )

    return routes
