"""Tests for request start and end trace lines in the SQL hook (Lane B, S3-B-03).

Verifies that Starlette/FastAPI requests emit:
- kind: "other", statement: "-- request start" before handler execution
- kind: "other", statement: "-- request end" after handler completion (even on errors)
- same request ID as the request's SQL statements
- start precedes SQL, SQL precedes end
- no lines for non-HTTP scopes or requests without X-Writeskew-Request
- handlers without SQL emit both start and end
- concurrent requests produce overlapping intervals
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.pool import StaticPool

from writeskew.agent import hook


@pytest.fixture(autouse=True)
def clean_hook_state():
    """Ensure hook is uninstalled before and after each test."""
    hook.uninstall()
    yield
    hook.uninstall()


def _read_trace_events(trace_dir: Path) -> list[dict]:
    events = []
    for f in trace_dir.glob("*.jsonl"):
        for line in f.read_text(encoding="utf-8").splitlines():
            line_str = line.strip()
            if line_str:
                events.append(json.loads(line_str))
    return events


def test_sync_handler_request_start_and_end(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC: Sync handler emits exactly one start and one end with same request ID."""
    trace_dir = tmp_path / "traces"
    monkeypatch.setenv("WRITESKEW_TRACE_DIR", str(trace_dir))

    hook.install()

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE items (id INT, name TEXT)"))
        conn.execute(text("INSERT INTO items VALUES (1, 'widget')"))

    app = FastAPI()

    @app.get("/sync-item")
    def sync_item():
        with engine.connect() as conn:
            row = conn.execute(text("SELECT id, name FROM items WHERE id = 1")).fetchone()
            return {"id": row[0], "name": row[1]}

    client = TestClient(app)
    req_id = "test-sync-req-1"
    resp = client.get("/sync-item", headers={"X-Writeskew-Request": req_id})
    assert resp.status_code == 200
    assert resp.json() == {"id": 1, "name": "widget"}

    events = _read_trace_events(trace_dir)
    req_events = [e for e in events if e.get("request_id") == req_id]

    assert len(req_events) >= 3, f"Expected start, SQL, and end lines, got {req_events}"
    start_ev = req_events[0]
    sql_ev = req_events[1]
    end_ev = req_events[-1]

    assert start_ev["kind"] == "other"
    assert start_ev["statement"] == "-- request start"
    assert start_ev["request_id"] == req_id
    assert start_ev["call_site"] is None

    assert sql_ev["kind"] == "select"
    assert "SELECT" in sql_ev["statement"]

    assert end_ev["kind"] == "other"
    assert end_ev["statement"] == "-- request end"
    assert end_ev["request_id"] == req_id
    assert end_ev["call_site"] is None

    assert start_ev["ts_ns"] <= sql_ev["ts_ns"] <= end_ev["ts_ns"]


def test_async_handler_request_start_and_end(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC: Async handler emits start before SQL and end after SQL."""
    trace_dir = tmp_path / "traces"
    monkeypatch.setenv("WRITESKEW_TRACE_DIR", str(trace_dir))

    hook.install()

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE counts (id INT, val INT)"))
        conn.execute(text("INSERT INTO counts VALUES (1, 42)"))

    app = FastAPI()

    @app.get("/async-count")
    async def async_count():
        with engine.connect() as conn:
            row = conn.execute(text("SELECT val FROM counts WHERE id = 1")).fetchone()
            return {"val": row[0]}

    client = TestClient(app)
    req_id = "test-async-req-1"
    resp = client.get("/async-count", headers={"X-Writeskew-Request": req_id})
    assert resp.status_code == 200
    assert resp.json() == {"val": 42}

    events = _read_trace_events(trace_dir)
    req_events = [e for e in events if e.get("request_id") == req_id]

    assert len(req_events) >= 3
    assert req_events[0]["statement"] == "-- request start"
    assert req_events[-1]["statement"] == "-- request end"
    assert req_events[0]["ts_ns"] <= req_events[-1]["ts_ns"]


def test_handler_that_raises_still_emits_end(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC: A handler that raises an exception still writes '-- request end' in finally."""
    trace_dir = tmp_path / "traces"
    monkeypatch.setenv("WRITESKEW_TRACE_DIR", str(trace_dir))

    hook.install()

    app = FastAPI()

    @app.get("/failing")
    async def failing_route():
        raise RuntimeError("simulated error inside handler")

    client = TestClient(app, raise_server_exceptions=False)
    req_id = "test-fail-req-1"
    resp = client.get("/failing", headers={"X-Writeskew-Request": req_id})
    assert resp.status_code == 500

    events = _read_trace_events(trace_dir)
    req_events = [e for e in events if e.get("request_id") == req_id]
    assert len(req_events) == 2
    assert req_events[0]["statement"] == "-- request start"
    assert req_events[1]["statement"] == "-- request end"
    assert req_events[0]["ts_ns"] <= req_events[1]["ts_ns"]


def test_no_sql_handler_emits_both_lines(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """AC: Handler without any SQL emits exactly both start and end lines."""
    trace_dir = tmp_path / "traces"
    monkeypatch.setenv("WRITESKEW_TRACE_DIR", str(trace_dir))

    hook.install()

    app = FastAPI()

    @app.get("/pure-cpu")
    def pure_cpu():
        return {"result": 123 * 456}

    client = TestClient(app)
    req_id = "test-no-sql-req-1"
    resp = client.get("/pure-cpu", headers={"X-Writeskew-Request": req_id})
    assert resp.status_code == 200

    events = _read_trace_events(trace_dir)
    req_events = [e for e in events if e.get("request_id") == req_id]
    assert len(req_events) == 2
    assert req_events[0]["statement"] == "-- request start"
    assert req_events[1]["statement"] == "-- request end"
    assert req_events[0]["ts_ns"] <= req_events[1]["ts_ns"]


def test_concurrent_requests_overlapping_intervals(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC: Two concurrent requests produce overlapping [start, end] intervals."""
    trace_dir = tmp_path / "traces"
    monkeypatch.setenv("WRITESKEW_TRACE_DIR", str(trace_dir))

    hook.install()

    app = FastAPI()

    @app.get("/sleep")
    async def sleep_route():
        await asyncio.sleep(0.05)
        return {"status": "slept"}

    async def run_concurrent():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver"
        ) as ac:
            req1 = ac.get("/sleep", headers={"X-Writeskew-Request": "req-concurrent-1"})
            req2 = ac.get("/sleep", headers={"X-Writeskew-Request": "req-concurrent-2"})
            return await asyncio.gather(req1, req2)

    res1, res2 = asyncio.run(run_concurrent())

    assert res1.status_code == 200
    assert res2.status_code == 200

    events = _read_trace_events(trace_dir)
    r1_events = {
        e["statement"]: e["ts_ns"] for e in events if e.get("request_id") == "req-concurrent-1"
    }
    r2_events = {
        e["statement"]: e["ts_ns"] for e in events if e.get("request_id") == "req-concurrent-2"
    }

    assert "-- request start" in r1_events and "-- request end" in r1_events
    assert "-- request start" in r2_events and "-- request end" in r2_events

    r1_start, r1_end = r1_events["-- request start"], r1_events["-- request end"]
    r2_start, r2_end = r2_events["-- request start"], r2_events["-- request end"]

    # Verify overlap: interval 1 and interval 2 overlap if max(start) < min(end)
    overlap_start = max(r1_start, r2_start)
    overlap_end = min(r1_end, r2_end)
    assert overlap_start <= overlap_end, (
        f"Intervals did not overlap: R1=[{r1_start}, {r1_end}], R2=[{r2_start}, {r2_end}]"
    )


def test_non_http_scope_emits_no_lines(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """AC: Non-HTTP scopes (lifespan, websocket) emit no request start/end lines."""
    trace_dir = tmp_path / "traces"
    monkeypatch.setenv("WRITESKEW_TRACE_DIR", str(trace_dir))

    hook.install()

    app = FastAPI()

    async def run_lifespan():
        scope = {"type": "lifespan", "state": {}}
        messages = [
            {"type": "lifespan.startup"},
            {"type": "lifespan.shutdown"},
        ]

        async def receive():
            if messages:
                return messages.pop(0)
            return {"type": "lifespan.shutdown"}

        async def send(message):
            pass

        await app(scope, receive, send)

    asyncio.run(run_lifespan())

    events = _read_trace_events(trace_dir)
    assert len(events) == 0, f"Expected no trace lines for lifespan scope, got {events}"


def test_missing_request_id_emits_no_lines(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """AC: HTTP requests without X-Writeskew-Request emit no start/end lines."""
    trace_dir = tmp_path / "traces"
    monkeypatch.setenv("WRITESKEW_TRACE_DIR", str(trace_dir))

    hook.install()

    app = FastAPI()

    @app.get("/no-header")
    def no_header():
        return {"status": "ok"}

    client = TestClient(app)
    resp = client.get("/no-header")
    assert resp.status_code == 200

    events = _read_trace_events(trace_dir)
    assert len(events) == 0, f"Expected no trace lines without header, got {events}"
