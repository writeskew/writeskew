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
from sqlalchemy import create_engine, text

from writeskew.core.models import IdentityMode, Route, SqlKind
from writeskew.discovery.dryrun import (
    _FK_CACHE,
    build_request_body,
    dry_run,
    resolve_fk_value,
)


@pytest.fixture(autouse=True)
def clear_fk_cache():
    """Clear FK resolution cache between tests."""
    _FK_CACHE.clear()
    yield
    _FK_CACHE.clear()


def test_fk_heuristic_with_existing_table_and_no_such_table(tmp_path: Path) -> None:
    """AC: The FK heuristic is unit-tested, including 'no such table' (field left as 1)."""
    db_file = tmp_path / "fk_test.db"
    dsn = f"sqlite:///{db_file}"
    engine = create_engine(dsn)

    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE books (id INTEGER PRIMARY KEY, title TEXT)"))
        conn.execute(text("INSERT INTO books (id, title) VALUES (3, 'Book Three')"))
        conn.execute(text("INSERT INTO books (id, title) VALUES (7, 'Book Seven')"))

        conn.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT)"))
        conn.execute(text("INSERT INTO users (id, name) VALUES (10, 'User Ten')"))

    # 1. Existing table matching <x>s: book_id -> books (smallest PK is 3)
    assert resolve_fk_value(dsn, "book_id") == 3
    assert resolve_fk_value(dsn, "bookId") == 3

    # 2. Existing table matching <x>s: user_id -> users (smallest PK is 10)
    assert resolve_fk_value(dsn, "user_id") == 10

    # 3. No such table: author_id -> authors / author do not exist -> field left as 1
    assert resolve_fk_value(dsn, "author_id") == 1
    assert resolve_fk_value(dsn, "authorId") == 1

    # 4. Non-matching field name
    assert resolve_fk_value(dsn, "title") == 1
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
            "author_id": {"type": "integer"},
            "optional_note": {"type": "string"},
        },
        "required": ["title", "count", "active", "status", "author_id"],
    }

    route_from_schema = Route(
        method="POST",
        path="/items",
        changes_data=True,
        request_schema=schema,
    )

    body = build_request_body(route_from_schema, db_dsn=None)
    assert body == {
        "title": "writeskew",
        "count": 1,
        "active": False,
        "status": "draft",
        "author_id": 1,
    }
    # Optional field 'optional_note' was excluded because required fields only
    assert "optional_note" not in body

    # Route with example_body takes precedence
    route_with_example = Route(
        method="POST",
        path="/items",
        changes_data=True,
        request_schema=schema,
        example_body={"title": "custom", "count": 42},
    )
    body_ex = build_request_body(route_with_example, db_dsn=None)
    assert body_ex == {"title": "custom", "count": 42}


class FakeSandbox:
    """A lightweight in-memory fake Sandbox for unit tests."""

    def __init__(self, port: int, trace_dir: Path, db_dsn: str) -> None:
        self.host_port = ("127.0.0.1", port)
        self.base_url = f"http://127.0.0.1:{port}"
        self.trace_dir = trace_dir
        self.db_dsn = db_dsn

    def identities(self, n: int, mode: IdentityMode) -> list[dict[str, str]]:
        return [{"Authorization": "Bearer fake-token-123"}]


def test_dry_run_executes_data_changing_routes_and_captures_traces(tmp_path: Path) -> None:
    """Verify dry_run sends request with X-Writeskew-Request, reads trace, and skips GET."""
    trace_dir = tmp_path / "traces"
    trace_dir.mkdir()
    db_file = tmp_path / "app.db"
    dsn = f"sqlite:///{db_file}"

    # Setup database with books table
    engine = create_engine(dsn)
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE books (id INTEGER PRIMARY KEY, stock INT)"))
        conn.execute(text("INSERT INTO books (id, stock) VALUES (3, 10)"))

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
        sandbox = FakeSandbox(port=server_port, trace_dir=trace_dir, db_dsn=dsn)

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
        assert t.request_id == "dry-0001"
        assert t.status_code == 201

        # 2. Trace events captured
        assert len(t.events) == 1
        assert t.events[0].kind == SqlKind.UPDATE
        assert t.events[0].tables == ["books"]

        # 3. Request received by mock server
        assert len(received_requests) == 1
        assert received_requests[0]["req_id"] == "dry-0001"
        assert received_requests[0]["auth"] == "Bearer fake-token-123"
        assert received_requests[0]["body"] == {"book_id": 3}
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
        sandbox = FakeSandbox(port=server_port, trace_dir=trace_dir, db_dsn="")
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


@pytest.mark.docker
def test_bookshop_integration_post_checkout_status_201_and_4_events() -> None:
    """AC: On the real bookshop (integration, Thursday), POST /checkout gets status 201

    and a trace with 4 events.
    """
    from writeskew.discovery.openapi import fetch_openapi, routes_from_openapi
    from writeskew.sandbox.compose import DockerSandbox

    app_dir = Path("racebench/apps/bookshop/planted").resolve()
    sandbox = DockerSandbox(app_dir)
    sandbox.down()

    try:
        sandbox.up()
        spec = fetch_openapi(f"{sandbox.base_url}/openapi.json")
        routes = routes_from_openapi(spec)

        traces = dry_run(sandbox, routes)
        checkout_traces = [t for t in traces if t.route == "POST /checkout"]
        assert len(checkout_traces) == 1
        ct = checkout_traces[0]
        assert ct.status_code == 201
        assert len(ct.events) == 4
    finally:
        sandbox.down()
