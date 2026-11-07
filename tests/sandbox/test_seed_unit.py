"""Unit tests for boundary seeding (FR-10, S1-B-04).

Runs without Docker daemon (-m "not docker").
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

from writeskew.core.models import (
    Boundary,
    BugClass,
    Route,
    SqlEvent,
    SqlKind,
    Target,
)
from writeskew.sandbox.seed import (
    apply,
    build_seed_sql,
    explain_limit_boundary,
    plan_limit_boundary,
    read_before_values,
)

FIXTURES_DIR = Path(__file__).resolve().parents[2] / "tests" / "fixtures"
CHECKOUT_TRACE_PATH = FIXTURES_DIR / "trace_bookshop_checkout.jsonl"


def _load_planted_trace_events() -> list[SqlEvent]:
    """Load events from tests/fixtures/trace_bookshop_checkout.jsonl."""
    events: list[SqlEvent] = []
    for line in CHECKOUT_TRACE_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            events.append(SqlEvent.model_validate(json.loads(line)))
    return events


def _make_bookshop_target(checked_columns: list[str] | None = None) -> Target:
    return Target(
        route=Route(method="POST", path="/checkout", changes_data=True),
        table="books",
        likely_class=BugClass.LIMIT_OVERRUN,
        read_sql="SELECT books.id ...",
        write_sql="UPDATE books SET stock ...",
        read_site=None,
        write_site=None,
        checked_columns=checked_columns or ["books.stock"],
    )


def test_planted_fixture_boundary_calculation() -> None:
    """The planted bookshop fixture + before value 12 yields Boundary stock=1."""
    events = _load_planted_trace_events()
    target = _make_bookshop_target(["books.stock"])

    plan = plan_limit_boundary(target, events, before_values=12)
    assert len(plan.boundaries) == 1
    b = plan.boundaries[0]
    assert b.table == "books"
    assert b.where == {"id": 3}
    assert b.set == {"stock": 1}
    assert "stock 12 -> 11: each request takes 1, so stock is set to 1" in b.reason


def test_boundary_delta_proportional() -> None:
    """Before value 12 with dry-run writing 9 yields delta=3, so set={'stock': 3}."""
    events = _load_planted_trace_events()
    # Modify update event in trace to write stock=9 instead of 11
    for ev in events:
        if ev.kind == SqlKind.UPDATE:
            ev.parameters = {"stock": 9, "books_id": 3}

    target = _make_bookshop_target(["stock"])
    plan = plan_limit_boundary(target, events, before_values={"stock": 12})
    assert len(plan.boundaries) == 1
    b = plan.boundaries[0]
    assert b.set == {"stock": 3}
    assert "stock 12 -> 9: each request takes 3, so stock is set to 3" in b.reason


def test_update_increases_value_yields_no_boundary() -> None:
    """An UPDATE that increases a value (e.g. 11 -> 12) yields NO boundary and explains why."""
    events = _load_planted_trace_events()
    # Before value 11 while dry run writes 12 (an increase)
    for ev in events:
        if ev.kind == SqlKind.UPDATE:
            ev.parameters = {"stock": 12, "books_id": 3}

    target = _make_bookshop_target(["stock"])
    plan = plan_limit_boundary(target, events, before_values=11)
    assert len(plan.boundaries) == 0

    reasons = explain_limit_boundary(target, events, before_values=11)
    assert len(reasons) == 1
    assert "increases by 1" in reasons[0]
    assert "no limit overrun boundary planned" in reasons[0]


def test_equal_values_yields_no_boundary() -> None:
    """Equal values (12 -> 12) yield NO boundary with reason saying value is unchanged."""
    events = _load_planted_trace_events()
    for ev in events:
        if ev.kind == SqlKind.UPDATE:
            ev.parameters = {"stock": 12, "books_id": 3}

    target = _make_bookshop_target(["stock"])
    plan = plan_limit_boundary(target, events, before_values=12)
    assert len(plan.boundaries) == 0

    reasons = explain_limit_boundary(target, events, before_values=12)
    assert len(reasons) == 1
    assert "unchanged" in reasons[0]


def test_null_or_missing_before_value() -> None:
    """Missing or NULL before-value yields NO boundary and explains why."""
    events = _load_planted_trace_events()
    target = _make_bookshop_target(["stock"])

    # NULL before-value
    plan_null = plan_limit_boundary(target, events, before_values={"stock": None})
    assert len(plan_null.boundaries) == 0
    reasons_null = explain_limit_boundary(target, events, before_values={"stock": None})
    assert "missing or NULL" in reasons_null[0]

    # Missing before-value (empty dict)
    plan_missing = plan_limit_boundary(target, events, before_values={})
    assert len(plan_missing.boundaries) == 0
    reasons_missing = explain_limit_boundary(target, events, before_values={})
    assert "missing or NULL" in reasons_missing[0]


def test_non_numeric_values() -> None:
    """Non-numeric values yield NO boundary and explain why."""
    events = _load_planted_trace_events()
    target = _make_bookshop_target(["stock"])

    plan = plan_limit_boundary(target, events, before_values="not_a_number")
    assert len(plan.boundaries) == 0
    reasons = explain_limit_boundary(target, events, before_values="not_a_number")
    assert "non-numeric" in reasons[0]


def test_no_update_in_trace() -> None:
    """When trace contains no UPDATE writing to the checked column, no boundary is planned."""
    events = [e for e in _load_planted_trace_events() if e.kind != SqlKind.UPDATE]
    target = _make_bookshop_target(["stock"])

    plan = plan_limit_boundary(target, events, before_values=12)
    assert len(plan.boundaries) == 0
    reasons = explain_limit_boundary(target, events, before_values=12)
    assert "no UPDATE statement found" in reasons[0]


def test_two_checked_columns() -> None:
    """Handling several checked columns produces multiple boundaries."""
    event = SqlEvent(
        ts_ns=1,
        pid=1,
        request_id="dry-001",
        connection_id=1,
        txn_seq=1,
        kind=SqlKind.UPDATE,
        statement=(
            "UPDATE inventory SET stock = %(stock)s, reserved = %(reserved)s WHERE id = %(id)s"
        ),
        parameters={"stock": 10, "reserved": 5, "id": 42},
        tables=["inventory"],
    )
    target = Target(
        route=Route(method="POST", path="/reserve", changes_data=True),
        table="inventory",
        likely_class=BugClass.LIMIT_OVERRUN,
        read_sql="",
        write_sql="",
        read_site=None,
        write_site=None,
        checked_columns=["stock", "reserved"],
    )
    before_vals = {"stock": 12, "reserved": 8}
    plan = plan_limit_boundary(target, [event], before_values=before_vals)

    assert len(plan.boundaries) == 2
    b_reserved, b_stock = plan.boundaries  # sorted alphabetically by column
    assert b_reserved.set == {"reserved": 3}
    assert b_reserved.where == {"id": 42}
    assert b_stock.set == {"stock": 2}
    assert b_stock.where == {"id": 42}


def test_where_with_two_params() -> None:
    """WHERE clause with multiple conditions correctly captures all WHERE parameters."""
    event = SqlEvent(
        ts_ns=1,
        pid=1,
        request_id="dry-001",
        connection_id=1,
        txn_seq=1,
        kind=SqlKind.UPDATE,
        statement=(
            "UPDATE seats SET booked = %(booked)s WHERE flight_id = %(f_id)s AND seat_no = %(s_no)s"
        ),
        parameters={"booked": 1, "f_id": "AI-101", "s_no": "12B"},
        tables=["seats"],
    )
    target = Target(
        route=Route(method="POST", path="/seats/book", changes_data=True),
        table="seats",
        likely_class=BugClass.LIMIT_OVERRUN,
        read_sql="",
        write_sql="",
        read_site=None,
        write_site=None,
        checked_columns=["booked"],
    )
    plan = plan_limit_boundary(target, [event], before_values={"booked": 2})
    assert len(plan.boundaries) == 1
    b = plan.boundaries[0]
    assert b.where == {"flight_id": "AI-101", "seat_no": "12B"}
    assert b.set == {"booked": 1}


def test_deterministic_boundary_order() -> None:
    """Boundaries are sorted deterministically regardless of input event or column order."""
    ev1 = SqlEvent(
        ts_ns=2,
        pid=1,
        request_id="r1",
        connection_id=1,
        txn_seq=1,
        kind=SqlKind.UPDATE,
        statement="UPDATE items SET qty = %(qty)s WHERE id = %(id)s",
        parameters={"qty": 5, "id": 20},
        tables=["items"],
    )
    ev2 = SqlEvent(
        ts_ns=1,
        pid=1,
        request_id="r1",
        connection_id=1,
        txn_seq=1,
        kind=SqlKind.UPDATE,
        statement="UPDATE items SET qty = %(qty)s WHERE id = %(id)s",
        parameters={"qty": 5, "id": 10},
        tables=["items"],
    )
    target = Target(
        route=Route(method="POST", path="/buy", changes_data=True),
        table="items",
        likely_class=BugClass.LIMIT_OVERRUN,
        read_sql="",
        write_sql="",
        read_site=None,
        write_site=None,
        checked_columns=["qty"],
    )
    before_vals = {10: {"qty": 8}, 20: {"qty": 6}}

    # Forward order
    plan1 = plan_limit_boundary(target, [ev1, ev2], before_vals)
    # Reverse order
    plan2 = plan_limit_boundary(target, [ev2, ev1], before_vals)

    assert [b.where["id"] for b in plan1.boundaries] == [10, 20]
    assert [b.where["id"] for b in plan2.boundaries] == [10, 20]


def test_build_seed_sql_safe_quoting() -> None:
    """build_seed_sql safely quotes identifiers and values, preventing injection."""
    from writeskew.core.models import SeedPlan

    # Normal valid boundary
    plan = SeedPlan(
        boundaries=[
            Boundary(table="books", where={"id": 3}, set={"stock": 1}),
            Boundary(table="orders", where={"id": 10, "tenant": "corp"}, set={"qty": Decimal("5")}),
        ]
    )
    sql_text = build_seed_sql(plan)
    assert sql_text.startswith("BEGIN;\n")
    assert sql_text.endswith("\nCOMMIT;")
    assert 'UPDATE "public"."books" SET "stock" = 1 WHERE "id" = 3;' in sql_text
    expected_orders = (
        'UPDATE "public"."orders" SET "qty" = 5 WHERE "id" = 10 AND "tenant" = \'corp\';'
    )
    assert expected_orders in sql_text

    # Empty plan yields empty string
    assert build_seed_sql(SeedPlan(boundaries=[])) == ""

    # Hostile identifier is rejected with ValueError
    hostile_plan = SeedPlan(
        boundaries=[
            Boundary(table='books"; DROP TABLE books;--', where={"id": 1}, set={"stock": 1})
        ]
    )
    with pytest.raises(ValueError, match="Invalid SQL identifier"):
        build_seed_sql(hostile_plan)


def test_read_before_values_error_when_no_snapshot() -> None:
    """read_before_values raises clear RuntimeError when snapshot table does not exist."""
    sandbox_mock = MagicMock()
    # Mock connect cursor returning False for table existence
    mock_conn = MagicMock()
    mock_cursor = MagicMock()
    mock_cursor.fetchone.return_value = None
    mock_conn.execute.return_value = mock_cursor
    sandbox_mock.connect.return_value.__enter__.return_value = mock_conn

    target = _make_bookshop_target(["stock"])
    events = _load_planted_trace_events()

    with pytest.raises(RuntimeError, match="Snapshot table 'ws_snap_books' does not exist"):
        read_before_values(sandbox_mock, target, events)


def test_apply_empty_plan_noop() -> None:
    """apply(sandbox, plan) with an empty plan makes no database calls and returns []."""
    from writeskew.core.models import SeedPlan

    sandbox_mock = MagicMock()
    applied = apply(sandbox_mock, SeedPlan(boundaries=[]))
    assert applied == []
    sandbox_mock.connect.assert_not_called()
    sandbox_mock.exec_in_db.assert_not_called()


def test_apply_clones_users_when_fewer_than_plan_users(monkeypatch: pytest.MonkeyPatch) -> None:
    """AC 4: apply() clones rows up to plan.users when table is simple."""
    from writeskew.core.config import AuthSection, Config
    from writeskew.core.models import SeedPlan

    sandbox = MagicMock()
    sandbox.config = Config(
        auth=AuthSection(
            header="Authorization: Bearer user-{id}",
            users="SELECT id FROM users ORDER BY id",
        )
    )

    monkeypatch.setattr("writeskew.sandbox.identity.fetch_users_list", lambda sb, q: [1, 2])
    monkeypatch.setattr("writeskew.sandbox.identity.check_table_is_simple", lambda sb, tbl: True)

    cloned: list[tuple[str, int]] = []

    def mock_clone(sb: Any, tbl: str, count: int) -> None:
        cloned.append((tbl, count))

    monkeypatch.setattr("writeskew.sandbox.identity.clone_users", mock_clone)

    plan = SeedPlan(boundaries=[], users=5)
    apply(sandbox, plan)

    assert cloned == [("users", 3)]


def test_apply_does_not_clone_when_enough_users(monkeypatch: pytest.MonkeyPatch) -> None:
    """AC 4: apply() does nothing if database already has >= plan.users users."""
    from writeskew.core.config import AuthSection, Config
    from writeskew.core.models import SeedPlan

    sandbox = MagicMock()
    sandbox.config = Config(
        auth=AuthSection(
            header="Authorization: Bearer user-{id}",
            users="SELECT id FROM users ORDER BY id",
        )
    )

    monkeypatch.setattr(
        "writeskew.sandbox.identity.fetch_users_list", lambda sb, q: [1, 2, 3, 4, 5]
    )
    clone_called = False

    def mock_clone(sb: Any, tbl: str, count: int) -> None:
        nonlocal clone_called
        clone_called = True

    monkeypatch.setattr("writeskew.sandbox.identity.clone_users", mock_clone)

    plan = SeedPlan(boundaries=[], users=3)
    apply(sandbox, plan)

    assert not clone_called


def test_apply_does_not_clone_when_plan_users_falsy(monkeypatch: pytest.MonkeyPatch) -> None:
    """AC 4: apply() does nothing when plan.users is 0 or unset."""
    from writeskew.core.models import SeedPlan

    sandbox = MagicMock()
    fetch_called = False

    def mock_fetch(sb: Any, q: str) -> list[Any]:
        nonlocal fetch_called
        fetch_called = True
        return [1, 2]

    monkeypatch.setattr("writeskew.sandbox.identity.fetch_users_list", mock_fetch)

    plan = SeedPlan(boundaries=[], users=0)
    apply(sandbox, plan)

    assert not fetch_called


def test_apply_warns_when_users_table_not_simple(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """AC 4: apply() logs a warning and does not clone when table is not simple."""
    import logging

    from writeskew.core.config import AuthSection, Config
    from writeskew.core.models import SeedPlan

    sandbox = MagicMock()
    sandbox.config = Config(
        auth=AuthSection(
            header="Authorization: Bearer user-{id}",
            users="SELECT id FROM complex_users ORDER BY id",
        )
    )

    monkeypatch.setattr("writeskew.sandbox.identity.fetch_users_list", lambda sb, q: [1, 2])
    monkeypatch.setattr("writeskew.sandbox.identity.check_table_is_simple", lambda sb, tbl: False)

    clone_called = False

    def mock_clone(sb: Any, tbl: str, count: int) -> None:
        nonlocal clone_called
        clone_called = True

    monkeypatch.setattr("writeskew.sandbox.identity.clone_users", mock_clone)

    plan = SeedPlan(boundaries=[], users=5)
    with caplog.at_level(logging.WARNING, logger="writeskew.sandbox.seed"):
        apply(sandbox, plan)

    assert not clone_called
    assert "support simple row cloning" in caplog.text
