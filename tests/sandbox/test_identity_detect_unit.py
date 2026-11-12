"""Unit tests for OpenAPI auth detection, no-config seeding, and credential hygiene."""

from __future__ import annotations

import base64
import hashlib
import json
import logging
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock
from urllib.parse import parse_qs

import pytest

from writeskew.core.config import AuthSection, Config
from writeskew.core.models import IdentityMode, SeedPlan
from writeskew.sandbox.auth_detect import (
    DetectedAuthKind,
    HashScheme,
    HttpResponse,
    analyze_users_table,
    build_hash_prefix_sql,
    derive_credentials,
    detect_hash_scheme,
    generate_password_hash,
    inspect_openapi_auth,
    is_idempotent_signup_response,
    is_placeholder_secret,
    load_env_example_keys,
    parse_env_example,
    pick_api_key_value,
    resolve_same_host_url,
)
from writeskew.sandbox.driver import DriverSandbox, write_handoff
from writeskew.sandbox.identity import (
    MissingAuthConfigError,
    get_identities,
    missing_auth_error_message,
)
from writeskew.sandbox.seed import apply as seed_apply


def _json_resp(status: int, payload: Any) -> HttpResponse:
    return HttpResponse(
        status=status,
        body=json.dumps(payload).encode("utf-8"),
        headers={"content-type": "application/json"},
    )


def _oauth_openapi_spec(
    *,
    token_url: str = "token",
    signup_path: str | None = "/signup",
    signup_required: list[str] | None = None,
    signup_extra_props: dict[str, Any] | None = None,
    route_security: Any = "DEFAULT_OAUTH",
    global_security: Any = None,
    unused_scheme_only: bool = False,
) -> dict[str, Any]:
    """Build a realistic FastAPI-like OpenAPI 3.1 dict."""
    paths: dict[str, Any] = {
        "/health": {
            "get": {
                "responses": {"200": {"description": "OK"}},
            }
        }
    }
    protected_op: dict[str, Any] = {
        "responses": {"200": {"description": "OK"}},
    }
    if not unused_scheme_only:
        if route_security == "DEFAULT_OAUTH":
            protected_op["security"] = [{"OAuth2PasswordBearer": []}]
        elif route_security is not None:
            protected_op["security"] = route_security
    paths["/me"] = {"get": protected_op}

    if signup_path is not None:
        props: dict[str, Any] = {
            "email": {"type": "string", "title": "Email"},
            "password": {"type": "string", "title": "Password"},
            "name": {"type": "string", "title": "Name"},
        }
        if signup_extra_props:
            props.update(signup_extra_props)
        req_fields = signup_required if signup_required is not None else ["email", "password"]
        paths[signup_path] = {
            "post": {
                "requestBody": {
                    "required": True,
                    "content": {
                        "application/json": {
                            "schema": {
                                "type": "object",
                                "required": req_fields,
                                "properties": props,
                            }
                        }
                    },
                },
                "responses": {"201": {"description": "Created"}},
            }
        }

    spec: dict[str, Any] = {
        "openapi": "3.1.0",
        "info": {"title": "TestApp", "version": "0.1.0"},
        "paths": paths,
        "components": {
            "securitySchemes": {
                "OAuth2PasswordBearer": {
                    "type": "oauth2",
                    "flows": {"password": {"tokenUrl": token_url, "scopes": {}}},
                }
            }
        },
    }
    if global_security is not None:
        spec["security"] = global_security
    return spec


class _FakeAuthServer:
    """In-memory stateful fake HTTP target tracking calls made during seed & login."""

    def __init__(self, spec: dict[str, Any], *, signup_path: str = "/signup") -> None:
        self.spec = spec
        self.signup_path = signup_path
        self.users: dict[str, dict[str, str]] = {}
        self.calls: list[tuple[str, str]] = []

    def __call__(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        body: bytes | None = None,
        timeout: float = 5.0,
    ) -> HttpResponse:
        del headers, timeout
        self.calls.append((method.upper(), url))
        if method.upper() == "GET" and url.endswith("/openapi.json"):
            return _json_resp(200, self.spec)

        if method.upper() == "POST" and url.endswith(self.signup_path):
            payload = json.loads((body or b"{}").decode("utf-8"))
            email = str(payload["email"])
            if email in self.users:
                return _json_resp(409, {"detail": "Email already registered"})
            self.users[email] = {
                "email": email,
                "password": str(payload["password"]),
                "name": str(payload.get("name", "")),
            }
            return _json_resp(201, {"email": email})

        if method.upper() == "POST" and url.endswith("/token"):
            form = parse_qs((body or b"").decode("utf-8"), keep_blank_values=True)
            username = (form.get("username") or [""])[0]
            password = (form.get("password") or [""])[0]
            user = self.users.get(username)
            if user is None or user["password"] != password:
                return _json_resp(401, {"detail": "Invalid credentials"})
            idx = sorted(self.users).index(username)
            return _json_resp(
                200,
                {
                    "access_token": f"tok-{username}-{idx}",
                    "token_type": "bearer",
                },
            )

        return _json_resp(404, {"detail": "Not found"})


def _make_fake_sandbox(app_dir: Path | None = None, base_url: str = "http://api:8000") -> MagicMock:
    sb = MagicMock()
    sb.config = Config()
    sb.base_url = base_url
    sb.app_dir = app_dir
    return sb


def test_b1_no_auth_referenced_returns_empty_without_warning(
    caplog: pytest.LogCaptureFixture,
) -> None:
    spec = _oauth_openapi_spec(unused_scheme_only=True)
    server = _FakeAuthServer(spec)
    sandbox = _make_fake_sandbox()

    with caplog.at_level(logging.INFO, logger="writeskew.sandbox"):
        headers = get_identities(
            sandbox,
            3,
            IdentityMode.MANY_USERS,
            needs_auth=False,
            http_requester=server,
        )

    assert headers == [{}, {}, {}]
    warnings = [r for r in caplog.records if r.levelno >= logging.WARNING]
    assert warnings == []


def test_b1_op_empty_security_overrides_global_security() -> None:
    spec = _oauth_openapi_spec(
        route_security=[],
        global_security=[{"OAuth2PasswordBearer": []}],
    )
    del spec["paths"]["/signup"]
    spec["paths"]["/health"] = {"get": {"security": [], "responses": {"200": {}}}}

    detected = inspect_openapi_auth(spec, "http://api:8000")
    assert detected.kind is DetectedAuthKind.NONE


def test_b2_token_url_resolution_variants() -> None:
    assert resolve_same_host_url("http://api:8000", "token") == ("http://api:8000/token", None)
    assert resolve_same_host_url("http://api:8000", "/token") == ("http://api:8000/token", None)
    assert resolve_same_host_url("http://api:8000/v1", "auth/token") == (
        "http://api:8000/v1/auth/token",
        None,
    )
    assert resolve_same_host_url("http://api:8000", "http://api:8000/oauth/token") == (
        "http://api:8000/oauth/token",
        None,
    )


def test_b2_external_token_url_rejected_and_never_requested() -> None:
    spec = _oauth_openapi_spec(token_url="https://evil.example.com/oauth/token")
    called_urls: list[str] = []

    def _requester(
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        body: bytes | None = None,
        timeout: float = 5.0,
    ) -> HttpResponse:
        del method, headers, body, timeout
        called_urls.append(url)
        if url == "http://api:8000/openapi.json":
            return _json_resp(200, spec)
        raise AssertionError(f"Unexpected external call: {url}")

    sandbox = _make_fake_sandbox()
    with pytest.raises(MissingAuthConfigError) as exc_info:
        get_identities(
            sandbox,
            2,
            IdentityMode.MANY_USERS,
            needs_auth=True,
            http_requester=_requester,
        )

    assert called_urls == ["http://api:8000/openapi.json"]
    msg = str(exc_info.value)
    assert "[auth]" in msg
    assert "evil.example.com" in msg


def test_b2_signup_route_variants_and_unknown_required_field() -> None:
    for path in ("/signup", "/register", "/users", "/api/v1/users"):
        spec = _oauth_openapi_spec(signup_path=path)
        detected = inspect_openapi_auth(spec, "http://api:8000")
        assert detected.signup_route is not None
        assert detected.signup_route.path == path

    bad_spec = _oauth_openapi_spec(
        signup_path="/signup",
        signup_required=["email", "password", "invite_code"],
        signup_extra_props={"invite_code": {"type": "string"}},
    )
    detected_bad = inspect_openapi_auth(bad_spec, "http://api:8000")
    assert detected_bad.kind is DetectedAuthKind.OAUTH2_PASSWORD
    assert detected_bad.signup_route is None
    assert "invite_code" in (detected_bad.signup_note or "")


def test_b2_seed_then_identities_20_distinct_tokens_and_same_user() -> None:
    spec = _oauth_openapi_spec(token_url="token", signup_path="/signup")
    server = _FakeAuthServer(spec)
    sandbox = _make_fake_sandbox()

    # Seed phase creates up to plan.users (20) accounts via /signup
    seed_apply(sandbox, SeedPlan(boundaries=[], users=20), http_requester=server)
    assert len(server.users) == 20

    # Re-seeding must stay idempotent on 409 conflict
    seed_apply(sandbox, SeedPlan(boundaries=[], users=20), http_requester=server)
    assert len(server.users) == 20

    # MANY_USERS logs in and gets 20 distinct Authorization: Bearer tokens
    calls_before_login = len(server.calls)
    many_headers = get_identities(
        sandbox,
        20,
        IdentityMode.MANY_USERS,
        needs_auth=True,
        http_requester=server,
    )
    assert len(many_headers) == 20
    tokens = {h["Authorization"] for h in many_headers}
    assert len(tokens) == 20
    assert all(val.startswith("Bearer ") for val in tokens)
    login_calls = server.calls[calls_before_login:]
    assert not any(url.endswith("/signup") for _, url in login_calls)

    # SAME_USER logs in once for user 0 and repeats across copies
    calls_before_same = len(server.calls)
    same_headers = get_identities(
        sandbox,
        5,
        IdentityMode.SAME_USER,
        needs_auth=True,
        http_requester=server,
    )
    assert len(same_headers) == 5
    assert len({h["Authorization"] for h in same_headers}) == 1
    same_login_calls = server.calls[calls_before_same:]
    assert sum(1 for _, url in same_login_calls if url.endswith("/token")) == 1


def test_idempotent_signup_responses() -> None:
    assert is_idempotent_signup_response(HttpResponse(201, b"{}"))
    assert is_idempotent_signup_response(HttpResponse(409, b"{}"))
    assert is_idempotent_signup_response(HttpResponse(422, b'{"detail":"User already exists"}'))
    assert not is_idempotent_signup_response(HttpResponse(500, b"boom"))
    assert not is_idempotent_signup_response(HttpResponse(422, b'{"detail":"Invalid email"}'))


def test_b3_env_example_only_and_placeholder_filtering(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("API_KEY=real-prod-secret-do-not-read\n", encoding="utf-8")
    (tmp_path / ".env.example").write_text(
        "# comments ignored\n"
        "DATABASE_URL=postgresql://u:p@localhost/db\n"
        "EMPTY_KEY=\n"
        "PLACEHOLDER_KEY=<your-key>\n"
        "CHANGE_KEY=changeme\n"
        "TEMPLATE_TOKEN=${MY_TOKEN}\n"
        "YOUR_KEY=your-api-key-here\n"
        "DOTS_KEY=xxxx\n"
        'export X_API_KEY="dev-fixed-key-123"\n'
        "X_OTHER_TOKEN=inline-tok # trailing comment\n",
        encoding="utf-8",
    )

    loaded = load_env_example_keys(tmp_path)
    assert loaded == {"X_API_KEY": "dev-fixed-key-123", "X_OTHER_TOKEN": "inline-tok"}
    assert "real-prod-secret-do-not-read" not in loaded.values()
    assert pick_api_key_value("X-API-Key", loaded) == "dev-fixed-key-123"
    assert pick_api_key_value("X-Other-Token", loaded) == "inline-tok"

    assert is_placeholder_secret("TODO")
    assert is_placeholder_secret("{{secret}}")
    assert is_placeholder_secret("put-your-key-here")
    assert not is_placeholder_secret("sk_test_123456")

    raw = parse_env_example('API_KEY="abc"\nJWT_SECRET_KEY=changeme\n')
    assert raw == {"API_KEY": "abc"}


def test_b3_api_key_reuse_warns_in_many_users_and_never_leaks_secret(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    secret_val = "fixture-secret-key-98765"
    (tmp_path / ".env.example").write_text(f"API_KEY={secret_val}\n", encoding="utf-8")
    spec = {
        "openapi": "3.1.0",
        "info": {"title": "ApiKeyApp", "version": "0.1.0"},
        "paths": {
            "/items": {
                "get": {
                    "security": [{"ApiKeyAuth": []}],
                    "responses": {"200": {"description": "OK"}},
                }
            }
        },
        "components": {
            "securitySchemes": {
                "ApiKeyAuth": {
                    "type": "apiKey",
                    "in": "header",
                    "name": "X-API-Key",
                }
            }
        },
    }
    server = _FakeAuthServer(spec)
    sandbox = _make_fake_sandbox(app_dir=tmp_path)

    same_headers = get_identities(
        sandbox,
        2,
        IdentityMode.SAME_USER,
        needs_auth=True,
        http_requester=server,
    )
    assert same_headers == [{"X-API-Key": secret_val}, {"X-API-Key": secret_val}]

    with (
        caplog.at_level(logging.WARNING, logger="writeskew.sandbox"),
        pytest.warns(UserWarning, match=r"distinct users are not supported"),
    ):
        many_headers = get_identities(
            sandbox,
            3,
            IdentityMode.MANY_USERS,
            needs_auth=True,
            http_requester=server,
        )

    assert many_headers == [{"X-API-Key": secret_val}] * 3
    all_logs = "\n".join(r.getMessage() for r in caplog.records)
    assert "many-users" in all_logs
    assert secret_val not in all_logs


def test_b3_api_key_handoff_round_trip_and_missing_value(tmp_path: Path) -> None:
    app_dir = tmp_path / "app"
    out_dir = app_dir / ".writeskew"
    app_dir.mkdir(parents=True)
    out_dir.mkdir(parents=True)
    (app_dir / ".env.example").write_text("X_API_KEY=handoff-fixed-key\n", encoding="utf-8")
    (app_dir / ".env").write_text("X_API_KEY=real-secret-ignored\n", encoding="utf-8")

    host_sb = MagicMock()
    host_sb.app_dir = app_dir
    host_sb.out_dir = out_dir
    host_sb.trace_dir = out_dir / "trace"
    host_sb.db_dsn = "postgresql://u:p@db:5432/app"
    host_sb.allowed_hosts = frozenset({"db", "api"})
    host_sb.host_port = ("api", 8000)
    host_sb.base_url = "http://api:8000"
    host_sb.config = Config()

    write_handoff(host_sb)
    driver_sb = DriverSandbox.from_handoff(out_dir)
    assert driver_sb.env_keys == {"X_API_KEY": "handoff-fixed-key"}

    # Remove .env.example to prove DriverSandbox reads from handoff env_keys cleanly
    (app_dir / ".env.example").unlink()
    spec = {
        "openapi": "3.1.0",
        "paths": {"/x": {"get": {"security": [{"K": []}], "responses": {"200": {}}}}},
        "components": {
            "securitySchemes": {"K": {"type": "apiKey", "in": "header", "name": "X-API-Key"}}
        },
    }
    headers = get_identities(
        driver_sb,
        2,
        IdentityMode.SAME_USER,
        needs_auth=True,
        http_requester=_FakeAuthServer(spec),
    )
    assert headers == [{"X-API-Key": "handoff-fixed-key"}] * 2

    # Missing/placeholder .env.example -> MissingAuthConfigError
    empty_sb = _make_fake_sandbox(app_dir=tmp_path)
    with pytest.raises(MissingAuthConfigError, match=r"No usable non-placeholder API key"):
        get_identities(
            empty_sb,
            2,
            IdentityMode.SAME_USER,
            needs_auth=True,
            http_requester=_FakeAuthServer(spec),
        )


def test_b4_unsupported_schemes_raise_missing_auth_with_detail() -> None:
    cases: list[tuple[str, dict[str, Any], str]] = [
        (
            "HTTPBearer",
            {"type": "http", "scheme": "bearer"},
            "no tokenUrl",
        ),
        (
            "HTTPBasic",
            {"type": "http", "scheme": "basic"},
            "no tokenUrl",
        ),
        (
            "OAuthCode",
            {
                "type": "oauth2",
                "flows": {"authorizationCode": {"authorizationUrl": "/a", "tokenUrl": "/t"}},
            },
            "unsupported flow",
        ),
        (
            "QueryKey",
            {"type": "apiKey", "in": "query", "name": "api_key"},
            "only header API keys",
        ),
        (
            "OIDC",
            {"type": "openIdConnect", "openIdConnectUrl": "/.well-known/openid"},
            "not supported",
        ),
    ]
    base_err = missing_auth_error_message()
    for scheme_name, scheme_def, expected_phrase in cases:
        spec = {
            "openapi": "3.1.0",
            "paths": {
                "/priv": {"get": {"security": [{scheme_name: []}], "responses": {"200": {}}}}
            },
            "components": {"securitySchemes": {scheme_name: scheme_def}},
        }
        sandbox = _make_fake_sandbox()
        with pytest.raises(MissingAuthConfigError) as exc_info:
            get_identities(
                sandbox,
                2,
                IdentityMode.SAME_USER,
                needs_auth=True,
                http_requester=_FakeAuthServer(spec),
            )
        msg = str(exc_info.value)
        assert base_err in msg
        assert expected_phrase in msg


def test_b5_openapi_unreachable_or_invalid_json(caplog: pytest.LogCaptureFixture) -> None:
    def _bad_json(method: str, url: str, **kwargs: Any) -> HttpResponse:
        del method, url, kwargs
        return HttpResponse(200, b"{not-json")

    def _net_err(method: str, url: str, **kwargs: Any) -> HttpResponse:
        del method, url, kwargs
        raise OSError("connection refused")

    for requester in (_bad_json, _net_err):
        sandbox = _make_fake_sandbox()
        caplog.clear()
        with caplog.at_level(logging.WARNING, logger="writeskew.sandbox"):
            headers = get_identities(
                sandbox,
                2,
                IdentityMode.MANY_USERS,
                needs_auth=False,
                http_requester=requester,
            )
        assert headers == [{}, {}]
        assert any("OpenAPI auth detection failed" in r.getMessage() for r in caplog.records)

        with pytest.raises(MissingAuthConfigError, match=r"OpenAPI auth detection failed"):
            get_identities(
                sandbox,
                2,
                IdentityMode.SAME_USER,
                needs_auth=True,
                http_requester=requester,
            )


def test_a_explicit_auth_config_does_not_call_openapi(monkeypatch: pytest.MonkeyPatch) -> None:
    sandbox = MagicMock()
    sandbox.config = Config(
        auth=AuthSection(
            header="Authorization: Bearer user-{id}",
            users="SELECT id FROM users ORDER BY id",
        )
    )
    sandbox.base_url = "http://api:8000"
    monkeypatch.setattr("writeskew.sandbox.identity.fetch_users_list", lambda sb, q: [1, 2])

    def _forbid_http(*args: Any, **kwargs: Any) -> HttpResponse:
        raise AssertionError(f"HTTP must not run when [auth] is configured: {args} {kwargs}")

    headers = get_identities(
        sandbox,
        2,
        IdentityMode.MANY_USERS,
        http_requester=_forbid_http,
    )
    assert headers == [
        {"Authorization": "Bearer user-1"},
        {"Authorization": "Bearer user-2"},
    ]


def test_hash_detection_generation_and_prefix_query() -> None:
    assert detect_hash_scheme("pbkdf2_sha256$600") == (HashScheme.DJANGO_PBKDF2_SHA256, None)
    assert detect_hash_scheme("$pbkdf2-sha256$29") == (HashScheme.PASSLIB_PBKDF2_SHA256, None)
    for bad in ("$2b$12$abcdefghij", "$2a$10$abcdefghij", "$argon2id$v=19$m", "$scrypt$ln=16", ""):
        scheme, reason = detect_hash_scheme(bad)
        assert scheme is None
        assert reason

    creds = derive_credentials(0)
    django_hash = generate_password_hash(
        creds.password, HashScheme.DJANGO_PBKDF2_SHA256, salt_seed="s0"
    )
    algo, iters_s, salt, b64_dk = django_hash.split("$")
    assert algo == "pbkdf2_sha256"
    expected_dk = base64.b64encode(
        hashlib.pbkdf2_hmac("sha256", creds.password.encode(), salt.encode(), int(iters_s))
    ).decode("ascii")
    assert b64_dk == expected_dk

    passlib_hash = generate_password_hash(
        creds.password, HashScheme.PASSLIB_PBKDF2_SHA256, salt_seed="s0"
    )
    parts = passlib_hash.split("$")
    assert parts[1] == "pbkdf2-sha256"

    prefix_sql = build_hash_prefix_sql("hashed_password").as_string(None)
    assert 'left("hashed_password"::text, 16)' in prefix_sql
    assert "LIMIT 1" in prefix_sql


def test_users_table_analysis_and_db_fallback_flow() -> None:
    from writeskew.sandbox.auth_detect import ColumnMeta

    simple_cols = [
        ColumnMeta("id", "integer", False, True, False),
        ColumnMeta("email", "character varying", False, False, False),
        ColumnMeta("hashed_password", "character varying", False, False, False),
        ColumnMeta("name", "character varying", True, False, False),
    ]
    ok, pw_col, insert_cols, reason = analyze_users_table(simple_cols, ["id"])
    assert ok and reason is None and pw_col == "hashed_password"
    assert insert_cols == ("email", "hashed_password", "name")

    extra_req = [*simple_cols, ColumnMeta("tenant_id", "integer", False, False, False)]
    ok_bad, _, _, reason_bad = analyze_users_table(extra_req, ["id"])
    assert not ok_bad and "tenant_id" in (reason_bad or "")

    # End-to-end DB fallback via mocked exec_in_db
    spec = _oauth_openapi_spec(token_url="token", signup_path=None)
    meta_json = json.dumps(
        {
            "columns": [
                {
                    "column_name": c.name,
                    "data_type": c.data_type,
                    "is_nullable": c.is_nullable,
                    "has_default": c.has_default,
                    "is_identity": c.is_identity,
                }
                for c in simple_cols
            ],
            "pk": ["id"],
            "uniques": [{"col_names": ["email"]}],
        }
    )

    def _wshex(obj: Any) -> str:
        raw = json.dumps(obj).encode("utf-8").hex()
        return f"WSHEX:{raw}"

    class _FakeDbOAuthSandbox:
        config = Config()
        base_url = "http://api:8000"
        app_dir = None

        def __init__(self, prefix_value: str | None) -> None:
            self.prefix_value = prefix_value
            self.executed_sql: list[str] = []
            self.inserted_rows: dict[str, str] = {}

        def exec_in_db(self, sql_text: str) -> str:
            self.executed_sql.append(sql_text)
            if "information_schema.columns" in sql_text:
                return _wshex(json.loads(meta_json))
            if "left(" in sql_text:
                return _wshex(self.prefix_value)
            if "INSERT INTO" in sql_text:
                for idx in range(2):
                    c = derive_credentials(idx)
                    if c.email in sql_text:
                        self.inserted_rows[c.email] = c.password
                return "COMMIT\n"
            raise AssertionError(f"Unexpected SQL: {sql_text}")

        def __call__(self, method: str, url: str, **kwargs: Any) -> HttpResponse:
            body = kwargs.get("body") or b""
            if method == "GET" and url.endswith("/openapi.json"):
                return _json_resp(200, spec)
            if method == "POST" and url.endswith("/token"):
                form = parse_qs(body.decode("utf-8"), keep_blank_values=True)
                u = (form.get("username") or [""])[0]
                if u in self.inserted_rows:
                    return _json_resp(200, {"access_token": f"dbtok-{u}", "token_type": "bearer"})
                return _json_resp(401, {"detail": "Nope"})
            return _json_resp(404, {})

    sb_ok = _FakeDbOAuthSandbox("$pbkdf2-sha256$2")
    seed_apply(sb_ok, SeedPlan(boundaries=[], users=2), http_requester=sb_ok)
    assert any('left("hashed_password"::text, 16)' in q for q in sb_ok.executed_sql)
    assert any("INSERT INTO" in q for q in sb_ok.executed_sql)
    assert not any("pbkdf2_sha256$" in q for q in sb_ok.executed_sql)

    headers = get_identities(
        sb_ok,
        2,
        IdentityMode.MANY_USERS,
        needs_auth=True,
        http_requester=sb_ok,
    )
    assert len({h["Authorization"] for h in headers}) == 2

    # Bcrypt or empty table -> skip insertion & raise MissingAuthConfigError cleanly
    for bad_prefix in ("$2b$12$abcdefghi", None):
        sb_bad = _FakeDbOAuthSandbox(bad_prefix)
        seed_apply(sb_bad, SeedPlan(boundaries=[], users=2), http_requester=sb_bad)
        assert not any("INSERT INTO" in q for q in sb_bad.executed_sql)
        with pytest.raises(MissingAuthConfigError):
            get_identities(
                sb_bad,
                2,
                IdentityMode.MANY_USERS,
                needs_auth=True,
                http_requester=sb_bad,
            )


def test_secret_hygiene_no_password_or_token_in_logs_or_errors(
    caplog: pytest.LogCaptureFixture,
) -> None:
    spec = _oauth_openapi_spec(token_url="token", signup_path="/signup")
    creds0 = derive_credentials(0)

    def _failing_login_http(method: str, url: str, **kwargs: Any) -> HttpResponse:
        del kwargs
        if method == "GET" and url.endswith("/openapi.json"):
            return _json_resp(200, spec)
        return _json_resp(401, {"detail": "Invalid credentials"})

    sandbox = _make_fake_sandbox()
    with (
        caplog.at_level(logging.DEBUG, logger="writeskew.sandbox"),
        pytest.raises(MissingAuthConfigError) as exc_info,
    ):
        get_identities(
            sandbox,
            2,
            IdentityMode.SAME_USER,
            needs_auth=True,
            http_requester=_failing_login_http,
        )

    combined = str(exc_info.value) + "\n" + "\n".join(r.getMessage() for r in caplog.records)
    assert creds0.password not in combined


def test_run_exec_in_db_uses_psql_input_data_when_db_dsn_present() -> None:
    from types import SimpleNamespace

    from writeskew.sandbox.auth_detect import _run_exec_in_db

    seen: list[tuple[str, str]] = []

    class _DockerLike:
        db_dsn = "postgresql://u:secret@db:5432/mydb"

        def exec_in_db(self, cmd: str, *, input_data: str = "") -> SimpleNamespace:
            seen.append((cmd, input_data))
            return SimpleNamespace(stdout="WSHEX:5b5d\n")

    out = _run_exec_in_db(_DockerLike(), "SELECT 1;")
    assert out == "WSHEX:5b5d\n"
    assert len(seen) == 1
    cmd, sql_in = seen[0]
    assert "psql -U u -d mydb" in cmd
    assert "-A -t" in cmd
    assert sql_in == "SELECT 1;"
