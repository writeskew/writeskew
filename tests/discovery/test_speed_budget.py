"""Tests for Discovery speed budget optimizations (FR-3, S4-A-03).

Verifies:
- In-memory catalog caching across discovery calls.
- Single snapshot across all dry runs (no redundant snapshot/restore when already snapshotted).
- Parallel dry-run requests on independent routes.
- Single-pass trace file reading and request_id indexing.
- Batch inspection of snapshot tables in extract_before_values.
- Foreign key fast-path resolution using catalog metadata.
"""

from __future__ import annotations

import http.server
import json
import threading
import time
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

from writeskew.core.models import (
    CallSite,
    Route,
    SqlEvent,
    SqlKind,
)
from writeskew.discovery import (
    SqlDiscovery,
    clear_catalog_cache,
    dry_run,
    extract_before_values,
    read_catalog,
)
from writeskew.discovery.catalog import Catalog, ColumnInfo, TableCatalog
from writeskew.discovery.dryrun import _route_resource_key
from writeskew.discovery.inputs import resolve_fk_value


class DummySandbox:
    """Minimal sandbox mock for speed budget unit tests."""

    def __init__(
        self,
        port: int = 0,
        trace_dir: Path | None = None,
        dsn: str = "postgresql://localhost/dummy",
    ) -> None:
        self.port = port
        self.trace_dir = trace_dir or Path("/tmp/dummy_traces")
        self.dsn = dsn
        self.snapshot_calls = 0
        self.restore_calls = 0
        self._snapshot_state: Any = None

    @property
    def host_port(self) -> tuple[str, int]:
        return "127.0.0.1", self.port

    def snapshot(self) -> None:
        self.snapshot_calls += 1
        self._snapshot_state = {"snap": True}

    def restore(self) -> None:
        self.restore_calls += 1
        self._snapshot_state = None


def test_catalog_caching_and_clear() -> None:
    """read_catalog caches parsed catalog and clear_catalog_cache flushes it."""
    clear_catalog_cache()

    mock_conn = MagicMock()
    mock_cursor = MagicMock()
    mock_conn.cursor.return_value.__enter__.return_value = mock_cursor

    # Return empty catalog tables
    mock_cursor.fetchall.return_value = []

    sandbox = DummySandbox(dsn="postgresql://test_cache_user@localhost:5432/testdb")
    sandbox.connect = MagicMock(return_value=mock_conn)  # type: ignore[attr-defined]

    # First call: executes query and caches result
    cat1 = read_catalog(sandbox)
    assert isinstance(cat1, Catalog)
    assert sandbox.connect.call_count == 1

    # Second call with use_cache=True: returns cached instance without re-connecting
    cat2 = read_catalog(sandbox)
    assert cat2 is cat1
    assert sandbox.connect.call_count == 1

    # With use_cache=False: re-queries
    cat3 = read_catalog(sandbox, use_cache=False)
    assert sandbox.connect.call_count == 2
    assert cat3 is not cat1

    # After clear_catalog_cache: re-queries
    clear_catalog_cache()
    cat4 = read_catalog(sandbox)
    assert sandbox.connect.call_count == 3
    assert cat4 is not cat1


def test_one_snapshot_for_all_dry_runs() -> None:
    """SqlDiscovery.dry_run skips duplicate snapshot/restore if already snapshotted."""
    sandbox = DummySandbox()
    # Simulate pipeline taking a snapshot beforehand
    sandbox._snapshot_state = {"existing_snapshot": True}

    disco = SqlDiscovery()
    disco._catalog = Catalog(tables={})

    routes = [Route(method="GET", path="/items", changes_data=False)]
    disco.dry_run(sandbox, routes)  # type: ignore[arg-type]

    # Must NOT call snapshot or restore since sandbox was already snapshotted
    assert sandbox.snapshot_calls == 0
    assert sandbox.restore_calls == 0
    assert sandbox._snapshot_state is not None


def test_standalone_discovery_takes_and_restores_snapshot_when_not_already_snapshotted() -> None:
    """When sandbox is not pre-snapshotted, SqlDiscovery.dry_run creates and restores snapshot."""
    sandbox = DummySandbox()
    assert sandbox._snapshot_state is None

    disco = SqlDiscovery()
    disco._catalog = Catalog(tables={})

    routes = [Route(method="GET", path="/items", changes_data=False)]
    disco.dry_run(sandbox, routes)  # type: ignore[arg-type]

    assert sandbox.snapshot_calls == 1
    assert sandbox.restore_calls == 1
    assert sandbox._snapshot_state is None


def test_route_resource_key_partitioning() -> None:
    """_route_resource_key partitions routes by root resource prefix."""
    r1 = Route(method="POST", path="/checkout", changes_data=True)
    r2 = Route(method="POST", path="/books/{id}/reviews", changes_data=True)
    r3 = Route(method="PUT", path="/books/{id}", changes_data=True)
    r4 = Route(method="POST", path="/", changes_data=True)

    assert _route_resource_key(r1) == "checkout"
    assert _route_resource_key(r2) == "books"
    assert _route_resource_key(r3) == "books"
    assert _route_resource_key(r4) == "root"


def test_parallel_dry_run_independent_routes(tmp_path: Path) -> None:
    """Independent routes run concurrently; traces return in order with events."""
    trace_dir = tmp_path / "traces"
    trace_dir.mkdir(parents=True, exist_ok=True)

    active_concurrency = [0]
    max_concurrency = [0]
    lock = threading.Lock()

    class ParallelHandler(http.server.BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            with lock:
                active_concurrency[0] += 1
                if active_concurrency[0] > max_concurrency[0]:
                    max_concurrency[0] = active_concurrency[0]

            req_id = self.headers.get("X-Writeskew-Request", "unknown")
            time.sleep(0.05)  # brief hold to allow concurrent execution

            # Write trace file for this request
            event_line = {
                "ts_ns": time.time_ns(),
                "pid": 1,
                "connection_id": 1,
                "txn_seq": 1,
                "request_id": req_id,
                "kind": "update",
                "statement": f"UPDATE items SET count = 1 WHERE path = '{self.path}'",
                "parameters": None,
                "tables": ["items"],
                "for_update": False,
                "call_site": {"file": "app/main.py", "line": 42, "function": "update_item"},
            }
            trace_file = trace_dir / f"trace_{req_id}.jsonl"
            trace_file.write_text(json.dumps(event_line) + "\n", encoding="utf-8")

            with lock:
                active_concurrency[0] -= 1

            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"status":"ok"}')

        def log_message(self, *args: Any) -> None:
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), ParallelHandler)
    port = server.server_port
    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()

    try:
        sandbox = DummySandbox(port=port, trace_dir=trace_dir)
        routes = [
            Route(method="POST", path="/alpha/run", changes_data=True),
            Route(method="POST", path="/beta/run", changes_data=True),
            Route(method="POST", path="/gamma/run", changes_data=True),
            Route(method="POST", path="/alpha/sub", changes_data=True),
        ]

        t0 = time.perf_counter()
        traces = dry_run(sandbox, routes)  # type: ignore[arg-type]
        duration = time.perf_counter() - t0

        # Concurrency verification: independent routes ran concurrently
        assert max_concurrency[0] > 1, f"Expected concurrency > 1, got {max_concurrency[0]}"

        # Traces match the original routes in order
        assert len(traces) == 4
        assert [t.route for t in traces] == [
            "POST /alpha/run",
            "POST /beta/run",
            "POST /gamma/run",
            "POST /alpha/sub",
        ]

        # Each trace has its captured SQL event mapped correctly from single-pass trace file reading
        for t in traces:
            assert len(t.events) == 1
            assert t.events[0].kind == SqlKind.UPDATE
            assert t.status_code == 200

        # Duration verification: fast parallel execution completes without hangs
        assert duration < 2.0
    finally:
        server.shutdown()
        server.server_close()


def test_batch_snapshot_inspection_in_extract_before_values() -> None:
    """extract_before_values uses batch pg_class lookup for ws_snap_ tables."""

    class MockColumnDesc:
        def __init__(self, name: str) -> None:
            self.name = name

    class MockCursor:
        def __init__(self) -> None:
            self.description = [MockColumnDesc("id"), MockColumnDesc("stock")]
            self.queries: list[str] = []

        def __enter__(self) -> MockCursor:
            return self

        def __exit__(self, *args: Any) -> None:
            pass

        def execute(self, query: Any, params: Any = None) -> None:
            self.queries.append(str(query))

        def fetchall(self) -> Any:
            return [("ws_snap_books",)]

        def fetchone(self) -> Any:
            return (1, 10)

    cur_inst = MockCursor()

    class MockConn:
        def __enter__(self) -> MockConn:
            return self

        def __exit__(self, *args: Any) -> None:
            pass

        def cursor(self) -> MockCursor:
            return cur_inst

    sandbox = DummySandbox()
    sandbox.connect = lambda: MockConn()  # type: ignore[attr-defined]

    trace = MagicMock()
    trace.events = [
        SqlEvent(
            pid=1,
            connection_id=1,
            txn_seq=1,
            ts_ns=1,
            kind=SqlKind.UPDATE,
            statement="UPDATE books SET stock = stock - 1 WHERE id = 1",
            parameters={"id": 1},
            tables=["books"],
            for_update=False,
            call_site=CallSite(file="app/main.py", line=10, function="buy"),
        )
    ]

    vals = extract_before_values(sandbox, [trace])
    assert "books.stock@1" in vals or "books.stock" in vals
    # execute should have been called for batch query and then the SELECT query
    assert any("ws_snap_%" in q for q in cur_inst.queries)


def test_resolve_fk_value_with_catalog_fast_path() -> None:
    """resolve_fk_value uses catalog metadata and skips information_schema."""
    catalog = Catalog(
        tables={
            "books": TableCatalog(
                name="books",
                columns=[ColumnInfo(name="id", type_name="integer", nullable=False)],
                primary_key=["id"],
            )
        }
    )

    mock_conn = MagicMock()
    mock_conn.__enter__.return_value = mock_conn
    mock_cur = MagicMock()
    mock_conn.cursor.return_value.__enter__.return_value = mock_cur
    mock_cur.fetchone.return_value = (42,)

    sandbox = DummySandbox()
    sandbox.connect = MagicMock(return_value=mock_conn)  # type: ignore[attr-defined]

    fk_cache: dict[str, int] = {}
    val = resolve_fk_value(sandbox, "book_id", fk_cache, catalog=catalog)

    assert val == 42
    assert fk_cache["books"] == 42
    # The queries should NOT query information_schema.tables or table_constraints
    for call in mock_cur.execute.call_args_list:
        query_text = str(call[0][0])
        assert "information_schema.table_constraints" not in query_text
        assert "information_schema.tables" not in query_text
