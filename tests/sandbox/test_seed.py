"""Unit tests for all three bug-class boundary planners (FR-10, S2-B-03).

Runs without Docker daemon (-m "not docker").
"""

from __future__ import annotations

import builtins
import json
import socket
import subprocess
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest

from writeskew.core.models import (
    Boundary,
    BugClass,
    IdentityMode,
    RequestTrace,
    Route,
    SeedPlan,
    SqlEvent,
    SqlKind,
    Target,
)
from writeskew.sandbox.seed import (
    ClassSeedPlan,
    apply,
    build_seed_sql,
    plan_duplicate_creation,
    plan_limit_boundary,
    plan_lost_update,
    planner_for,
)

FIXTURES_DIR = Path(__file__).resolve().parents[2] / "tests" / "fixtures"


def _load_trace(filename: str, route: str, status_code: int = 200) -> RequestTrace:
    events: list[SqlEvent] = []
    for line in (FIXTURES_DIR / filename).read_text(encoding="utf-8").splitlines():
        if line.strip():
            events.append(SqlEvent.model_validate(json.loads(line)))
    return RequestTrace(request_id="dry-0001", route=route, status_code=status_code, events=events)


def _signup_target(cols: list[str] | None = None) -> Target:
    return Target(
        route=Route(method="POST", path="/signup", changes_data=True),
        table="users",
        likely_class=BugClass.DUPLICATE_CREATION,
        read_sql="SELECT id FROM users WHERE email = %(email)s",
        write_sql="INSERT INTO users (name, email) VALUES (%(name)s, %(email)s)",
        read_site=None,
        write_site=None,
        checked_columns=["users.email"] if cols is None else cols,
    )


def _wallet_target(cols: list[str] | None = None) -> Target:
    return Target(
        route=Route(method="POST", path="/wallet/deposit", changes_data=True),
        table="wallets",
        likely_class=BugClass.LOST_UPDATE,
        read_sql="SELECT balance FROM wallets WHERE user_id = %(uid)s",
        write_sql="UPDATE wallets SET balance = %(bal)s WHERE user_id = %(uid)s",
        read_site=None,
        write_site=None,
        checked_columns=["wallets.balance"] if cols is None else cols,
    )


def _checkout_target() -> Target:
    return Target(
        route=Route(method="POST", path="/checkout", changes_data=True),
        table="books",
        likely_class=BugClass.LIMIT_OVERRUN,
        read_sql="SELECT books.stock FROM books WHERE books.id = %(pk_1)s",
        write_sql="UPDATE books SET stock=%(stock)s WHERE books.id = %(books_id)s",
        read_site=None,
        write_site=None,
        checked_columns=["books.stock"],
    )


class _FakeCursor:
    def __init__(self, row: tuple[Any, ...] | None, columns: list[str] | None = None) -> None:
        self._row = row
        self.description = [(c,) for c in columns] if columns else None

    def fetchone(self) -> tuple[Any, ...] | None:
        return self._row


class _FakeConn:
    def __init__(
        self,
        *,
        select_row: tuple[Any, ...] | None = (100,),
        select_cols: list[str] | None = None,
        execute_error: Exception | None = None,
    ) -> None:
        self.executed: list[str] = []
        self.committed = False
        self.rolled_back = False
        self._select_row = select_row
        self._select_cols = select_cols or ["balance"]
        self._execute_error = execute_error

    def execute(self, statement: str | bytes) -> _FakeCursor:
        stmt = statement.decode("utf-8") if isinstance(statement, bytes) else statement
        self.executed.append(stmt)
        if self._execute_error is not None and not stmt.lstrip().upper().startswith("SELECT"):
            raise self._execute_error
        if stmt.lstrip().upper().startswith("SELECT"):
            return _FakeCursor(self._select_row, self._select_cols)
        return _FakeCursor(None)

    @contextmanager
    def transaction(self) -> Any:
        try:
            yield self
            self.committed = True
        except Exception:
            self.rolled_back = True
            raise


class _FakeConnectSandbox:
    def __init__(self, conn: _FakeConn) -> None:
        self.conn = conn

    @contextmanager
    def connect(self) -> Any:
        yield self.conn


# ---------------------------------------------------------------------------
# Duplicate creation tests
# ---------------------------------------------------------------------------


def test_duplicate_creation_from_bookshop_signup_fixture() -> None:
    """Bookshop signup trace deletes the dry-run email from snapshot before burst."""
    trace = _load_trace("trace_bookshop_signup.jsonl", "POST /signup", status_code=201)
    plan = plan_duplicate_creation(_signup_target(), trace)

    assert isinstance(plan, ClassSeedPlan)
    assert isinstance(plan, SeedPlan)
    assert plan.boundaries == []
    assert len(plan.deletes) == 1
    d = plan.deletes[0]
    assert d.table == "users"
    assert d.where == {"email": "newuser@example.com"}
    assert d.set == {}
    assert "email='newuser@example.com'" in d.reason

    sql_text = build_seed_sql(plan)
    assert sql_text == (
        'BEGIN;\nDELETE FROM "public"."users" WHERE "email" = \'newuser@example.com\';\nCOMMIT;'
    )

    copied = plan.model_copy(update={"identity": IdentityMode.SAME_USER, "users": 25})
    assert isinstance(copied, ClassSeedPlan)
    assert copied.deletes == plan.deletes
    assert copied.users == 25
    assert copied.identity is IdentityMode.SAME_USER


def test_duplicate_creation_skips_preliminary_auth_select() -> None:
    """Only the SELECT binding all checked_columns triggers the delete target."""
    events = [
        SqlEvent(
            ts_ns=1,
            pid=1,
            request_id="r1",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.SELECT,
            statement="SELECT id, name FROM users WHERE id = %(pk_1)s",
            parameters={"pk_1": 1},
            tables=["users"],
        ),
        *_load_trace("trace_bookshop_signup.jsonl", "POST /signup").events,
    ]
    plan = plan_duplicate_creation(_signup_target(), events)
    assert len(plan.deletes) == 1
    assert plan.deletes[0].where == {"email": "newuser@example.com"}


def test_duplicate_creation_composite_checked_columns() -> None:
    """Composite checked_columns must all be bound in SELECT WHERE."""
    events = [
        SqlEvent(
            ts_ns=1,
            pid=1,
            request_id="r1",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.SELECT,
            statement=(
                "SELECT id FROM memberships WHERE org_id = %(org_id)s AND user_id = %(user_id)s"
            ),
            parameters={"org_id": 7, "user_id": 42},
            tables=["memberships"],
        ),
        SqlEvent(
            ts_ns=2,
            pid=1,
            request_id="r1",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.INSERT,
            statement=(
                "INSERT INTO memberships (org_id, user_id, role) "
                "VALUES (%(org_id)s, %(user_id)s, %(role)s)"
            ),
            parameters={"org_id": 7, "user_id": 42, "role": "member"},
            tables=["memberships"],
        ),
    ]
    target = Target(
        route=Route(method="POST", path="/members", changes_data=True),
        table="memberships",
        likely_class=BugClass.DUPLICATE_CREATION,
        read_sql="",
        write_sql="",
        read_site=None,
        write_site=None,
        checked_columns=["memberships.org_id", "memberships.user_id"],
    )
    plan = plan_duplicate_creation(target, events)
    assert len(plan.deletes) == 1
    assert plan.deletes[0].where == {"org_id": 7, "user_id": 42}
    sql_text = build_seed_sql(plan)
    assert 'DELETE FROM "public"."memberships" WHERE "org_id" = 7 AND "user_id" = 42;' in sql_text


def test_duplicate_creation_safety_guards_never_emit_partial_or_bare_delete() -> None:
    """Empty K, partial K, NULL K, OR-clause, or SELECT/INSERT mismatch yield empty plan."""
    base_trace = _load_trace("trace_bookshop_signup.jsonl", "POST /signup")

    # 1. Empty checked_columns
    p_empty = plan_duplicate_creation(_signup_target([]), base_trace)
    assert p_empty.deletes == []
    assert "checked_columns is empty" in getattr(p_empty, "_reasons", [""])[0]

    # 2. Partial K (missing second composite column)
    p_partial = plan_duplicate_creation(_signup_target(["users.email", "users.org_id"]), base_trace)
    assert p_partial.deletes == []
    assert "missing checked column" in getattr(p_partial, "_reasons", [""])[0]

    # 3. NULL value bound for checked column
    null_events = [
        SqlEvent(
            ts_ns=1,
            pid=1,
            request_id="r1",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.SELECT,
            statement="SELECT id FROM users WHERE email = %(email)s",
            parameters={"email": None},
            tables=["users"],
        )
    ]
    p_null = plan_duplicate_creation(_signup_target(), null_events)
    assert p_null.deletes == []
    assert "NULL" in getattr(p_null, "_reasons", [""])[0]

    # 4. Top-level OR in WHERE refused
    or_events = [
        SqlEvent(
            ts_ns=1,
            pid=1,
            request_id="r1",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.SELECT,
            statement="SELECT id FROM users WHERE email = %(email)s OR name = %(name)s",
            parameters={"email": "new@example.com", "name": "New"},
            tables=["users"],
        )
    ]
    p_or = plan_duplicate_creation(_signup_target(), or_events)
    assert p_or.deletes == []

    # 5. SELECT and INSERT disagree on email value
    mismatch_events = [
        base_trace.events[0],
        SqlEvent(
            ts_ns=2,
            pid=1,
            request_id="r1",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.INSERT,
            statement="INSERT INTO users (name, email) VALUES (%(name)s, %(email)s)",
            parameters={"name": "New", "email": "different@example.com"},
            tables=["users"],
        ),
    ]
    p_mismatch = plan_duplicate_creation(_signup_target(), mismatch_events)
    assert p_mismatch.deletes == []
    assert "disagrees" in getattr(p_mismatch, "_reasons", [""])[0]


def test_duplicate_creation_hostile_value_and_hostile_identifiers() -> None:
    """Hostile email strings are SQL-escaped; hostile table/column identifiers are rejected."""
    hostile_email = "x'; DROP TABLE users; --"
    events = [
        SqlEvent(
            ts_ns=1,
            pid=1,
            request_id="r1",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.SELECT,
            statement="SELECT id FROM users WHERE email = %(email)s",
            parameters={"email": hostile_email},
            tables=["users"],
        )
    ]
    plan = plan_duplicate_creation(_signup_target(), events)
    assert len(plan.deletes) == 1
    sql_text = build_seed_sql(plan)
    assert "WHERE \"email\" = 'x''; DROP TABLE users; --';" in sql_text

    # Hostile bare DELETE via manual ClassSeedPlan
    with pytest.raises(ValueError, match="bare DELETE"):
        build_seed_sql(ClassSeedPlan(deletes=[Boundary(table="users", where={}, set={})]))

    # Hostile ws_snap_* table refused
    with pytest.raises(ValueError, match="snapshot table"):
        build_seed_sql(
            ClassSeedPlan(deletes=[Boundary(table="ws_snap_users", where={"id": 1}, set={})])
        )


# ---------------------------------------------------------------------------
# Lost update tests
# ---------------------------------------------------------------------------


def test_lost_update_from_bookshop_wallet_fixture_with_before_values() -> None:
    """Planted wallet trace keeps no-limit boundary and records 'started at 100'."""
    trace = _load_trace("trace_bookshop_wallet_deposit.jsonl", "POST /wallet/deposit")
    plan = plan_lost_update(_wallet_target(), trace, before_values={"wallets.balance@1": 100})

    assert len(plan.boundaries) == 1
    b = plan.boundaries[0]
    assert b.table == "wallets"
    assert b.where == {"user_id": 1}
    assert b.set == {}
    assert b.reason == "lost update: wallets.balance for user_id=1 started at 100; no limit"
    assert build_seed_sql(plan) == ""


def test_lost_update_supports_zero_and_missing_before_values() -> None:
    """Zero starting balance is kept; None defers to apply() via <unknown>."""
    trace = _load_trace("trace_bookshop_wallet_deposit.jsonl", "POST /wallet/deposit")

    plan_zero = plan_lost_update(_wallet_target(), trace, before_values={"balance": 0})
    assert "started at 0" in plan_zero.boundaries[0].reason

    plan_unknown = plan_lost_update(_wallet_target(), trace, before_values=None)
    assert "started at <unknown>" in plan_unknown.boundaries[0].reason
    assert plan_unknown.boundaries[0].set == {}


def test_lost_update_ignores_clean_atomic_update() -> None:
    """Atomic SET balance = balance + :amount does NOT produce a lost-update boundary."""
    trace = _load_trace("trace_bookshop_wallet_deposit_clean.jsonl", "POST /wallet/deposit")
    plan = plan_lost_update(_wallet_target(), trace, before_values=100)

    assert plan.boundaries == []
    assert "atomic update" in getattr(plan, "_reasons", [""])[0]


# ---------------------------------------------------------------------------
# Limit overrun + planner_for + purity tests
# ---------------------------------------------------------------------------


def test_limit_overrun_regression_with_s2_a_03_before_values() -> None:
    """S1-B-04 limit planner supports S2-A-03 'table.col@pk' before_values shape."""
    trace = _load_trace("trace_bookshop_checkout.jsonl", "POST /checkout", status_code=201)
    plan = plan_limit_boundary(_checkout_target(), trace, before_values={"books.stock@3": 12})
    assert len(plan.boundaries) == 1
    assert plan.boundaries[0].set == {"stock": 1}
    assert plan.boundaries[0].where == {"id": 3}


def test_planner_for_dispatches_and_rejects_unsupported() -> None:
    """planner_for returns pure planner for each supported class and raises on others."""
    assert planner_for(BugClass.LIMIT_OVERRUN) is plan_limit_boundary
    assert planner_for(BugClass.DUPLICATE_CREATION) is plan_duplicate_creation
    assert planner_for(BugClass.LOST_UPDATE) is plan_lost_update
    assert planner_for("lost_update") is plan_lost_update

    with pytest.raises(ValueError, match="retry_duplication"):
        planner_for(BugClass.RETRY_DUPLICATION)
    with pytest.raises(ValueError, match="Unsupported bug class"):
        planner_for("not_a_bug_class")


def test_planners_and_sql_builder_are_pure(monkeypatch: pytest.MonkeyPatch) -> None:
    """Planners and build_seed_sql perform zero subprocess, network, or file I/O."""
    checkout_trace = _load_trace("trace_bookshop_checkout.jsonl", "POST /checkout")
    signup_trace = _load_trace("trace_bookshop_signup.jsonl", "POST /signup")
    wallet_trace = _load_trace("trace_bookshop_wallet_deposit.jsonl", "POST /wallet/deposit")

    def _boom(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("Pure planner must not perform I/O")

    monkeypatch.setattr(subprocess, "run", _boom)
    monkeypatch.setattr(socket, "socket", _boom)
    monkeypatch.setattr(builtins, "open", _boom)

    p1 = planner_for(BugClass.LIMIT_OVERRUN)(_checkout_target(), checkout_trace, 12)
    p2 = planner_for(BugClass.DUPLICATE_CREATION)(_signup_target(), signup_trace, None)
    p3 = planner_for(BugClass.LOST_UPDATE)(_wallet_target(), wallet_trace, 100)

    assert len(p1.boundaries) == 1
    assert len(p2.deletes) == 1
    assert len(p3.boundaries) == 1
    assert "UPDATE" in build_seed_sql(p1)
    assert "DELETE" in build_seed_sql(p2)
    assert build_seed_sql(p3) == ""


# ---------------------------------------------------------------------------
# apply() tests with fake sandbox (no Docker)
# ---------------------------------------------------------------------------


def test_apply_duplicate_creation_atomic_and_idempotent() -> None:
    """apply() deletes target rows in one transaction and stays idempotent on retry."""
    trace = _load_trace("trace_bookshop_signup.jsonl", "POST /signup")
    plan = plan_duplicate_creation(_signup_target(), trace)
    conn = _FakeConn()
    sb = _FakeConnectSandbox(conn)

    applied1 = apply(sb, plan)
    applied2 = apply(sb, plan)

    assert len(applied1) == 1
    assert applied1 == applied2
    assert conn.committed is True
    assert conn.executed == [
        'DELETE FROM "public"."users" WHERE "email" = \'newuser@example.com\';',
        'DELETE FROM "public"."users" WHERE "email" = \'newuser@example.com\';',
    ]


def test_apply_propagates_fk_or_sql_error() -> None:
    """FK violations during DELETE are surfaced loudly and roll back the transaction."""
    trace = _load_trace("trace_bookshop_signup.jsonl", "POST /signup")
    plan = plan_duplicate_creation(_signup_target(), trace)
    conn = _FakeConn(execute_error=RuntimeError("violates foreign key constraint"))
    sb = _FakeConnectSandbox(conn)

    with pytest.raises(RuntimeError, match="foreign key constraint"):
        apply(sb, plan)
    assert conn.rolled_back is True


def test_apply_lost_update_reads_live_value_and_fails_if_row_missing() -> None:
    """apply() populates 'started at <val>' from DB row and raises if row is missing."""
    trace = _load_trace("trace_bookshop_wallet_deposit.jsonl", "POST /wallet/deposit")
    plan_live = plan_lost_update(_wallet_target(), trace, before_values=None)
    conn_ok = _FakeConn(select_row=(250,), select_cols=["balance"])
    applied = apply(_FakeConnectSandbox(conn_ok), plan_live)

    assert len(applied) == 1
    assert "started at 250; no limit" in applied[0].reason
    assert "started at 250; no limit" in plan_live.boundaries[0].reason
    assert all(not s.startswith("UPDATE") for s in conn_ok.executed)

    # Missing row raises RuntimeError
    plan_missing = plan_lost_update(_wallet_target(), trace, before_values=100)
    conn_missing = _FakeConn(select_row=None, select_cols=["balance"])
    with pytest.raises(RuntimeError, match=r"does not exist in public\.wallets"):
        apply(_FakeConnectSandbox(conn_missing), plan_missing)
