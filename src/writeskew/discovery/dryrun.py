"""Dry run: send one valid request per data-changing route, traced (Lane A, FR-3)."""

from __future__ import annotations

import http.client
import json
import re
import sys
import uuid
from pathlib import Path
from typing import Any

from psycopg import sql

from writeskew.core.interfaces import Sandbox
from writeskew.core.models import IdentityMode, RequestTrace, Route, SqlEvent


def _extract_fk_base(field_name: str) -> str | None:
    """Extract table base name if field ends with _id or Id (case-sensitive).

    Does not match names ending in 'id' that are not foreign keys (e.g. paid, valid, uuid, void).
    """
    if field_name.endswith("_id"):
        base = field_name[:-3]
    elif field_name.endswith("Id") and len(field_name) > 2:
        base = field_name[:-2]
    else:
        return None
    return base if base else None


def resolve_fk_value(
    sandbox: Sandbox | Any,
    field_name: str,
    cache: dict[str, int] | None = None,
) -> int:
    """Find the smallest existing primary key for a field named <x>_id or <x>Id.

    Queries information_schema over sandbox.connect() through the database guard.
    If no such table exists or the database cannot be queried, returns 1.
    """
    base = _extract_fk_base(field_name)
    if not base:
        return 1

    base_lower = base.lower()
    candidates = [f"{base_lower}s", f"{base_lower}es", base_lower]

    if cache is not None:
        for cand in candidates:
            if cand in cache:
                return cache[cand]

    connect_fn = getattr(sandbox, "connect", None)
    if not callable(connect_fn):
        if callable(sandbox):
            connect_fn = sandbox
        else:
            return 1

    try:
        with connect_fn() as conn, conn.cursor() as cur:
            cur.execute(
                """
                    SELECT table_name
                    FROM information_schema.tables
                    WHERE table_schema = 'public' AND table_type = 'BASE TABLE';
                    """
            )
            existing_tables = {row[0].lower(): row[0] for row in cur.fetchall()}

            target_table = None
            for cand in candidates:
                if cand in existing_tables:
                    target_table = existing_tables[cand]
                    break

            if not target_table:
                return 1

            cur.execute(
                """
                    SELECT kcu.column_name
                    FROM information_schema.table_constraints tc
                    JOIN information_schema.key_column_usage kcu
                        ON tc.constraint_name = kcu.constraint_name
                        AND tc.table_schema = kcu.table_schema
                    WHERE tc.constraint_type = 'PRIMARY KEY'
                        AND tc.table_schema = 'public'
                        AND tc.table_name = %s
                    ORDER BY kcu.ordinal_position
                    LIMIT 1;
                    """,
                (target_table,),
            )
            row = cur.fetchone()
            pk_col = row[0] if row else "id"

            query = sql.SQL("SELECT min({}) FROM {}").format(
                sql.Identifier(pk_col),
                sql.Identifier(target_table),
            )
            cur.execute(query)
            res = cur.fetchone()
            if res and res[0] is not None:
                val = int(res[0])
                if cache is not None:
                    cache[target_table.lower()] = val
                return val
    except Exception:
        pass

    return 1


def _generate_sample_value(
    prop_schema: dict[str, Any],
    prop_name: str,
    sandbox: Sandbox | None,
    fk_cache: dict[str, int] | None = None,
) -> Any:
    """Generate a sample value adhering to OpenAPI schema constraints."""
    if prop_schema.get("enum"):
        return prop_schema["enum"][0]

    prop_type = prop_schema.get("type")

    # Apply FK heuristic only to integer fields
    if (prop_type in {"integer", "number"} or prop_type is None) and _extract_fk_base(
        prop_name
    ) is not None:
        return resolve_fk_value(sandbox, prop_name, fk_cache)

    if prop_type == "string":
        return "writeskew"
    if prop_type in {"integer", "number"}:
        return 1
    if prop_type == "boolean":
        return False
    if prop_type == "array":
        items = prop_schema.get("items", {})
        return [_generate_sample_value(items, f"{prop_name}_item", sandbox, fk_cache)]
    if prop_type == "object":
        return _build_body_from_schema(prop_schema, sandbox, fk_cache)

    return 1


def _build_body_from_schema(
    schema: dict[str, Any],
    sandbox: Sandbox | None,
    fk_cache: dict[str, int] | None = None,
) -> dict[str, Any]:
    """Construct minimal payload for required fields defined in schema."""
    body: dict[str, Any] = {}
    properties = schema.get("properties", {})
    required = schema.get("required", [])

    for field_name in required:
        prop_schema = properties.get(field_name, {})
        body[field_name] = _generate_sample_value(prop_schema, field_name, sandbox, fk_cache)

    return body


def build_request_body(
    route: Route,
    sandbox: Sandbox | None = None,
    fk_cache: dict[str, int] | None = None,
) -> dict[str, Any] | None:
    """Build the request body using example_body or required schema fields.

    Uses example_body as-is if set; otherwise builds one from request_schema.
    """
    if route.example_body is not None:
        return dict(route.example_body)

    if route.request_schema:
        return _build_body_from_schema(route.request_schema, sandbox, fk_cache)

    return None


def _get_auth_headers(sandbox: Sandbox) -> dict[str, str]:
    """Obtain auth headers from sandbox identities."""
    try:
        identities = sandbox.identities(1, IdentityMode.SAME_USER)
        if identities and isinstance(identities, list) and len(identities) > 0:
            return dict(identities[0])
    except (NotImplementedError, AttributeError):
        pass

    return {}


def dry_run(sandbox: Sandbox, routes: list[Route]) -> list[RequestTrace]:
    """Send one valid request per data-changing route, traced.

    Returns a list of RequestTrace objects containing the HTTP status and
    the captured SqlEvent lines. Also fills route.example_body and
    route.path_params with the exact values sent.
    """
    traces: list[RequestTrace] = []
    target_routes = [r for r in routes if r.changes_data]
    run_id = uuid.uuid4().hex[:8]
    fk_cache: dict[str, int] = {}

    auth_headers = _get_auth_headers(sandbox)
    host, port = sandbox.host_port

    for idx, route in enumerate(target_routes, start=1):
        request_id = f"dry-{run_id}-{idx:04d}"

        body = build_request_body(route, sandbox, fk_cache)
        if route.example_body is None and body is not None:
            route.example_body = dict(body)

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
                val = resolve_fk_value(sandbox, param, fk_cache) if _extract_fk_base(param) else 1
                route.path_params[param] = val
                full_path = full_path.replace(f"{{{param}}}", str(val))

        # Send HTTP request via stdlib http.client
        # Connection errors (host unreachable, connection refused) raise;
        # only real HTTP responses are recorded as status_code.
        conn = http.client.HTTPConnection(host, port, timeout=10.0)
        try:
            conn.request(route.method, full_path, body=body_bytes, headers=headers)
            resp = conn.getresponse()
            status_code = resp.status
            resp.read()
        finally:
            conn.close()

        # Read trace files from sandbox.trace_dir
        # Wrap each line individually so one bad line doesn't drop the rest.
        events: list[SqlEvent] = []
        if sandbox.trace_dir.exists():
            for p in sorted(sandbox.trace_dir.glob("*.jsonl")):
                try:
                    content = p.read_text(encoding="utf-8")
                except Exception:
                    continue
                for line in content.splitlines():
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        data = json.loads(line)
                        if data.get("request_id") == request_id:
                            events.append(SqlEvent.model_validate(data))
                    except Exception:
                        continue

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
        print("Usage: python -m writeskew.discovery.dryrun [APP_DIR] [--driver]")
        return

    if "--driver" in sys.argv:
        from writeskew.discovery.openapi import fetch_openapi, routes_from_openapi
        from writeskew.sandbox.driver import DriverSandbox

        with DriverSandbox.from_handoff() as sandbox:
            spec = fetch_openapi(sandbox.base_url)
            routes = routes_from_openapi(spec)
            traces = dry_run(sandbox, routes)
            for t in traces:
                print(f"  {t.route} -> {t.status_code} ({len(t.events)} SQL events)")
        return

    # Running on the host: orchestrate Docker sandbox and execute in driver
    app_dir = (
        Path(sys.argv[1])
        if len(sys.argv) > 1 and not sys.argv[1].startswith("-")
        else Path("racebench/apps/bookshop/planted")
    )

    from writeskew.sandbox.compose import DockerSandbox
    from writeskew.sandbox.driver import write_handoff

    sandbox = DockerSandbox(app_dir)
    print(f"Starting sandbox for {app_dir}...")
    sandbox.up()
    try:
        write_handoff(sandbox)
        proc = sandbox.exec_in_driver(
            ["python", "-m", "writeskew.discovery.dryrun", "--driver"],
            check=False,
        )
        if proc.stdout:
            print(proc.stdout, end="")
        if proc.stderr:
            print(proc.stderr, end="", file=sys.stderr)
        if proc.returncode != 0:
            sys.exit(proc.returncode)
    finally:
        print("Stopping sandbox...")
        sandbox.down()


if __name__ == "__main__":
    main()
