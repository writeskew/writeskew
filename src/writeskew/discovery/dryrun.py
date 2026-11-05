"""Dry run: send one valid request per data-changing route, traced (Lane A, FR-3)."""

from __future__ import annotations

import http.client
import json
import re
import sys
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, inspect, text

from writeskew.core.interfaces import Sandbox
from writeskew.core.models import IdentityMode, RequestTrace, Route, SqlEvent

_RE_FK = re.compile(r"^([a-zA-Z0-9]+)(?:_id|Id|_ID)$", re.IGNORECASE)
_FK_CACHE: dict[tuple[str, str], int] = {}


def resolve_fk_value(db_dsn: str | None, field_name: str) -> int:
    """Find the smallest existing primary key for a field named <x>_id or <x>Id.

    If no such table exists or the database cannot be queried, returns 1.
    """
    if not db_dsn:
        return 1

    match = _RE_FK.match(field_name)
    if not match:
        return 1

    cache_key = (db_dsn, field_name)
    if cache_key in _FK_CACHE:
        return _FK_CACHE[cache_key]

    base = match.group(1).lower()
    candidates = [f"{base}s", f"{base}es", base]

    try:
        dsn = db_dsn
        if dsn.startswith("postgres://"):
            dsn = "postgresql://" + dsn[len("postgres://") :]

        engine = create_engine(dsn)
        with engine.connect() as conn:
            insp = inspect(conn)
            table_map = {t.lower(): t for t in insp.get_table_names()}

            target_table = None
            for cand in candidates:
                if cand in table_map:
                    target_table = table_map[cand]
                    break

            if not target_table:
                _FK_CACHE[cache_key] = 1
                return 1

            pk_cols = insp.get_pk_constraint(target_table).get("constrained_columns", [])
            pk_col = pk_cols[0] if pk_cols else "id"

            result = conn.execute(text(f'SELECT min("{pk_col}") FROM "{target_table}"')).scalar()
            if result is not None:
                val = int(result)
                _FK_CACHE[cache_key] = val
                return val
    except Exception:
        pass

    _FK_CACHE[cache_key] = 1
    return 1


def _generate_sample_value(
    prop_schema: dict[str, Any],
    prop_name: str,
    db_dsn: str | None,
) -> Any:
    """Generate a sample value adhering to OpenAPI schema constraints."""
    # Enums: first value
    if prop_schema.get("enum"):
        return prop_schema["enum"][0]

    # Foreign key heuristic
    if _RE_FK.match(prop_name):
        return resolve_fk_value(db_dsn, prop_name)

    prop_type = prop_schema.get("type")
    if prop_type == "string":
        return "writeskew"
    if prop_type in {"integer", "number"}:
        return 1
    if prop_type == "boolean":
        return False
    if prop_type == "array":
        items = prop_schema.get("items", {})
        return [_generate_sample_value(items, f"{prop_name}_item", db_dsn)]
    if prop_type == "object":
        return _build_body_from_schema(prop_schema, db_dsn)

    return 1


def _build_body_from_schema(schema: dict[str, Any], db_dsn: str | None) -> dict[str, Any]:
    """Construct minimal payload for required fields defined in schema."""
    body: dict[str, Any] = {}
    properties = schema.get("properties", {})
    required = schema.get("required", [])

    for field_name in required:
        prop_schema = properties.get(field_name, {})
        body[field_name] = _generate_sample_value(prop_schema, field_name, db_dsn)

    return body


def build_request_body(route: Route, db_dsn: str | None) -> dict[str, Any] | None:
    """Build the request body using example_body or required schema fields."""
    if route.example_body is not None:
        body = dict(route.example_body)
        for k in list(body.keys()):
            if _RE_FK.match(k):
                fk_val = resolve_fk_value(db_dsn, k)
                if fk_val != 1:
                    body[k] = fk_val
        return body

    if route.request_schema:
        return _build_body_from_schema(route.request_schema, db_dsn)

    return None


def _get_auth_headers(sandbox: Sandbox) -> dict[str, str]:
    """Obtain auth headers from sandbox identities or config."""
    try:
        identities = sandbox.identities(1, IdentityMode.SAME_USER)
        if identities and isinstance(identities, list) and len(identities) > 0:
            return dict(identities[0])
    except (NotImplementedError, Exception):
        pass

    cfg = getattr(sandbox, "config", None)
    if cfg and getattr(cfg, "auth", None) and cfg.auth.header:
        raw = cfg.auth.header.replace("{id}", "1")
        k, _, v = raw.partition(":")
        return {k.strip(): v.strip()}

    return {}


def dry_run(sandbox: Sandbox, routes: list[Route]) -> list[RequestTrace]:
    """Send one valid request per data-changing route, traced.

    Returns a list of RequestTrace objects containing the HTTP status and
    the captured SqlEvent lines.
    """
    traces: list[RequestTrace] = []
    target_routes = [r for r in routes if r.changes_data]

    auth_headers = _get_auth_headers(sandbox)
    host, port = sandbox.host_port

    for idx, route in enumerate(target_routes, start=1):
        request_id = f"dry-{idx:04d}"

        body = build_request_body(route, sandbox.db_dsn)
        body_bytes: bytes | None = None
        headers = {"X-Writeskew-Request": request_id}
        if auth_headers:
            headers.update(auth_headers)

        if body is not None:
            headers["Content-Type"] = "application/json"
            body_bytes = json.dumps(body).encode("utf-8")

        # Resolve path parameters
        full_path = route.path
        if "{" in full_path:
            for param in re.findall(r"\{([^}]+)\}", route.path):
                val = resolve_fk_value(sandbox.db_dsn, param) if _RE_FK.match(param) else 1
                full_path = full_path.replace(f"{{{param}}}", str(val))

        # Send HTTP request via stdlib http.client
        status_code = 500
        try:
            conn = http.client.HTTPConnection(host, port, timeout=10.0)
            try:
                conn.request(route.method, full_path, body=body_bytes, headers=headers)
                resp = conn.getresponse()
                status_code = resp.status
                resp.read()
            finally:
                conn.close()
        except Exception:
            pass

        # Read trace files from sandbox.trace_dir
        events: list[SqlEvent] = []
        if sandbox.trace_dir.exists():
            for p in sorted(sandbox.trace_dir.glob("*.jsonl")):
                try:
                    for line in p.read_text(encoding="utf-8").splitlines():
                        line = line.strip()
                        if not line:
                            continue
                        data = json.loads(line)
                        if data.get("request_id") == request_id:
                            events.append(SqlEvent.model_validate(data))
                except Exception:
                    pass

        events.sort(key=lambda e: e.ts_ns)

        traces.append(
            RequestTrace(
                request_id=request_id,
                route=route.key,
                status_code=status_code,
                events=events,
            )
        )

    return traces


def main() -> None:
    """CLI entrypoint for running dry_run against an app in the Docker sandbox."""
    if len(sys.argv) > 1 and sys.argv[1] in {"-h", "--help"}:
        print("Usage: python -m writeskew.discovery.dryrun [APP_DIR]")
        return

    app_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("racebench/apps/bookshop/planted")

    try:
        from writeskew.discovery.openapi import fetch_openapi, routes_from_openapi
        from writeskew.sandbox.compose import DockerSandbox

        sandbox = DockerSandbox(app_dir)
        print(f"Starting sandbox for {app_dir}...")
        sandbox.up()
        try:
            spec = fetch_openapi(f"{sandbox.base_url}/openapi.json")
            routes = routes_from_openapi(spec)
            print(f"Found {len(routes)} routes. Executing dry run...")
            traces = dry_run(sandbox, routes)
            for t in traces:
                print(f"  {t.route} -> {t.status_code} ({len(t.events)} SQL events)")
        finally:
            print("Stopping sandbox...")
            sandbox.down()
    except Exception as err:
        print(f"Dry run execution stopped: {err}")


if __name__ == "__main__":
    main()
