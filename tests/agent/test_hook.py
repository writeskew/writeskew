"""Tests for the in-app SQL hook (Lane A).

Verifies that the hook captures every SQL statement with its request ID,
connection ID, transaction sequence, and nearest application call site,
conforming to writeskew.core.models.SqlEvent.
"""

from __future__ import annotations

import importlib
import json
import os
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from writeskew.agent import hook
from writeskew.core.models import SqlEvent, SqlKind


@pytest.fixture(autouse=True)
def clean_hook_state():
    """Ensure hook is uninstalled and state is reset before and after each test."""
    hook.uninstall()
    yield
    hook.uninstall()


def test_sitecustomize_noop_when_trace_dir_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    """AC: With WRITESKEW_TRACE_DIR unset, importing sitecustomize does nothing."""
    monkeypatch.delenv("WRITESKEW_TRACE_DIR", raising=False)
    hook.uninstall()

    import writeskew.agent.sitecustomize as sitecustomize

    importlib.reload(sitecustomize)

    assert not hook._installed


def test_parse_sql() -> None:
    """Verify SQL kind classification, table extraction, and FOR UPDATE detection."""
    # SELECT query
    kind, tables, for_update = hook.parse_sql("SELECT id, name FROM users WHERE id = :pk")
    assert kind == "select"
    assert tables == ["users"]
    assert not for_update

    # SELECT with FOR UPDATE
    kind, tables, for_update = hook.parse_sql("SELECT * FROM books WHERE id = 1 FOR UPDATE")
    assert kind == "select"
    assert tables == ["books"]
    assert for_update

    # INSERT query
    kind, tables, for_update = hook.parse_sql("INSERT INTO orders (user_id, qty) VALUES (1, 2)")
    assert kind == "insert"
    assert tables == ["orders"]
    assert not for_update

    # UPDATE query
    kind, tables, for_update = hook.parse_sql("UPDATE books SET stock = 10 WHERE id = 1")
    assert kind == "update"
    assert tables == ["books"]
    assert not for_update

    # DELETE query
    kind, tables, for_update = hook.parse_sql("DELETE FROM cart WHERE id = 5")
    assert kind == "delete"
    assert tables == ["cart"]
    assert not for_update

    # Multi-table query with JOIN and comments
    sql = """
    -- find orders for user
    /* multi-line comment */
    SELECT o.id, u.name
    FROM orders AS o
    JOIN users AS u ON o.user_id = u.id
    WHERE o.status = 'pending'
    """
    kind, tables, for_update = hook.parse_sql(sql)
    assert kind == "select"
    assert "orders" in tables
    assert "users" in tables
    assert not for_update


def test_hook_fastapi_sqlite_sync_and_async(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC: Lines validate against SqlEvent; Request ID is set in sync and async handlers,

    None outside requests; Call site points at app file and line, never SQLAlchemy or hook.
    """
    trace_dir = tmp_path / "traces"
    app_root = tmp_path / "app"
    app_root.mkdir(parents=True)
    monkeypatch.setenv("WRITESKEW_TRACE_DIR", str(trace_dir))
    monkeypatch.setenv("WRITESKEW_APP_ROOT", str(app_root))

    # Install the hook
    hook.install()

    # Create SQLite database
    db_file = tmp_path / "test.db"
    engine = create_engine(f"sqlite:///{db_file}")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT, stock INTEGER)"))
        conn.execute(text("INSERT INTO items (name, stock) VALUES ('book', 10)"))

    # Create a small FastAPI app within the designated app root
    app_code = """
from fastapi import FastAPI
from sqlalchemy import text

def create_app(engine):
    app = FastAPI()

    @app.get("/sync-op")
    def sync_route():
        with engine.connect() as conn:
            conn.execute(text("SELECT id, name, stock FROM items WHERE id = 1"))
            conn.execute(text("UPDATE items SET stock = 11 WHERE id = 1"))
        return {"status": "sync_ok"}

    @app.get("/async-op")
    async def async_route():
        with engine.connect() as conn:
            conn.execute(text("SELECT id, name, stock FROM items WHERE id = 1"))
            conn.execute(text("UPDATE items SET stock = 12 WHERE id = 1"))
        return {"status": "async_ok"}

    return app
"""
    app_file = app_root / "service.py"
    app_file.write_text(app_code, encoding="utf-8")

    # Import and instantiate the app from the app_root
    import sys

    sys.path.insert(0, str(app_root))
    try:
        import service  # type: ignore

        importlib.reload(service)
        app = service.create_app(engine)
    finally:
        sys.path.pop(0)

    client = TestClient(app)

    # 1. Sync route with X-Writeskew-Request
    resp_sync = client.get("/sync-op", headers={"X-Writeskew-Request": "req-sync-100"})
    assert resp_sync.status_code == 200

    # 2. Async route with X-Writeskew-Request
    resp_async = client.get("/async-op", headers={"X-Writeskew-Request": "req-async-200"})
    assert resp_async.status_code == 200

    # 3. Route without X-Writeskew-Request header
    resp_no_hdr = client.get("/sync-op")
    assert resp_no_hdr.status_code == 200

    # 4. Outside request execution
    with engine.connect() as conn:
        conn.execute(text("SELECT count(*) FROM items"))

    # Read and validate the generated trace file
    pid = os.getpid()
    trace_file = trace_dir / f"{pid}.jsonl"
    assert trace_file.exists(), f"Trace file {trace_file} was not created"

    lines = [
        line.strip() for line in trace_file.read_text(encoding="utf-8").splitlines() if line.strip()
    ]
    # We expect:
    # 2 statements for CREATE TABLE & INSERT during setup
    # 2 statements for sync-op
    # 2 statements for async-op
    # 2 statements for no_hdr sync-op
    # 1 statement for outside query
    assert len(lines) >= 9

    events: list[SqlEvent] = []
    for line in lines:
        raw = json.loads(line)
        ev = SqlEvent.model_validate(raw)
        events.append(ev)

    # Find events by request_id (filter out non-SQL lifecycle markers like -- request start/end)
    sync_events = [e for e in events if e.request_id == "req-sync-100" and e.kind != SqlKind.OTHER]
    assert len(sync_events) == 2
    assert sync_events[0].kind == SqlKind.SELECT
    assert sync_events[1].kind == SqlKind.UPDATE
    for ev in sync_events:
        assert ev.call_site is not None
        assert ev.call_site.file == "service.py"
        assert ev.call_site.function == "sync_route"
        assert "sqlalchemy" not in ev.call_site.file
        assert "hook" not in ev.call_site.file

    async_events = [
        e for e in events if e.request_id == "req-async-200" and e.kind != SqlKind.OTHER
    ]
    assert len(async_events) == 2
    assert async_events[0].kind == SqlKind.SELECT
    assert async_events[1].kind == SqlKind.UPDATE
    for ev in async_events:
        assert ev.call_site is not None
        assert ev.call_site.file == "service.py"
        assert ev.call_site.function == "async_route"
        assert "sqlalchemy" not in ev.call_site.file
        assert "hook" not in ev.call_site.file

    # Outside request statement
    outside_events = [e for e in events if "count(*)" in e.statement]
    assert len(outside_events) == 1
    assert outside_events[0].request_id is None


def test_overhead_measurement(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """AC: Overhead note in the PR: time for 1,000 statements with and without the hook."""
    db_file = tmp_path / "bench.db"
    engine = create_engine(f"sqlite:///{db_file}")

    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE bench (id INTEGER PRIMARY KEY, v INTEGER)"))
        conn.execute(text("INSERT INTO bench (v) VALUES (1)"))

    # 1. Benchmark without hook
    hook.uninstall()
    monkeypatch.delenv("WRITESKEW_TRACE_DIR", raising=False)

    t0 = time.perf_counter()
    with engine.connect() as conn:
        for _ in range(1000):
            conn.execute(text("SELECT v FROM bench WHERE id = 1"))
    t_without = time.perf_counter() - t0

    # 2. Benchmark with hook
    trace_dir = tmp_path / "bench_traces"
    monkeypatch.setenv("WRITESKEW_TRACE_DIR", str(trace_dir))
    monkeypatch.setenv("WRITESKEW_APP_ROOT", str(Path(__file__).resolve().parent))
    hook.install()

    t0 = time.perf_counter()
    with engine.connect() as conn:
        for _ in range(1000):
            conn.execute(text("SELECT v FROM bench WHERE id = 1"))
    t_with = time.perf_counter() - t0

    trace_file = trace_dir / f"{os.getpid()}.jsonl"
    assert trace_file.exists()
    line_count = len(trace_file.read_text(encoding="utf-8").splitlines())
    assert line_count == 1000

    overhead_per_stmt_us = ((t_with - t_without) / 1000) * 1e6
    diff_ms = (t_with - t_without) * 1000
    print(
        f"\n[Overhead Benchmark] 1,000 statements:"
        f"\n  Without hook: {t_without * 1000:.2f} ms ({t_without / 1000 * 1e6:.2f} µs/stmt)"
        f"\n  With hook:    {t_with * 1000:.2f} ms ({t_with / 1000 * 1e6:.2f} µs/stmt)"
        f"\n  Overhead:     {diff_ms:.2f} ms ({overhead_per_stmt_us:.2f} µs/stmt)"
    )


def test_txn_seq_increments_per_transaction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify that txn_seq increments for each begin event on the DBAPI connection."""
    trace_dir = tmp_path / "traces"
    monkeypatch.setenv("WRITESKEW_TRACE_DIR", str(trace_dir))
    monkeypatch.setenv("WRITESKEW_APP_ROOT", str(tmp_path))
    hook.install()

    db_file = tmp_path / "txn.db"
    engine = create_engine(f"sqlite:///{db_file}")

    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE t (id INT)"))

    # Transaction 1
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO t VALUES (1)"))

    # Transaction 2 on same connection pool
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO t VALUES (2)"))

    trace_file = trace_dir / f"{os.getpid()}.jsonl"
    lines = [json.loads(line) for line in trace_file.read_text(encoding="utf-8").splitlines()]
    events = [SqlEvent.model_validate(line) for line in lines]

    insert_events = [e for e in events if e.kind == SqlKind.INSERT]
    assert len(insert_events) >= 2
    # First insert is in transaction 1, second in transaction 2 (or higher)
    assert insert_events[0].txn_seq < insert_events[1].txn_seq


def test_sitecustomize_error_never_raises(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    """Verify sitecustomize catches install() exceptions, writes to stderr, and never raises."""
    monkeypatch.setenv("WRITESKEW_TRACE_DIR", "/some/trace/dir")

    import writeskew.agent.sitecustomize as sitecustomize

    def _failing_install():
        raise RuntimeError("simulated engine failure")

    monkeypatch.setattr(hook, "install", _failing_install)
    # Reloading sitecustomize should catch and write to stderr
    importlib.reload(sitecustomize)

    captured = capsys.readouterr()
    assert "writeskew agent: failed to install hook: simulated engine failure" in captured.err


def test_clean_parameters() -> None:
    """Verify parameters normalization for diverse Python types."""
    import datetime
    from decimal import Decimal

    assert hook._clean_parameters(None) is None
    assert hook._clean_parameters((1, 2, "a")) == [1, 2, "a"]
    assert hook._clean_parameters({"k": (1, 2)}) == {"k": [1, 2]}

    now = datetime.datetime(2026, 11, 3, 12, 0, 0)
    cleaned = hook._clean_parameters({"ts": now, "amount": Decimal("19.99")})
    assert cleaned == {"ts": "2026-11-03 12:00:00", "amount": "19.99"}


def test_subprocess_sitecustomize_auto_import(tmp_path: Path) -> None:
    """Verify Python automatically imports sitecustomize via PYTHONPATH in a separate process."""
    import subprocess
    import sys

    trace_dir = tmp_path / "traces"
    app_root = tmp_path / "app"
    app_root.mkdir()
    script = app_root / "runner.py"
    script.write_text(
        """
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

engine = create_engine("sqlite:///:memory:")
with engine.connect() as conn:
    conn.execute(text("SELECT 42"))
""",
        encoding="utf-8",
    )

    repo_root = Path(__file__).resolve().parents[2]
    agent_dir = repo_root / "src" / "writeskew" / "agent"

    env = os.environ.copy()
    existing_pythonpath = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = (
        f"{agent_dir}{os.pathsep}{existing_pythonpath}" if existing_pythonpath else str(agent_dir)
    )
    env["WRITESKEW_TRACE_DIR"] = str(trace_dir)
    env["WRITESKEW_APP_ROOT"] = str(app_root)

    proc = subprocess.run(
        [sys.executable, str(script)],
        env=env,
        capture_output=True,
        text=True,
        cwd=str(app_root),
        check=False,
    )
    assert proc.returncode == 0, f"Process failed: {proc.stderr}"

    trace_files = list(trace_dir.glob("*.jsonl"))
    assert len(trace_files) == 1
    lines = trace_files[0].read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    ev = SqlEvent.model_validate(json.loads(lines[0]))
    assert ev.kind == SqlKind.SELECT
    assert ev.call_site is not None
    assert ev.call_site.file == "runner.py"


def test_find_call_site_default_cwd(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify _find_call_site defaults to Path.cwd() when WRITESKEW_APP_ROOT is unset."""
    monkeypatch.delenv("WRITESKEW_APP_ROOT", raising=False)
    trace_dir = tmp_path / "traces"
    monkeypatch.setenv("WRITESKEW_TRACE_DIR", str(trace_dir))
    hook.install()

    engine = create_engine("sqlite:///:memory:")
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))

    trace_file = trace_dir / f"{os.getpid()}.jsonl"
    lines = trace_file.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    ev = SqlEvent.model_validate(json.loads(lines[0]))
    assert ev.call_site is not None
    assert "test_hook.py" in ev.call_site.file
    assert ev.call_site.function == "test_find_call_site_default_cwd"


def test_on_begin_handles_exception(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    """Verify _on_begin writes error to stderr and never raises if connection lookup fails."""

    def _failing_get_id(_conn):
        raise ValueError("simulated id failure")

    monkeypatch.setattr(hook, "_get_connection_id", _failing_get_id)
    hook._on_begin(None)

    captured = capsys.readouterr()
    assert "writeskew hook error on begin: simulated id failure" in captured.err


def test_bookshop_checkout_write_site_line_29(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC (S3-A-03): Bookshop write site app/checkout.py:29; signup insert points at add()."""
    import sys

    trace_dir = tmp_path / "traces"
    app_root = Path("racebench/apps/bookshop/planted").resolve()
    monkeypatch.setenv("WRITESKEW_TRACE_DIR", str(trace_dir))
    monkeypatch.setenv("WRITESKEW_APP_ROOT", str(app_root))
    monkeypatch.setenv("WRITESKEW_REQUEST_ID", "req-checkout-1")
    hook.install()

    # Import bookshop app modules
    sys_path_orig = list(sys.path)
    try:
        sys.path.insert(0, str(app_root))
        for mod in list(sys.modules.keys()):
            if mod == "app" or mod.startswith("app."):
                del sys.modules[mod]

        from app.checkout import CheckoutIn, checkout
        from app.db import Base
        from app.models import Book, User

        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine)
        SessionLocal = sessionmaker(bind=engine)
        db = SessionLocal()

        book = Book(id=1, title="Concurrency in Python", price_paise=1000, stock=10)
        db.add(book)
        user = User(id=1, name="Alice", email="alice@example.com")
        db.add(user)
        db.commit()

        # Run checkout
        checkout(body=CheckoutIn(book_id=1, qty=1), user_id=1, db=db)

        pid = os.getpid()
        trace_file = trace_dir / f"{pid}.jsonl"
        assert trace_file.exists()

        lines = [
            json.loads(line)
            for line in trace_file.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        events = [SqlEvent.model_validate(line) for line in lines]

        # Find the UPDATE on books
        update_events = [e for e in events if e.kind == SqlKind.UPDATE and "books" in e.tables]
        assert len(update_events) == 1
        upd = update_events[0]
        assert upd.call_site is not None
        assert upd.call_site.file == "app/checkout.py"
        assert upd.call_site.line == 29
        assert upd.call_site.function == "checkout"

        # Find the INSERT on orders (flushed at commit, points to add() at line 36)
        insert_orders = [e for e in events if e.kind == SqlKind.INSERT and "orders" in e.tables]
        assert len(insert_orders) == 1
        ins = insert_orders[0]
        assert ins.call_site is not None
        assert ins.call_site.file == "app/checkout.py"
        assert ins.call_site.line == 36
        assert ins.call_site.function == "checkout"
    finally:
        sys.path = sys_path_orig
        for mod in list(sys.modules.keys()):
            if mod == "app" or mod.startswith("app."):
                del sys.modules[mod]


def test_core_statements_keep_execute_line(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """AC (S3-A-03): Core (non-ORM) statements keep their execute line."""
    trace_dir = tmp_path / "traces"
    app_root = tmp_path / "app"
    app_root.mkdir(parents=True)
    monkeypatch.setenv("WRITESKEW_TRACE_DIR", str(trace_dir))
    monkeypatch.setenv("WRITESKEW_APP_ROOT", str(app_root))
    hook.install()

    code = """
from sqlalchemy import text

def run_core_query(engine):
    with engine.connect() as conn:
        conn.execute(text("SELECT 100"))  # line 7
        conn.execute(text("UPDATE items SET stock = 5 WHERE id = 1"))  # line 8
        conn.commit()  # line 9
"""
    svc_file = app_root / "svc.py"
    svc_file.write_text(code.strip() + "\n", encoding="utf-8")

    import sys

    sys.path.insert(0, str(app_root))
    try:
        import svc  # type: ignore

        engine = create_engine("sqlite:///:memory:")
        with engine.begin() as conn:
            conn.execute(text("CREATE TABLE items (id INT, stock INT)"))
            conn.execute(text("INSERT INTO items VALUES (1, 10)"))

        svc.run_core_query(engine)

        pid = os.getpid()
        trace_file = trace_dir / f"{pid}.jsonl"
        lines = [
            json.loads(line)
            for line in trace_file.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        events = [SqlEvent.model_validate(line) for line in lines]
        updates = [e for e in events if e.kind == SqlKind.UPDATE and "items" in e.tables]
        assert len(updates) == 1
        assert updates[0].call_site is not None
        assert updates[0].call_site.file == "svc.py"
        assert updates[0].call_site.line == 6  # execute line, not commit line 7
    finally:
        sys.path.pop(0)
        if "svc" in sys.modules:
            del sys.modules["svc"]


def test_orm_signup_add_points_at_add_line(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """AC (S3-A-03): Signup insert via session.add() points at its add() line."""
    trace_dir = tmp_path / "traces"
    app_root = tmp_path / "app"
    app_root.mkdir(parents=True)
    monkeypatch.setenv("WRITESKEW_TRACE_DIR", str(trace_dir))
    monkeypatch.setenv("WRITESKEW_APP_ROOT", str(app_root))
    hook.install()

    code = """
from sqlalchemy import Column, Integer, String
from sqlalchemy.orm import declarative_base, sessionmaker

Base = declarative_base()

class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    email = Column(String)

def register_user(db, email):
    user = User(email=email)
    db.add(user)  # line 15
    db.commit()   # line 16
    return user
"""
    svc_file = app_root / "auth.py"
    svc_file.write_text(code.strip() + "\n", encoding="utf-8")

    import sys

    sys.path.insert(0, str(app_root))
    try:
        import auth  # type: ignore

        engine = create_engine("sqlite:///:memory:")
        auth.Base.metadata.create_all(engine)
        SessionLocal = sessionmaker(bind=engine)
        db = SessionLocal()

        auth.register_user(db, "bob@example.com")

        pid = os.getpid()
        trace_file = trace_dir / f"{pid}.jsonl"
        lines = [
            json.loads(line)
            for line in trace_file.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        events = [SqlEvent.model_validate(line) for line in lines]
        inserts = [e for e in events if e.kind == SqlKind.INSERT and "users" in e.tables]
        assert len(inserts) == 1
        assert inserts[0].call_site is not None
        assert inserts[0].call_site.file == "auth.py"
        assert inserts[0].call_site.line == 13  # line of db.add(user)
    finally:
        sys.path.pop(0)
        if "auth" in sys.modules:
            del sys.modules["auth"]
