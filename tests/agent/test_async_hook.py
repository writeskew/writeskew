"""Tests for async engines and async handlers in the SQL hook (Lane A, S3-A-01).

Verifies that the hook gives correct SQL, request IDs, and call sites for
AsyncEngine + asyncpg / aiosqlite applications.
"""

from __future__ import annotations

import importlib
import json
import os
import sys
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, text
from sqlalchemy.engine import Engine
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.orm import Session

from writeskew.agent import hook
from writeskew.core.models import SqlEvent, SqlKind


@pytest.fixture(autouse=True)
def clean_hook_state():
    """Ensure hook is uninstalled and state is reset before and after each test."""
    hook.uninstall()
    yield
    hook.uninstall()


def test_clean_parameters_positional_and_types() -> None:
    """Verify parameters normalization for positional asyncpg params ($1) and custom types."""
    # Positional tuple parameters (asyncpg / DBAPI positional)
    assert hook._clean_parameters((1, 2, "hello")) == [1, 2, "hello"]

    # Positional list parameters
    assert hook._clean_parameters([42, "world"]) == [42, "world"]

    # Mapping / dict parameters
    assert hook._clean_parameters({"id": 10, "name": "alice"}) == {"id": 10, "name": "alice"}

    # Complex types: Decimal, UUID
    uid = uuid4()
    cleaned = hook._clean_parameters((Decimal("19.99"), uid))
    assert cleaned == ["19.99", str(uid)]

    # Non-sequence or invalid primitives
    assert hook._clean_parameters(None) is None
    assert hook._clean_parameters("SELECT * FROM t") is None
    assert hook._clean_parameters(b"raw-bytes") is None


def test_async_engine_listeners_fire_for_async_connection() -> None:
    """AC 1: Confirm class-level Engine listener fires for sync_engine inside AsyncEngine."""
    captured: list[str] = []

    def on_exec(conn, cursor, statement, parameters, context, executemany):
        captured.append(statement.strip())

    event.listen(Engine, "before_cursor_execute", on_exec)
    try:
        import asyncio

        async def run_queries():
            engine = create_async_engine("sqlite+aiosqlite:///:memory:")
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 101"))
                await conn.execute(text("SELECT 202"))

        asyncio.run(run_queries())
        assert any("SELECT 101" in s for s in captured)
        assert any("SELECT 202" in s for s in captured)
    finally:
        event.remove(Engine, "before_cursor_execute", on_exec)


def test_do_orm_execute_listener_registration() -> None:
    """Verify do_orm_execute listener is registered on install and removed on uninstall."""
    hook.install()
    assert event.contains(Session, "do_orm_execute", hook._on_do_orm_execute)

    hook.uninstall()
    assert not event.contains(Session, "do_orm_execute", hook._on_do_orm_execute)
    assert hook._current_orm_call_site.get() is None


def test_async_fastapi_app_aiosqlite(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """AC: Async handler statements carry the right request ID and app line."""
    trace_dir = tmp_path / "traces"
    app_root = tmp_path / "app"
    app_root.mkdir(parents=True)
    monkeypatch.setenv("WRITESKEW_TRACE_DIR", str(trace_dir))
    monkeypatch.setenv("WRITESKEW_APP_ROOT", str(app_root))

    # Install the hook
    hook.install()

    # Create an async FastAPI application inside app_root
    app_code = """
from contextlib import asynccontextmanager
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

class Base(DeclarativeBase):
    pass

class Product(Base):
    __tablename__ = "products"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column()
    stock: Mapped[int] = mapped_column()

engine = create_async_engine("sqlite+aiosqlite:///:memory:")
SessionLocal = async_sessionmaker(engine)

@asynccontextmanager
async def lifespan(app: FastAPI):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        stmt = text("INSERT INTO products (id, title, stock) VALUES (1, 'keyboard', 5)")
        await conn.execute(stmt)
    yield
    await engine.dispose()

app = FastAPI(lifespan=lifespan)

@app.get("/raw-async")
async def raw_async_route():
    async with engine.connect() as conn:
        await conn.execute(text("SELECT id, title, stock FROM products WHERE id = 1"))
        await conn.execute(text("UPDATE products SET stock = 4 WHERE id = 1"))
    return {"status": "raw_ok"}

@app.get("/orm-async")
async def orm_async_route():
    async with SessionLocal() as session:
        await session.execute(text("SELECT id, title, stock FROM products WHERE id = 1"))
        await session.execute(text("UPDATE products SET stock = 3 WHERE id = 1"))
        await session.commit()
    return {"status": "orm_ok"}
"""
    app_file = app_root / "service.py"
    app_file.write_text(app_code, encoding="utf-8")

    sys.path.insert(0, str(app_root))
    try:
        import service  # type: ignore

        importlib.reload(service)
        app = service.app
    finally:
        sys.path.pop(0)

    with TestClient(app) as client:
        # 1. Async direct connection endpoint
        resp_raw = client.get("/raw-async", headers={"X-Writeskew-Request": "req-async-raw-1"})
        assert resp_raw.status_code == 200

        # 2. Async ORM session endpoint
        resp_orm = client.get("/orm-async", headers={"X-Writeskew-Request": "req-async-orm-2"})
        assert resp_orm.status_code == 200

        # 3. Route without X-Writeskew-Request header
        resp_no_hdr = client.get("/raw-async")
        assert resp_no_hdr.status_code == 200

    # Read and parse generated trace file
    pid = os.getpid()
    trace_file = trace_dir / f"{pid}.jsonl"
    assert trace_file.exists(), f"Trace file {trace_file} was not created"

    lines = [
        line.strip() for line in trace_file.read_text(encoding="utf-8").splitlines() if line.strip()
    ]
    events = [SqlEvent.model_validate(json.loads(line)) for line in lines]

    # Verify req-async-raw-1 events (filter out non-SQL lifecycle markers like -- request start/end)
    raw_events = [
        e for e in events if e.request_id == "req-async-raw-1" and e.kind != SqlKind.OTHER
    ]
    assert len(raw_events) == 2
    assert raw_events[0].kind == SqlKind.SELECT
    assert raw_events[1].kind == SqlKind.UPDATE
    for ev in raw_events:
        assert ev.call_site is not None
        assert ev.call_site.file == "service.py"
        assert ev.call_site.function == "raw_async_route"
        assert "sqlalchemy" not in ev.call_site.file
        assert "hook" not in ev.call_site.file

    # Verify req-async-orm-2 events
    orm_events = [e for e in events if e.request_id == "req-async-orm-2"]
    # Expect SELECT, UPDATE, and COMMIT
    assert len(orm_events) >= 2
    select_ev = next(e for e in orm_events if e.kind == SqlKind.SELECT)
    update_ev = next(e for e in orm_events if e.kind == SqlKind.UPDATE)

    assert select_ev.call_site is not None
    assert select_ev.call_site.file == "service.py"
    assert select_ev.call_site.function == "orm_async_route"

    assert update_ev.call_site is not None
    assert update_ev.call_site.file == "service.py"
    assert update_ev.call_site.function == "orm_async_route"

    # Verify without header
    no_hdr_events = [
        e
        for e in events
        if e.request_id is None
        and e.call_site is not None
        and e.call_site.function == "raw_async_route"
    ]
    assert len(no_hdr_events) == 2


@pytest.mark.skipif(
    not os.environ.get("WRITESKEW_TEST_PG"),
    reason="PostgreSQL not available (WRITESKEW_TEST_PG not set)",
)
def test_asyncpg_when_writeskew_test_pg_set(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Optional integration test with real asyncpg + PostgreSQL when WRITESKEW_TEST_PG is set."""
    pytest.importorskip("asyncpg")
    dsn = os.environ["WRITESKEW_TEST_PG"]
    if dsn.startswith("postgresql://"):
        async_dsn = dsn.replace("postgresql://", "postgresql+asyncpg://", 1)
    else:
        async_dsn = dsn

    trace_dir = tmp_path / "traces"
    monkeypatch.setenv("WRITESKEW_TRACE_DIR", str(trace_dir))
    monkeypatch.setenv("WRITESKEW_APP_ROOT", str(tmp_path))
    hook.install()

    import asyncio

    async def run_pg():
        engine = create_async_engine(async_dsn)
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1 AS val"))
        await engine.dispose()

    asyncio.run(run_pg())

    pid = os.getpid()
    trace_file = trace_dir / f"{pid}.jsonl"
    assert trace_file.exists()
