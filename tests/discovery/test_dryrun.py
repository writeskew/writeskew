"""Tests for the dry run tracer (Lane A, S1-A-03).

Verifies sending one valid request per data-changing route, capturing its
RequestTrace and SqlEvent lines, FK heuristic resolution, and non-2xx error handling.
"""

from __future__ import annotations

import http.server
import json
import os
import threading
import time
from pathlib import Path
from typing import Any

import pytest

from writeskew.core.models import (
    BugClass,
    IdentityMode,
    RequestTrace,
    Route,
    SqlEvent,
    SqlKind,
    Target,
)
from writeskew.discovery import SqlDiscovery
from writeskew.discovery.catalog import Catalog, TableCatalog
from writeskew.discovery.dryrun import (
    build_request_body,
    dry_run,
    extract_before_values,
    resolve_fk_value,
    skip_reason_for_status,
)


class MockCursor:
    """Mock database cursor for information_schema queries."""

    def __init__(self, tables_and_pks: dict[str, tuple[str, int]]) -> None:
        self.tables_and_pks = tables_and_pks
        self._result: Any = None

    def __enter__(self) -> MockCursor:
        return self

    def __exit__(self, *args: Any) -> None:
        pass

    def execute(self, query: Any, params: Any = None) -> None:
        q = str(query)
        if "information_schema.tables" in q:
            self._result = [(tbl,) for tbl in self.tables_and_pks]
        elif "information_schema.table_constraints" in q:
            tbl = params[0] if params else None
            if tbl and tbl in self.tables_and_pks:
                self._result = (self.tables_and_pks[tbl][0],)
            else:
                self._result = None
        elif "SELECT min(" in q:
            for tbl, (_pk, val) in self.tables_and_pks.items():
                if f'"{tbl}"' in q or tbl in q:
                    self._result = (val,)
                    break
        else:
            self._result = None

    def fetchall(self) -> list[Any]:
        return self._result or []

    def fetchone(self) -> Any:
        return self._result


class MockConnection:
    """Mock connection context manager."""

    def __init__(self, tables_and_pks: dict[str, tuple[str, int]]) -> None:
        self.tables_and_pks = tables_and_pks

    def __enter__(self) -> MockConnection:
        return self

    def __exit__(self, *args: Any) -> None:
        pass

    def cursor(self) -> MockCursor:
        return MockCursor(self.tables_and_pks)


class FakeSandbox:
    """A lightweight in-memory fake Sandbox for unit tests."""

    def __init__(
        self,
        port: int,
        trace_dir: Path,
        tables_and_pks: dict[str, tuple[str, int]] | None = None,
    ) -> None:
        self.host_port = ("127.0.0.1", port)
        self.base_url = f"http://127.0.0.1:{port}"
        self.trace_dir = trace_dir
        self.tables_and_pks = tables_and_pks or {}

    def connect(self) -> MockConnection:
        return MockConnection(self.tables_and_pks)

    def identities(self, n: int, mode: IdentityMode) -> list[dict[str, str]]:
        return [{"Authorization": "Bearer fake-token-123"}]


def test_fk_heuristic_with_existing_table_and_no_such_table() -> None:
    """AC: The FK heuristic is unit-tested, including 'no such table' (field left as 1)."""
    sandbox = FakeSandbox(
        port=8000,
        trace_dir=Path("."),
        tables_and_pks={
            "books": ("id", 3),
            "users": ("id", 10),
            "order_items": ("id", 5),
        },
    )

    # 1. Existing table matching <x>s: book_id -> books (smallest PK is 3)
    assert resolve_fk_value(sandbox, "book_id") == 3
    assert resolve_fk_value(sandbox, "bookId") == 3

    # 2. Existing table matching <x>s: user_id -> users (smallest PK is 10)
    assert resolve_fk_value(sandbox, "user_id") == 10

    # 3. Existing table with underscore prefix: order_item_id -> order_items (smallest PK is 5)
    assert resolve_fk_value(sandbox, "order_item_id") == 5

    # 4. No such table: author_id -> authors / author do not exist -> field left as 1
    assert resolve_fk_value(sandbox, "author_id") == 1
    assert resolve_fk_value(sandbox, "authorId") == 1

    # 5. Non-FK words ending in "id" are not matched (case-sensitive check)
    assert resolve_fk_value(sandbox, "paid") == 1
    assert resolve_fk_value(sandbox, "valid") == 1
    assert resolve_fk_value(sandbox, "uuid") == 1
    assert resolve_fk_value(sandbox, "void") == 1
    assert resolve_fk_value(sandbox, "title") == 1

    # 6. Sandbox without connection
    assert resolve_fk_value(None, "book_id") == 1


def test_build_request_body_schema_and_example() -> None:
    """Verify request body construction with required fields only and example fallback."""
    schema = {
        "type": "object",
        "properties": {
            "title": {"type": "string"},
            "count": {"type": "integer"},
            "active": {"type": "boolean"},
            "status": {"type": "string", "enum": ["draft", "published"]},
            "book_id": {"type": "integer"},
            "paid": {"type": "boolean"},
            "uuid": {"type": "string"},
            "optional_note": {"type": "string"},
        },
        "required": ["title", "count", "active", "status", "book_id", "paid", "uuid"],
    }

    route_from_schema = Route(
        method="POST",
        path="/items",
        changes_data=True,
        request_schema=schema,
    )

    sandbox = FakeSandbox(
        port=8000,
        trace_dir=Path("."),
        tables_and_pks={"books": ("id", 3)},
    )

    body = build_request_body(route_from_schema, sandbox)
    assert body == {
        "title": "writeskew",
        "count": 1,
        "active": False,
        "status": "draft",
        "book_id": 3,
        "paid": False,  # paid: bool is not treated as FK
        "uuid": "writeskew",  # uuid: str is not treated as FK
    }
    # Optional field 'optional_note' was excluded because required fields only
    assert "optional_note" not in body

    # Route with example_body takes precedence as-is (FKs not overwritten)
    route_with_example = Route(
        method="POST",
        path="/items",
        changes_data=True,
        request_schema=schema,
        example_body={"book_id": 99, "title": "custom"},
    )
    body_ex = build_request_body(route_with_example, sandbox)
    assert body_ex == {"book_id": 99, "title": "custom"}


def test_dry_run_executes_data_changing_routes_and_captures_traces(tmp_path: Path) -> None:
    """Verify dry_run sends request with X-Writeskew-Request, reads trace, and skips GET."""
    trace_dir = tmp_path / "traces"
    trace_dir.mkdir()

    received_requests: list[dict[str, Any]] = []

    class MockHandler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            content_len = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(content_len)
            req_id = self.headers.get("X-Writeskew-Request")
            auth = self.headers.get("Authorization")

            received_requests.append(
                {
                    "path": self.path,
                    "body": json.loads(body.decode("utf-8")),
                    "req_id": req_id,
                    "auth": auth,
                }
            )

            # Emit a canned trace event with this request ID
            trace_line = {
                "ts_ns": time.monotonic_ns(),
                "pid": os.getpid(),
                "request_id": req_id,
                "connection_id": 1,
                "txn_seq": 1,
                "kind": "update",
                "statement": "UPDATE books SET stock = stock - 1 WHERE id = 3",
                "parameters": None,
                "tables": ["books"],
                "for_update": False,
                "call_site": {"file": "app/main.py", "line": 42, "function": "checkout"},
            }
            trace_file = trace_dir / f"{os.getpid()}.jsonl"
            with open(trace_file, "a", encoding="utf-8") as f:
                f.write(json.dumps(trace_line) + "\n")

            self.send_response(201)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"order_id": 1}')

        def log_message(self, format, *args):
            return

    server = http.server.HTTPServer(("127.0.0.1", 0), MockHandler)
    server_port = server.server_address[1]
    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()

    try:
        sandbox = FakeSandbox(
            port=server_port,
            trace_dir=trace_dir,
            tables_and_pks={"books": ("id", 3)},
        )

        routes = [
            Route(
                method="GET",
                path="/books",
                changes_data=False,
            ),
            Route(
                method="POST",
                path="/checkout",
                changes_data=True,
                request_schema={
                    "type": "object",
                    "properties": {"book_id": {"type": "integer"}},
                    "required": ["book_id"],
                },
            ),
        ]

        traces = dry_run(sandbox, routes)

        # 1. GET route was skipped
        assert len(traces) == 1
        t = traces[0]
        assert t.route == "POST /checkout"
        assert t.request_id.startswith("dry-") and t.request_id.endswith("-0001")
        assert t.status_code == 201

        # 2. Trace events captured
        assert len(t.events) == 1
        assert t.events[0].kind == SqlKind.UPDATE
        assert t.events[0].tables == ["books"]

        # 3. Request received by mock server
        assert len(received_requests) == 1
        assert received_requests[0]["req_id"] == t.request_id
        assert received_requests[0]["auth"] == "Bearer fake-token-123"
        assert received_requests[0]["body"] == {"book_id": 3}

        # 4. Route example_body filled in
        assert routes[1].example_body == {"book_id": 3}
    finally:
        server.shutdown()
        server.server_close()


def test_dry_run_non_2xx_returned_not_raised(tmp_path: Path) -> None:
    """AC: Non-2xx routes are returned, not raised."""
    trace_dir = tmp_path / "traces"
    trace_dir.mkdir()

    class ErrorHandler(http.server.BaseHTTPRequestHandler):
        def do_DELETE(self):
            self.send_response(404)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"detail": "not found"}')

        def log_message(self, format, *args):
            return

    server = http.server.HTTPServer(("127.0.0.1", 0), ErrorHandler)
    server_port = server.server_address[1]
    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()

    try:
        sandbox = FakeSandbox(port=server_port, trace_dir=trace_dir)
        routes = [
            Route(
                method="DELETE",
                path="/items/99",
                changes_data=True,
            )
        ]

        # Must not raise an exception; returns RequestTrace with status_code 404
        traces = dry_run(sandbox, routes)
        assert len(traces) == 1
        assert traces[0].status_code == 404
        assert traces[0].events == []
    finally:
        server.shutdown()
        server.server_close()


def test_dry_run_unreachable_host_raises_connection_error(tmp_path: Path) -> None:
    """Connection errors to unreachable host raise instead of pretending status 500."""
    sandbox = FakeSandbox(port=65432, trace_dir=tmp_path)
    routes = [
        Route(
            method="POST",
            path="/action",
            changes_data=True,
        )
    ]
    with pytest.raises(OSError):
        dry_run(sandbox, routes)


def test_skip_reason_for_status() -> None:
    """Verify skip reasons for 4xx/5xx status codes (S2-A-03)."""
    assert skip_reason_for_status(422) == "no valid input (422)"
    assert skip_reason_for_status(401) == "needs auth: add [auth]"
    assert skip_reason_for_status(403) == "needs auth: add [auth]"
    assert skip_reason_for_status(500) == "server error (500)"
    assert skip_reason_for_status(502) == "server error (502)"
    assert skip_reason_for_status(404) == "no valid input (404)"
    assert skip_reason_for_status(200) is None
    assert skip_reason_for_status(201) is None


def test_dry_run_records_skip_reason_on_route_and_trace(tmp_path: Path) -> None:
    """Dry run tags routes and RequestTrace objects with their skip reason."""
    trace_dir = tmp_path / "traces"
    trace_dir.mkdir()

    class StatusHandler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            if self.path == "/invalid":
                self.send_response(422)
            elif self.path == "/secret":
                self.send_response(401)
            elif self.path == "/crash":
                self.send_response(500)
            else:
                self.send_response(201)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, format, *args):
            return

    server = http.server.HTTPServer(("127.0.0.1", 0), StatusHandler)
    server_port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()

    try:
        sandbox = FakeSandbox(port=server_port, trace_dir=trace_dir)
        routes = [
            Route(method="POST", path="/invalid", changes_data=True),
            Route(method="POST", path="/secret", changes_data=True),
            Route(method="POST", path="/crash", changes_data=True),
        ]
        traces = dry_run(sandbox, routes)
        assert len(traces) == 3
        assert routes[0].skip_reason == "no valid input (422)"
        assert traces[0].skip_reason == "no valid input (422)"

        assert routes[1].skip_reason == "needs auth: add [auth]"
        assert traces[1].skip_reason == "needs auth: add [auth]"

        assert routes[2].skip_reason == "server error (500)"
        assert traces[2].skip_reason == "server error (500)"
    finally:
        server.shutdown()
        server.server_close()


def test_extract_before_values_keys_by_table_column_at_pk() -> None:
    """extract_before_values queries snapshot and keys results table.column@pk."""
    trace = RequestTrace(
        request_id="dry-0001",
        route="POST /checkout",
        status_code=201,
        events=[
            SqlEvent(
                ts_ns=1,
                pid=1,
                request_id="dry-0001",
                connection_id=1,
                txn_seq=1,
                kind=SqlKind.UPDATE,
                statement="UPDATE books SET stock = %(stock)s WHERE id = %(id)s",
                parameters={"stock": 11, "id": 3},
                tables=["books"],
            )
        ],
    )

    class MockColumnDesc:
        def __init__(self, name: str) -> None:
            self.name = name

    class MockCursor:
        def __init__(self) -> None:
            self.description = [MockColumnDesc("id"), MockColumnDesc("stock")]

        def __enter__(self) -> MockCursor:
            return self

        def __exit__(self, *args: Any) -> None:
            pass

        def execute(self, query: Any, params: Any = None) -> None:
            self.last_query = str(query)

        def fetchone(self) -> Any:
            if hasattr(self, "_checked"):
                return (3, 12)
            self._checked = True
            return (1,)

    class MockConn:
        def __enter__(self) -> MockConn:
            return self

        def __exit__(self, *args: Any) -> None:
            pass

        def cursor(self) -> MockCursor:
            return MockCursor()

    class MockSandboxWithDB:
        def connect(self) -> MockConn:
            return MockConn()

    catalog = Catalog(tables={"books": TableCatalog(name="books", primary_key=["id"])})
    bv = extract_before_values(MockSandboxWithDB(), [trace], catalog=catalog)

    assert bv["books.stock@3"] == 12
    assert bv["books.stock"] == 12
    assert bv["stock@3"] == 12


def test_bookshop_boundary_plan_returns_stock_1_for_book_3() -> None:
    """AC: Bookshop: boundary_plan for /checkout returns stock = 1 for book 3

    with no hard-coded values.
    """
    fixtures_dir = Path(__file__).parents[1] / "fixtures"
    lines = (
        (fixtures_dir / "trace_bookshop_checkout.jsonl").read_text(encoding="utf-8").splitlines()
    )
    events = [SqlEvent.model_validate(json.loads(line)) for line in lines]
    trace = RequestTrace(
        request_id="dry-0001", route="POST /checkout", status_code=201, events=events
    )

    route = Route(method="POST", path="/checkout", changes_data=True)
    target = Target(
        route=route,
        table="books",
        likely_class=BugClass.LIMIT_OVERRUN,
        read_sql="",
        write_sql="",
        read_site=None,
        write_site=None,
        checked_columns=["books.stock"],
    )

    discovery = SqlDiscovery()
    plan = discovery.boundary_plan(target, trace, before_values={"books.stock@3": 12})
    assert len(plan.boundaries) == 1
    b = plan.boundaries[0]
    assert b.table == "books"
    assert b.where == {"id": 3}
    assert b.set == {"stock": 1}
    assert "stock 12 -> 11" in b.reason


def test_dry_run_sends_route_headers_and_records_stub_calls(tmp_path: Path) -> None:
    """AC: dry_run sends Route.headers (Idempotency-Key) and records trace.stub_calls."""
    trace_dir = tmp_path / "traces"
    trace_dir.mkdir()

    received_headers: dict[str, str] = {}

    class HeaderHandler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            content_len = int(self.headers.get("Content-Length", 0))
            self.rfile.read(content_len)
            received_headers["Idempotency-Key"] = self.headers.get("Idempotency-Key", "")
            received_headers["X-Writeskew-Request"] = self.headers.get("X-Writeskew-Request", "")

            req_id = self.headers.get("X-Writeskew-Request")
            trace_line = {
                "ts_ns": time.monotonic_ns(),
                "pid": os.getpid(),
                "request_id": req_id,
                "connection_id": 1,
                "txn_seq": 1,
                "kind": "insert",
                "statement": "INSERT INTO payments VALUES (1)",
                "parameters": None,
                "tables": ["payments"],
                "for_update": False,
                "call_site": {"file": "app/payments.py", "line": 20, "function": "pay"},
            }
            trace_file = trace_dir / f"trace_{req_id}.jsonl"
            trace_file.write_text(json.dumps(trace_line) + "\n", encoding="utf-8")

            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"status": "ok"}')

        def log_message(self, *args: Any) -> None:
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), HeaderHandler)
    port = server.server_port
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()

    try:
        sandbox = FakeSandbox(port=port, trace_dir=trace_dir)
        call_count = [0]

        def stub_calls_mock() -> dict[str, int]:
            return {"stripe": call_count[0]}

        sandbox.stub_calls = stub_calls_mock  # type: ignore[attr-defined]

        orig_do_post = HeaderHandler.do_POST

        def post_with_stub(handler_self: Any) -> None:
            call_count[0] += 1
            orig_do_post(handler_self)

        HeaderHandler.do_POST = post_with_stub  # type: ignore[assignment]

        route = Route(
            method="POST",
            path="/payments",
            changes_data=True,
            headers={"Idempotency-Key": "ws-custom-key-123"},
            request_schema={"type": "object", "properties": {"amount": {"type": "integer"}}},
        )

        traces = dry_run(sandbox, [route])
        assert len(traces) == 1
        trace = traces[0]
        assert trace.status_code == 200
        assert trace.stub_calls == 1
        assert received_headers.get("Idempotency-Key") == "ws-custom-key-123"
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.docker
def test_bookshop_integration_post_checkout_status_201_and_4_events() -> None:
    """AC: On the real bookshop (integration, Thursday), POST /checkout gets status 201

    and a trace with 4 events.
    """
    from writeskew.sandbox.compose import DockerSandbox
    from writeskew.sandbox.driver import write_handoff

    app_dir = Path("racebench/apps/bookshop/planted").resolve()
    sandbox = DockerSandbox(app_dir)
    sandbox.down()

    try:
        sandbox.up()
        write_handoff(sandbox)
        proc = sandbox.exec_in_driver(
            ["python", "-m", "writeskew.discovery.dryrun", "--driver"],
            check=False,
        )
        assert proc.returncode == 0, (
            f"Driver execution failed (code {proc.returncode}):\n{proc.stderr}\n{proc.stdout}"
        )
        assert "POST /checkout -> 201 (4 SQL events)" in proc.stdout
    finally:
        sandbox.down()
