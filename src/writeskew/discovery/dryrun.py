"""Dry run: send one valid request per data-changing route, traced (Lane A, FR-3)."""

from __future__ import annotations

import contextlib
import http.client
import json
import re
import sys
import uuid
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from psycopg import sql

from writeskew.core.interfaces import Sandbox
from writeskew.core.models import IdentityMode, RequestTrace, Route, SqlEvent, SqlKind
from writeskew.discovery.catalog import Catalog
from writeskew.discovery.inputs import (
    _extract_fk_base,
    build_body_from_schema,
    build_path_params,
    build_request_body,
    generate_sample_value,
    resolve_fk_value,
)

# Aliases for backwards compatibility with existing tests and callers
_generate_sample_value = generate_sample_value
_build_body_from_schema = build_body_from_schema

_RE_DELETE = re.compile(
    r"\bDELETE\s+FROM\s+([`\"'\[]?[\w.]+[`\"'\]]?)\s+\bWHERE\b\s+(.*?)(?:$|\bRETURNING\b|\bORDER\b|\bLIMIT\b)",
    re.IGNORECASE | re.DOTALL,
)


def _parse_delete_event(event: SqlEvent) -> tuple[str, dict[str, Any]] | None:
    """Parse a DELETE SqlEvent into (table_name, where_conditions)."""
    clean_sql = re.sub(r"--[^\n]*\n|/\*.*?\*/", " ", event.statement, flags=re.DOTALL).strip()
    match = _RE_DELETE.search(clean_sql)
    if not match:
        return None

    raw_table = match.group(1)
    where_str = match.group(2).strip()
    table_name = raw_table.strip().split(".")[-1].strip("`\"'[] ")
    params = event.parameters

    from writeskew.sandbox.seed import _clean_col_name, _extract_param_value

    where_conditions: dict[str, Any] = {}
    for part in re.split(r"\bAND\b", where_str, flags=re.IGNORECASE):
        part = part.strip()
        if "=" in part:
            col_part, val_part = part.split("=", 1)
            col_name = _clean_col_name(col_part)
            val = _extract_param_value(val_part, params)
            if val is not None:
                where_conditions[col_name] = val

    return table_name, where_conditions


def skip_reason_for_status(status_code: int) -> str | None:
    """Determine the skip reason for an HTTP status code from the dry run (FR-3, S2-A-03)."""
    if 200 <= status_code < 300:
        return None
    if status_code == 422:
        return "no valid input (422)"
    if status_code in {401, 403}:
        return "needs auth: add [auth]"
    if status_code == 500:
        return "server error (500)"
    if 500 <= status_code < 600:
        return f"server error ({status_code})"
    if 400 <= status_code < 500:
        return f"no valid input ({status_code})"
    return f"HTTP error ({status_code})"


def extract_before_values(
    sandbox: Sandbox | Any,
    traces: list[RequestTrace],
    catalog: Catalog | None = None,
) -> dict[str, Any]:
    """Read pre-dry-run values of rows touched by UPDATE/DELETE in dry-run traces (FR-10, S2-A-03).

    Reads from snapshot copies (ws_snap_<table>) if present, or tables directly.
    Returns dict keyed table.column@pk (e.g. 'books.stock@3').
    """
    from writeskew.sandbox.seed import _parse_update_event

    before_values: dict[str, Any] = {}
    connect_fn = getattr(sandbox, "connect", None)
    if not callable(connect_fn):
        return before_values

    records: list[tuple[str, dict[str, Any]]] = []
    for t in traces:
        for ev in t.events:
            kind_str = ev.kind.value if isinstance(ev.kind, SqlKind) else str(ev.kind).lower()
            if kind_str == "update":
                parsed = _parse_update_event(ev)
                if parsed:
                    tbl, _sets, wheres = parsed
                    if wheres:
                        records.append((tbl, wheres))
            elif kind_str == "delete":
                parsed_del = _parse_delete_event(ev)
                if parsed_del:
                    tbl, wheres = parsed_del
                    if wheres:
                        records.append((tbl, wheres))

    if not records:
        return before_values

    try:
        with connect_fn() as conn:
            cur_ctx = conn.cursor()
            cur = cur_ctx.__enter__() if hasattr(cur_ctx, "__enter__") else cur_ctx
            try:
                # S4-A-03: Batch inspect all snapshot tables once
                existing_snaps: set[str] = set()
                try:
                    cur.execute(
                        """
                        SELECT c.relname FROM pg_class c
                        JOIN pg_namespace n ON n.oid = c.relnamespace
                        WHERE n.nspname = 'public' AND c.relname LIKE 'ws_snap_%';
                        """
                    )
                    existing_snaps = {row[0].lower() for row in cur.fetchall()}
                except Exception:
                    existing_snaps = set()

                for tbl, wheres in records:
                    snap_tbl = f"ws_snap_{tbl}"
                    if snap_tbl.lower() in existing_snaps:
                        target_tbl = snap_tbl
                    else:
                        # Fallback for mock cursors without LIKE 'ws_snap_%' handling
                        target_tbl = tbl
                        with contextlib.suppress(Exception):
                            cur.execute(
                                """
                                SELECT 1 FROM pg_class c
                                JOIN pg_namespace n ON n.oid = c.relnamespace
                                WHERE n.nspname = 'public' AND c.relname = %s
                                """,
                                (snap_tbl,),
                            )
                            if cur.fetchone():
                                target_tbl = snap_tbl

                    where_clauses = [
                        sql.SQL("{} = {}").format(
                            sql.Identifier(col.split(".")[-1].strip("`\"'[] ")),
                            sql.Literal(val),
                        )
                        for col, val in sorted(wheres.items())
                    ]
                    query = sql.SQL("SELECT * FROM {} WHERE {}").format(
                        sql.Identifier("public", target_tbl),
                        sql.SQL(" AND ").join(where_clauses),
                    )
                    cur.execute(query)
                    res = cur.fetchone()
                    if res and cur.description:
                        row_dict = {desc.name: res[idx] for idx, desc in enumerate(cur.description)}
                        pk_col = "id"
                        if catalog is not None:
                            tc = catalog.table(tbl)
                            if tc is not None and tc.primary_key:
                                pk_col = tc.primary_key[0]
                        pk_val = row_dict.get(pk_col) or next(iter(wheres.values()), None)
                        for col_name, val in row_dict.items():
                            if pk_val is not None:
                                before_values[f"{tbl}.{col_name}@{pk_val}"] = val
                                before_values[f"{col_name}@{pk_val}"] = val
                            before_values[f"{tbl}.{col_name}"] = val
                            before_values[col_name] = val
                        if pk_val is not None:
                            before_values[pk_val] = row_dict
                        where_tuple = tuple(sorted(wheres.items()))
                        before_values[where_tuple] = row_dict
            finally:
                if hasattr(cur_ctx, "__exit__"):
                    cur_ctx.__exit__(None, None, None)
                elif hasattr(cur, "close"):
                    cur.close()
    except Exception:
        pass

    return before_values


def _get_auth_headers(sandbox: Sandbox) -> dict[str, str]:
    """Obtain auth headers from sandbox identities."""
    try:
        identities = sandbox.identities(1, IdentityMode.SAME_USER)
        if identities and isinstance(identities, list) and len(identities) > 0:
            return dict(identities[0])
    except (NotImplementedError, AttributeError):
        pass

    return {}


def _route_resource_key(route: Route) -> str:
    """Group routes by resource path for parallel dry-run execution (S4-A-03)."""
    clean = route.path.strip("/")
    if not clean:
        return "root"
    return clean.split("/")[0]


def _execute_single_route(
    idx: int,
    route: Route,
    sandbox: Sandbox,
    run_id: str,
    auth_headers: dict[str, str],
    host: str,
    port: int,
    catalog: Catalog | None = None,
    fk_cache: dict[str, int] | None = None,
) -> tuple[int, Route, str, int, int]:
    """Execute a single dry run request and return results tuple."""
    if fk_cache is None:
        fk_cache = {}

    request_id = f"dry-{run_id}-{idx:04d}"

    body = build_request_body(route, sandbox, fk_cache, catalog=catalog)
    if route.example_body is None and body is not None:
        route.example_body = dict(body)

    body_bytes: bytes | None = None
    headers = {"X-Writeskew-Request": request_id}
    if auth_headers:
        headers.update(auth_headers)
    if route.headers:
        headers.update(route.headers)

    if body is not None:
        headers["Content-Type"] = "application/json"
        body_bytes = json.dumps(body).encode("utf-8")

    # Resolve path parameters using FK heuristic
    path_params = build_path_params(route, sandbox, fk_cache, catalog=catalog)
    route.path_params.update(path_params)
    full_path = route.path
    for param, val in route.path_params.items():
        full_path = full_path.replace(f"{{{param}}}", str(val))

    stub_before: dict[str, int] = {}
    if hasattr(sandbox, "stub_calls") and callable(sandbox.stub_calls):
        with contextlib.suppress(Exception):
            stub_before = sandbox.stub_calls() or {}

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

    diff_stubs = 0
    if hasattr(sandbox, "stub_calls") and callable(sandbox.stub_calls):
        with contextlib.suppress(Exception):
            stub_after = sandbox.stub_calls() or {}
            diff_stubs = sum(stub_after.values()) - sum(stub_before.values())
            if diff_stubs < 0:
                diff_stubs = sum(stub_after.values())

    if diff_stubs > 0 and not any(k.lower() == "idempotency-key" for k in route.headers):
        route.headers["Idempotency-Key"] = f"ws-{uuid.uuid4()}"

    return (idx, route, request_id, status_code, max(0, diff_stubs))


def dry_run(
    sandbox: Sandbox,
    routes: list[Route],
    catalog: Catalog | None = None,
) -> list[RequestTrace]:
    """Send one valid request per data-changing route, traced (FR-3, S4-A-03).

    Independent routes (differing root paths) are executed in parallel.
    Returns a list of RequestTrace objects containing the HTTP status and
    the captured SqlEvent lines. Also fills route.example_body and
    route.path_params with the exact values sent.
    """
    traces: list[RequestTrace] = []
    target_routes = [r for r in routes if r.changes_data]
    if not target_routes:
        return traces

    run_id = uuid.uuid4().hex[:8]
    auth_headers = _get_auth_headers(sandbox)
    host, port = sandbox.host_port

    # Group routes by root resource path: routes touching same resource execute in sequence,
    # independent resource groups execute concurrently (S4-A-03).
    groups: dict[str, list[tuple[int, Route]]] = defaultdict(list)
    for idx, route in enumerate(target_routes, start=1):
        key = _route_resource_key(route)
        groups[key].append((idx, route))

    executed_results: list[tuple[int, Route, str, int, int]] = []

    def _execute_group(
        group_routes: list[tuple[int, Route]],
    ) -> list[tuple[int, Route, str, int, int]]:
        group_fk_cache: dict[str, int | str] = {}
        res = []
        for idx, route in group_routes:
            item = _execute_single_route(
                idx=idx,
                route=route,
                sandbox=sandbox,
                run_id=run_id,
                auth_headers=auth_headers,
                host=host,
                port=port,
                catalog=catalog,
                fk_cache=group_fk_cache,
            )
            res.append(item)
            # Invalidate FK cache when a POST succeeds so subsequent PATCH/DELETE see new rows
            if route.method.upper() == "POST" and 200 <= item[3] < 300:
                group_fk_cache.clear()
        return res

    if len(groups) <= 1:
        # Single group: execute sequentially
        for group in groups.values():
            executed_results.extend(_execute_group(group))
    else:
        # Multiple independent groups: execute in parallel
        max_workers = min(4, len(groups))
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = [executor.submit(_execute_group, grp) for grp in groups.values()]
            for f in futures:
                executed_results.extend(f.result())

    # Sort results by original route index
    executed_results.sort(key=lambda r: r[0])

    # Single-pass read of trace files from sandbox.trace_dir (S4-A-03)
    events_by_request_id: dict[str, list[SqlEvent]] = defaultdict(list)
    trace_dir = getattr(sandbox, "trace_dir", None)
    if trace_dir is not None and isinstance(trace_dir, Path) and trace_dir.exists():
        for p in sorted(trace_dir.glob("*.jsonl")):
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
                    req_id = data.get("request_id")
                    if req_id:
                        events_by_request_id[req_id].append(SqlEvent.model_validate(data))
                except Exception:
                    continue

    for evs in events_by_request_id.values():
        evs.sort(key=lambda e: e.ts_ns)

    for _idx, route, request_id, status_code, diff_stubs in executed_results:
        events = events_by_request_id.get(request_id, [])
        skip_reason = skip_reason_for_status(status_code)
        if skip_reason:
            route.skip_reason = skip_reason

        traces.append(
            RequestTrace(
                request_id=request_id,
                route=route.key,
                status_code=status_code,
                events=events,
                skip_reason=skip_reason,
                stub_calls=diff_stubs,
            )
        )

    return traces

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
            succeeded = sum(1 for t in traces if 200 <= t.status_code < 300)
            print(f"  {succeeded} of {len(traces)} data-changing routes succeeded (2xx)")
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


__all__ = [
    "_build_body_from_schema",
    "_extract_fk_base",
    "_generate_sample_value",
    "_route_resource_key",
    "build_body_from_schema",
    "build_path_params",
    "build_request_body",
    "dry_run",
    "extract_before_values",
    "generate_sample_value",
    "resolve_fk_value",
    "skip_reason_for_status",
]
