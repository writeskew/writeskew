"""Tests for target detection (Lane A, S1-A-04).

Verifies identifying read-then-write targets from dry-run traces, atomic update
exclusions, row lock protection exclusions, and SqlDiscovery conformance to Discovery protocol.
"""

from __future__ import annotations

import json
from pathlib import Path

from writeskew.core.interfaces import Discovery
from writeskew.core.models import (
    BugClass,
    CallSite,
    RequestTrace,
    Route,
    SqlEvent,
    SqlKind,
)
from writeskew.discovery import SqlDiscovery, find_targets


def load_fixture_trace(fixture_name: str, route_key: str = "POST /checkout") -> RequestTrace:
    """Load SqlEvent lines from tests/fixtures/<fixture_name> into a RequestTrace."""
    fixture_path = Path("tests/fixtures") / fixture_name
    events = [
        SqlEvent.model_validate(json.loads(line))
        for line in fixture_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    return RequestTrace(
        request_id="dry-0001",
        route=route_key,
        status_code=201,
        events=events,
    )


def test_discovery_protocol_conformance() -> None:
    """AC: isinstance(SqlDiscovery(), Discovery) is true."""
    disco = SqlDiscovery()
    assert isinstance(disco, Discovery)


def test_planted_fixture_gives_one_target_clean_gives_zero() -> None:
    """AC: Planted fixture -> 1 target with exact lines; clean fixture -> 0.

    Planted: table 'books', read at app/checkout.py:23, write at :37, checked ['books.stock'].
    Clean: zero targets because SELECT uses FOR UPDATE.
    """
    checkout_route = Route(
        method="POST",
        path="/checkout",
        changes_data=True,
    )
    routes = [checkout_route]

    # 1. Planted fixture
    planted_trace = load_fixture_trace("trace_bookshop_checkout.jsonl")
    planted_targets = find_targets([planted_trace], routes)

    assert len(planted_targets) == 1
    t = planted_targets[0]
    assert t.route.key == "POST /checkout"
    assert t.table == "books"
    assert t.likely_class == BugClass.LIMIT_OVERRUN
    assert t.checked_columns == ["books.stock"]

    # Verify exact call sites
    assert t.read_site is not None
    assert t.read_site.file == "app/checkout.py"
    assert t.read_site.line == 23
    assert t.read_site.function == "checkout"

    assert t.write_site is not None
    assert t.write_site.file == "app/checkout.py"
    assert t.write_site.line == 37
    assert t.write_site.function == "checkout"

    # 2. Clean twin fixture
    clean_trace = load_fixture_trace("trace_bookshop_checkout_clean.jsonl")
    clean_targets = find_targets([clean_trace], routes)
    assert len(clean_targets) == 0


def test_atomic_update_is_not_a_target() -> None:
    """AC: A trace where the write is UPDATE t SET c = c - %(x)s is not a target (atomic update)."""
    route = Route(method="POST", path="/checkout", changes_data=True)

    events = [
        # Unlocked read
        SqlEvent(
            ts_ns=1000,
            pid=1,
            request_id="dry-0001",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.SELECT,
            statement="SELECT id, stock FROM items WHERE id = %(id)s",
            tables=["items"],
            for_update=False,
            call_site=CallSite(file="app/routes.py", line=10, function="dec_stock"),
        ),
        # Atomic update in place: stock = stock - %(qty)s
        SqlEvent(
            ts_ns=2000,
            pid=1,
            request_id="dry-0001",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.UPDATE,
            statement="UPDATE items SET stock = stock - %(qty)s WHERE id = %(id)s",
            tables=["items"],
            for_update=False,
            call_site=CallSite(file="app/routes.py", line=15, function="dec_stock"),
        ),
    ]

    trace = RequestTrace(
        request_id="dry-0001",
        route="POST /checkout",
        status_code=200,
        events=events,
    )

    targets = find_targets([trace], [route])
    assert len(targets) == 0


def test_lost_update_classification_without_other_insert() -> None:
    """Verify read-then-write without other INSERT is classified as lost_update."""
    route = Route(method="PUT", path="/profile", changes_data=True)

    events = [
        SqlEvent(
            ts_ns=1000,
            pid=1,
            request_id="dry-0001",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.SELECT,
            statement="SELECT bio FROM profiles WHERE id = %(id)s",
            tables=["profiles"],
            for_update=False,
            call_site=CallSite(file="app/profile.py", line=20, function="update_bio"),
        ),
        SqlEvent(
            ts_ns=2000,
            pid=1,
            request_id="dry-0001",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.UPDATE,
            statement="UPDATE profiles SET bio = %(bio)s WHERE id = %(id)s",
            tables=["profiles"],
            for_update=False,
            call_site=CallSite(file="app/profile.py", line=25, function="update_bio"),
        ),
    ]

    trace = RequestTrace(
        request_id="dry-0001",
        route="PUT /profile",
        status_code=200,
        events=events,
    )

    targets = find_targets([trace], [route])
    assert len(targets) == 1
    assert targets[0].likely_class == BugClass.LOST_UPDATE
    assert targets[0].checked_columns == ["profiles.bio"]


def test_read_write_across_different_transactions_is_not_target() -> None:
    """Verify that SELECT in transaction 1 and UPDATE in transaction 2 are not grouped."""
    route = Route(method="POST", path="/op", changes_data=True)

    events = [
        # Txn 1
        SqlEvent(
            ts_ns=1000,
            pid=1,
            request_id="dry-0001",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.SELECT,
            statement="SELECT stock FROM items WHERE id = 1",
            tables=["items"],
            for_update=False,
        ),
        # Txn 2
        SqlEvent(
            ts_ns=2000,
            pid=1,
            request_id="dry-0001",
            connection_id=1,
            txn_seq=2,
            kind=SqlKind.UPDATE,
            statement="UPDATE items SET stock = %(stock)s WHERE id = 1",
            tables=["items"],
            for_update=False,
        ),
    ]

    trace = RequestTrace(
        request_id="dry-0001",
        route="POST /op",
        status_code=200,
        events=events,
    )

    targets = find_targets([trace], [route])
    assert len(targets) == 0
