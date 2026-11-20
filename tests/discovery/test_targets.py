"""Tests for target detection (Lane A, S1-A-04 & S2-A-02).

Verifies identifying read-then-write targets from dry-run traces across limit_overrun,
duplicate_creation, and lost_update bug classes, as well as the 6 protections:
1. Row locking on read (FOR UPDATE / FOR NO KEY UPDATE / FOR SHARE / FOR KEY SHARE)
2. Atomic update (SET c = c ± :x)
3. Conditional update (WHERE c >= :x)
4. INSERT ... ON CONFLICT
5. Unique index covering K in catalog
6. SERIALIZABLE isolation level
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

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
from writeskew.discovery.catalog import Catalog, ForeignKey, TableCatalog, UniqueIndex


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
        status_code=200 if "wallet" in fixture_name else 201,
        events=events,
    )


def test_discovery_protocol_conformance() -> None:
    """AC: isinstance(SqlDiscovery(), Discovery) is true."""
    disco = SqlDiscovery()
    assert isinstance(disco, Discovery)


def test_planted_fixture_gives_three_targets_clean_gives_zero() -> None:
    """AC: Planted: 3 targets with the right classes. Clean: 0.

    Planted targets:
      1. POST /checkout -> limit_overrun on 'books' (checked: ['books.stock'])
      2. POST /signup -> duplicate_creation on 'users' (checked: ['users.email'])
      3. POST /wallet/deposit -> lost_update on 'wallets' (checked: ['wallets.balance'])

    Clean twin: 0 targets (checkout read has FOR UPDATE; signup has unique index on email;
    deposit has atomic update).
    """
    routes = [
        Route(method="POST", path="/checkout", changes_data=True),
        Route(method="POST", path="/signup", changes_data=True),
        Route(method="POST", path="/wallet/deposit", changes_data=True),
    ]

    planted_catalog = Catalog(
        tables={
            "books": TableCatalog(name="books", primary_key=["id"]),
            "users": TableCatalog(name="users", primary_key=["id"]),
            "orders": TableCatalog(name="orders", primary_key=["id"]),
            "wallets": TableCatalog(name="wallets", primary_key=["user_id"]),
        }
    )

    clean_catalog = Catalog(
        tables={
            "books": TableCatalog(name="books", primary_key=["id"]),
            "users": TableCatalog(
                name="users",
                primary_key=["id"],
                unique_indexes=[
                    UniqueIndex(name="uq_users_email", columns=("email",), predicate=None)
                ],
            ),
            "orders": TableCatalog(name="orders", primary_key=["id"]),
            "wallets": TableCatalog(name="wallets", primary_key=["user_id"]),
        }
    )

    # 1. Planted fixture traces -> 3 targets
    planted_traces = [
        load_fixture_trace("trace_bookshop_checkout.jsonl", "POST /checkout"),
        load_fixture_trace("trace_bookshop_signup.jsonl", "POST /signup"),
        load_fixture_trace("trace_bookshop_wallet_deposit.jsonl", "POST /wallet/deposit"),
    ]
    planted_targets = find_targets(planted_traces, routes, catalog=planted_catalog)

    assert len(planted_targets) == 3

    t_checkout = next(t for t in planted_targets if t.route.path == "/checkout")
    assert t_checkout.table == "books"
    assert t_checkout.likely_class == BugClass.LIMIT_OVERRUN
    assert t_checkout.checked_columns == ["books.stock"]
    assert t_checkout.read_site == CallSite(file="app/checkout.py", line=23, function="checkout")
    assert t_checkout.write_site == CallSite(file="app/checkout.py", line=37, function="checkout")

    t_signup = next(t for t in planted_targets if t.route.path == "/signup")
    assert t_signup.table == "users"
    assert t_signup.likely_class == BugClass.DUPLICATE_CREATION
    assert t_signup.checked_columns == ["users.email"]
    assert t_signup.read_site == CallSite(file="app/signup.py", line=21, function="signup")
    assert t_signup.write_site == CallSite(file="app/signup.py", line=25, function="signup")

    t_deposit = next(t for t in planted_targets if t.route.path == "/wallet/deposit")
    assert t_deposit.table == "wallets"
    assert t_deposit.likely_class == BugClass.LOST_UPDATE
    assert t_deposit.checked_columns == ["wallets.balance"]
    assert t_deposit.read_site == CallSite(file="app/wallet.py", line=22, function="deposit")
    assert t_deposit.write_site == CallSite(file="app/wallet.py", line=27, function="deposit")

    # 2. Clean twin traces -> 0 targets
    clean_traces = [
        load_fixture_trace("trace_bookshop_checkout_clean.jsonl", "POST /checkout"),
        load_fixture_trace("trace_bookshop_signup_clean.jsonl", "POST /signup"),
        load_fixture_trace("trace_bookshop_wallet_deposit_clean.jsonl", "POST /wallet/deposit"),
    ]
    clean_targets = find_targets(clean_traces, routes, catalog=clean_catalog)
    assert len(clean_targets) == 0


# ---------------------------------------------------------------------------
# Table-driven tests for every protection in the spec
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("lock_clause", "for_update_bool", "is_protected"),
    [
        ("FOR UPDATE", True, True),
        ("FOR UPDATE", False, True),
        ("FOR NO KEY UPDATE", False, True),
        ("FOR SHARE", False, True),
        ("FOR KEY SHARE", False, True),
        ("", False, False),
    ],
)
def test_protection_row_locking_on_read(
    lock_clause: str, for_update_bool: bool, is_protected: bool
) -> None:
    """AC: Protection 1: FOR UPDATE / FOR NO KEY UPDATE / FOR SHARE on the read."""
    route = Route(method="POST", path="/item/update", changes_data=True)
    read_sql = f"SELECT id, stock FROM items WHERE id = 1 {lock_clause}".strip()
    events = [
        SqlEvent(
            ts_ns=1000,
            pid=1,
            request_id="dry-0001",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.SELECT,
            statement=read_sql,
            tables=["items"],
            for_update=for_update_bool,
        ),
        SqlEvent(
            ts_ns=2000,
            pid=1,
            request_id="dry-0001",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.UPDATE,
            statement="UPDATE items SET stock = 5 WHERE id = 1",
            tables=["items"],
            for_update=False,
        ),
    ]
    trace = RequestTrace(
        request_id="dry-0001", route="POST /item/update", status_code=200, events=events
    )
    targets = find_targets([trace], [route])
    if is_protected:
        assert len(targets) == 0
    else:
        assert len(targets) == 1
        assert targets[0].likely_class == BugClass.LOST_UPDATE


@pytest.mark.parametrize(
    ("set_clause", "is_protected"),
    [
        ("stock = stock - %(qty)s", True),
        ("stock = stock + %(qty)s", True),
        ("stock = stock * %(factor)s", True),
        ("stock = %(new_stock)s", False),
    ],
)
def test_protection_atomic_update(set_clause: str, is_protected: bool) -> None:
    """AC: Protection 2: UPDATE ... SET c = c ± :x (atomic update)."""
    route = Route(method="POST", path="/items/adjust", changes_data=True)
    events = [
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
        ),
        SqlEvent(
            ts_ns=2000,
            pid=1,
            request_id="dry-0001",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.UPDATE,
            statement=f"UPDATE items SET {set_clause} WHERE id = %(id)s",
            tables=["items"],
            for_update=False,
        ),
    ]
    trace = RequestTrace(
        request_id="dry-0001", route="POST /items/adjust", status_code=200, events=events
    )
    targets = find_targets([trace], [route])
    if is_protected:
        assert len(targets) == 0
    else:
        assert len(targets) == 1
        assert targets[0].likely_class == BugClass.LOST_UPDATE


@pytest.mark.parametrize(
    ("where_clause", "is_protected"),
    [
        ("WHERE id = %(id)s AND stock >= %(qty)s", True),
        ("WHERE id = %(id)s AND stock > 0", True),
        ("WHERE %(qty)s <= stock AND id = %(id)s", True),
        ("WHERE id = %(id)s", False),
    ],
)
def test_protection_conditional_update(where_clause: str, is_protected: bool) -> None:
    """AC: Protection 3: UPDATE ... WHERE c >= :x (conditional update)."""
    route = Route(method="POST", path="/items/decrement", changes_data=True)
    events = [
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
        ),
        SqlEvent(
            ts_ns=2000,
            pid=1,
            request_id="dry-0001",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.UPDATE,
            statement=f"UPDATE items SET stock = %(stock)s {where_clause}",
            tables=["items"],
            for_update=False,
        ),
    ]
    trace = RequestTrace(
        request_id="dry-0001",
        route="POST /items/decrement",
        status_code=200,
        events=events,
    )
    targets = find_targets([trace], [route])
    if is_protected:
        assert len(targets) == 0
    else:
        assert len(targets) == 1
        assert targets[0].likely_class == BugClass.LOST_UPDATE


@pytest.mark.parametrize(
    ("conflict_clause", "is_protected"),
    [
        ("ON CONFLICT (email) DO NOTHING", True),
        ("ON CONFLICT (email) DO UPDATE SET name = EXCLUDED.name", True),
        ("", False),
    ],
)
def test_protection_insert_on_conflict(conflict_clause: str, is_protected: bool) -> None:
    """AC: Protection 4: INSERT ... ON CONFLICT."""
    route = Route(method="POST", path="/users", changes_data=True)
    insert_sql = (
        f"INSERT INTO users (email, name) VALUES (%(email)s, %(name)s) {conflict_clause}".strip()
    )
    events = [
        SqlEvent(
            ts_ns=1000,
            pid=1,
            request_id="dry-0001",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.SELECT,
            statement="SELECT id FROM users WHERE email = %(email)s",
            tables=["users"],
            for_update=False,
        ),
        SqlEvent(
            ts_ns=2000,
            pid=1,
            request_id="dry-0001",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.INSERT,
            statement=insert_sql,
            tables=["users"],
            for_update=False,
        ),
    ]
    trace = RequestTrace(request_id="dry-0001", route="POST /users", status_code=201, events=events)
    targets = find_targets([trace], [route])
    if is_protected:
        assert len(targets) == 0
    else:
        assert len(targets) == 1
        assert targets[0].likely_class == BugClass.DUPLICATE_CREATION
        assert targets[0].checked_columns == ["users.email"]


@pytest.mark.parametrize(
    ("unique_indexes", "is_protected"),
    [
        ([UniqueIndex(name="uq_email", columns=("email",), predicate=None)], True),
        (
            [
                UniqueIndex(
                    name="idx_active_email",
                    columns=("email",),
                    predicate="(deleted_at IS NULL)",
                )
            ],
            False,
        ),
        ([], False),
    ],
)
def test_protection_unique_index_in_catalog(
    unique_indexes: list[UniqueIndex], is_protected: bool
) -> None:
    """AC: Protection 5: A unique index covering K in the database catalog."""
    route = Route(method="POST", path="/signup", changes_data=True)
    events = [
        SqlEvent(
            ts_ns=1000,
            pid=1,
            request_id="dry-0001",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.SELECT,
            statement="SELECT id FROM users WHERE email = %(email)s",
            tables=["users"],
            for_update=False,
        ),
        SqlEvent(
            ts_ns=2000,
            pid=1,
            request_id="dry-0001",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.INSERT,
            statement="INSERT INTO users (name, email) VALUES (%(name)s, %(email)s)",
            tables=["users"],
            for_update=False,
        ),
    ]
    trace = RequestTrace(
        request_id="dry-0001", route="POST /signup", status_code=201, events=events
    )
    catalog = Catalog(
        tables={
            "users": TableCatalog(
                name="users",
                columns=[],
                primary_key=["id"],
                unique_indexes=unique_indexes,
            )
        }
    )
    targets = find_targets([trace], [route], catalog=catalog)
    if is_protected:
        assert len(targets) == 0
    else:
        assert len(targets) == 1
        assert targets[0].likely_class == BugClass.DUPLICATE_CREATION
        assert targets[0].checked_columns == ["users.email"]


@pytest.mark.parametrize(
    ("iso_statement", "is_protected"),
    [
        ("SET TRANSACTION ISOLATION LEVEL SERIALIZABLE", True),
        ("SET SESSION CHARACTERISTICS AS TRANSACTION ISOLATION LEVEL SERIALIZABLE", True),
        ("BEGIN TRANSACTION ISOLATION LEVEL SERIALIZABLE", True),
        ("SET TRANSACTION ISOLATION LEVEL READ COMMITTED", False),
        ("", False),
    ],
)
def test_protection_serializable_isolation(iso_statement: str, is_protected: bool) -> None:
    """AC: Protection 6: SERIALIZABLE isolation when the trace shows it."""
    route = Route(method="POST", path="/wallet/transfer", changes_data=True)
    events: list[SqlEvent] = []
    if iso_statement:
        events.append(
            SqlEvent(
                ts_ns=500,
                pid=1,
                request_id="dry-0001",
                connection_id=1,
                txn_seq=1,
                kind=SqlKind.OTHER,
                statement=iso_statement,
                tables=[],
                for_update=False,
            )
        )
    events.extend(
        [
            SqlEvent(
                ts_ns=1000,
                pid=1,
                request_id="dry-0001",
                connection_id=1,
                txn_seq=1,
                kind=SqlKind.SELECT,
                statement="SELECT balance FROM wallets WHERE user_id = %(uid)s",
                tables=["wallets"],
                for_update=False,
            ),
            SqlEvent(
                ts_ns=2000,
                pid=1,
                request_id="dry-0001",
                connection_id=1,
                txn_seq=1,
                kind=SqlKind.UPDATE,
                statement="UPDATE wallets SET balance = %(bal)s WHERE user_id = %(uid)s",
                tables=["wallets"],
                for_update=False,
            ),
        ]
    )
    trace = RequestTrace(
        request_id="dry-0001",
        route="POST /wallet/transfer",
        status_code=200,
        events=events,
    )
    targets = find_targets([trace], [route])
    if is_protected:
        assert len(targets) == 0
    else:
        assert len(targets) == 1
        assert targets[0].likely_class == BugClass.LOST_UPDATE
        assert targets[0].checked_columns == ["wallets.balance"]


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
    trace = RequestTrace(request_id="dry-0001", route="POST /op", status_code=200, events=events)
    targets = find_targets([trace], [route])
    assert len(targets) == 0


def test_couponshop_payments_planted_retry_target_and_clean_twin_not_target() -> None:
    """AC (S3-A-02): couponshop /payments -> retry target; clean twin -> not a target."""
    route = Route(
        method="POST",
        path="/payments",
        changes_data=True,
        headers={"Idempotency-Key": "ws-1111-2222"},
    )

    # 1. Planted couponshop:
    # - Catalog has NO unique constraint on key in idempotency_keys
    # - Planted trace has SELECT by key, then INSERT into idempotency_keys (with stub call)
    planted_catalog = Catalog(
        tables={
            "idempotency_keys": TableCatalog(
                name="idempotency_keys",
                primary_key=["id"],
            ),
        }
    )
    planted_events = [
        SqlEvent(
            ts_ns=1000,
            pid=1,
            request_id="dry-0001",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.SELECT,
            statement="SELECT key, charge_id FROM idempotency_keys WHERE key = %(k)s",
            tables=["idempotency_keys"],
            call_site=CallSite(file="app/payments.py", line=25, function="create_payment"),
            for_update=False,
        ),
        SqlEvent(
            ts_ns=2000,
            pid=1,
            request_id="dry-0001",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.INSERT,
            statement="INSERT INTO idempotency_keys (key, charge_id) VALUES (%(k)s, %(cid)s)",
            tables=["idempotency_keys"],
            call_site=CallSite(file="app/payments.py", line=38, function="create_payment"),
            for_update=False,
        ),
    ]
    planted_trace = RequestTrace(
        request_id="dry-0001",
        route="POST /payments",
        status_code=200,
        events=planted_events,
        stub_calls=1,
    )

    planted_targets = find_targets([planted_trace], [route], catalog=planted_catalog)
    assert len(planted_targets) == 1
    t = planted_targets[0]
    assert t.route.path == "/payments"
    assert t.table == "idempotency_keys"
    assert t.likely_class == BugClass.RETRY_DUPLICATION
    assert t.checked_columns == ["idempotency_keys.key"]
    assert t.read_site == CallSite(file="app/payments.py", line=25, function="create_payment")
    assert t.write_site == CallSite(file="app/payments.py", line=38, function="create_payment")

    # 2. Clean twin:
    # - Catalog has unique constraint on key
    # - Clean trace has INSERT ... ON CONFLICT (key) DO NOTHING, then UPDATE charge_id
    clean_catalog = Catalog(
        tables={
            "idempotency_keys": TableCatalog(
                name="idempotency_keys",
                primary_key=["id"],
                unique_indexes=[
                    UniqueIndex(name="uq_idempotency_keys_key", columns=("key",), predicate=None)
                ],
            ),
        }
    )
    clean_events = [
        SqlEvent(
            ts_ns=1000,
            pid=1,
            request_id="dry-0002",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.INSERT,
            statement=(
                "INSERT INTO idempotency_keys (key) VALUES (%(k)s) ON CONFLICT (key) DO NOTHING"
            ),
            tables=["idempotency_keys"],
            call_site=CallSite(file="app/payments.py", line=23, function="create_payment"),
            for_update=False,
        ),
        SqlEvent(
            ts_ns=2000,
            pid=1,
            request_id="dry-0002",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.UPDATE,
            statement="UPDATE idempotency_keys SET charge_id = %(cid)s WHERE key = %(k)s",
            tables=["idempotency_keys"],
            call_site=CallSite(file="app/payments.py", line=39, function="create_payment"),
            for_update=False,
        ),
    ]
    clean_trace = RequestTrace(
        request_id="dry-0002",
        route="POST /payments",
        status_code=200,
        events=clean_events,
        stub_calls=1,
    )

    clean_targets = find_targets([clean_trace], [route], catalog=clean_catalog)
    assert len(clean_targets) == 0


def test_retry_duplication_key_checked_then_never_stored() -> None:
    """AC (S3-A-02): Idempotency key checked then never stored -> retry_duplication target."""
    route = Route(
        method="POST",
        path="/orders/pay",
        changes_data=True,
        headers={"Idempotency-Key": "ws-key-1"},
    )
    events = [
        SqlEvent(
            ts_ns=1000,
            pid=1,
            request_id="dry-0003",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.SELECT,
            statement="SELECT key FROM idempotency_keys WHERE key = %(k)s",
            tables=["idempotency_keys"],
            call_site=CallSite(file="app/orders.py", line=15, function="pay_order"),
            for_update=False,
        ),
        SqlEvent(
            ts_ns=2000,
            pid=1,
            request_id="dry-0003",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.INSERT,
            statement="INSERT INTO orders (id, amount) VALUES (%(id)s, %(amt)s)",
            tables=["orders"],
            call_site=CallSite(file="app/orders.py", line=30, function="pay_order"),
            for_update=False,
        ),
    ]
    trace = RequestTrace(
        request_id="dry-0003",
        route="POST /orders/pay",
        status_code=200,
        events=events,
        stub_calls=1,
    )
    targets = find_targets([trace], [route])
    assert len(targets) == 1
    assert targets[0].likely_class == BugClass.RETRY_DUPLICATION
    assert targets[0].table == "orders"


def test_retry_duplication_unique_constraint_on_key_is_protected() -> None:
    """AC (S3-A-02): Key stored with unique constraint on key -> protected."""
    route = Route(
        method="POST",
        path="/payments",
        changes_data=True,
        headers={"Idempotency-Key": "ws-key-2"},
    )
    catalog = Catalog(
        tables={
            "idempotency_keys": TableCatalog(
                name="idempotency_keys",
                primary_key=["id"],
                unique_indexes=[
                    UniqueIndex(name="uq_idempotency_keys_key", columns=("key",), predicate=None)
                ],
            ),
        }
    )
    events = [
        SqlEvent(
            ts_ns=1000,
            pid=1,
            request_id="dry-0004",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.SELECT,
            statement="SELECT key, charge_id FROM idempotency_keys WHERE key = %(k)s",
            tables=["idempotency_keys"],
            call_site=CallSite(file="app/payments.py", line=25, function="create_payment"),
            for_update=False,
        ),
        SqlEvent(
            ts_ns=2000,
            pid=1,
            request_id="dry-0004",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.INSERT,
            statement="INSERT INTO idempotency_keys (key, charge_id) VALUES (%(k)s, %(cid)s)",
            tables=["idempotency_keys"],
            call_site=CallSite(file="app/payments.py", line=38, function="create_payment"),
            for_update=False,
        ),
    ]
    trace = RequestTrace(
        request_id="dry-0004",
        route="POST /payments",
        status_code=200,
        events=events,
        stub_calls=1,
    )
    targets = find_targets([trace], [route], catalog=catalog)
    assert len(targets) == 0


@pytest.mark.parametrize(
    ("lock_statement", "is_protected"),
    [
        ("SELECT pg_advisory_xact_lock(12345)", True),
        ("SELECT pg_advisory_lock(%(key)s)", True),
        ("SELECT pg_try_advisory_xact_lock(1)", True),
        ("", False),
    ],
)
def test_protection_advisory_lock(lock_statement: str, is_protected: bool) -> None:
    """AC (S3-A-04): Protection 7: Transaction advisory lock serializes executions."""
    route = Route(method="POST", path="/transfers", changes_data=True)
    events: list[SqlEvent] = []
    if lock_statement:
        events.append(
            SqlEvent(
                ts_ns=500,
                pid=1,
                request_id="dry-adv",
                connection_id=1,
                txn_seq=1,
                kind=SqlKind.OTHER,
                statement=lock_statement,
                tables=[],
                for_update=False,
            )
        )
    events.extend(
        [
            SqlEvent(
                ts_ns=1000,
                pid=1,
                request_id="dry-adv",
                connection_id=1,
                txn_seq=1,
                kind=SqlKind.SELECT,
                statement="SELECT balance FROM accounts WHERE id = %(id)s",
                tables=["accounts"],
                for_update=False,
            ),
            SqlEvent(
                ts_ns=2000,
                pid=1,
                request_id="dry-adv",
                connection_id=1,
                txn_seq=1,
                kind=SqlKind.UPDATE,
                statement="UPDATE accounts SET balance = %(bal)s WHERE id = %(id)s",
                tables=["accounts"],
                for_update=False,
            ),
        ]
    )
    trace = RequestTrace(
        request_id="dry-adv",
        route="POST /transfers",
        status_code=200,
        events=events,
    )
    targets = find_targets([trace], [route])
    if is_protected:
        assert len(targets) == 0
    else:
        assert len(targets) == 1


def test_protection_advisory_lock_after_read_not_protected() -> None:
    """AC (S3-A-04): Advisory lock taken after read (lock-too-late) does not protect."""
    route = Route(method="POST", path="/transfers", changes_data=True)
    events = [
        SqlEvent(
            ts_ns=1000,
            pid=1,
            request_id="dry-adv-late",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.SELECT,
            statement="SELECT balance FROM accounts WHERE id = %(id)s",
            tables=["accounts"],
            for_update=False,
        ),
        SqlEvent(
            ts_ns=1500,
            pid=1,
            request_id="dry-adv-late",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.OTHER,
            statement="SELECT pg_advisory_xact_lock(%(id)s)",
            tables=[],
            for_update=False,
        ),
        SqlEvent(
            ts_ns=2000,
            pid=1,
            request_id="dry-adv-late",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.UPDATE,
            statement="UPDATE accounts SET balance = %(bal)s WHERE id = %(id)s",
            tables=["accounts"],
            for_update=False,
        ),
    ]
    trace = RequestTrace(
        request_id="dry-adv-late",
        route="POST /transfers",
        status_code=200,
        events=events,
    )
    targets = find_targets([trace], [route])
    assert len(targets) == 1, "Lock taken after read is racy and must produce a target"


@pytest.mark.parametrize(
    ("select_statement", "is_protected"),
    [
        ("SELECT id FROM queue WHERE status = 'pending' LIMIT 1 FOR UPDATE SKIP LOCKED", True),
        ("SELECT id FROM queue WHERE status = 'pending' FOR SHARE SKIP LOCKED", True),
        ("SELECT id FROM queue WHERE status = 'pending'", False),
    ],
)
def test_protection_skip_locked(select_statement: str, is_protected: bool) -> None:
    """AC (S3-A-04): Protection 8: Row locking with SKIP LOCKED prevents concurrency on same row."""
    route = Route(method="POST", path="/tasks/claim", changes_data=True)
    events = [
        SqlEvent(
            ts_ns=1000,
            pid=1,
            request_id="dry-skip",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.SELECT,
            statement=select_statement,
            tables=["queue"],
            for_update="FOR UPDATE" in select_statement,
        ),
        SqlEvent(
            ts_ns=2000,
            pid=1,
            request_id="dry-skip",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.UPDATE,
            statement="UPDATE queue SET status = 'running' WHERE id = 1",
            tables=["queue"],
            for_update=False,
        ),
    ]
    trace = RequestTrace(
        request_id="dry-skip",
        route="POST /tasks/claim",
        status_code=200,
        events=events,
    )
    targets = find_targets([trace], [route])
    if is_protected:
        assert len(targets) == 0
    else:
        assert len(targets) == 1


@pytest.mark.parametrize(
    ("update_statement", "is_protected"),
    [
        (
            "UPDATE queue SET status = 'running' WHERE id IN "
            "(SELECT id FROM queue WHERE status = 'pending' LIMIT 1 FOR UPDATE SKIP LOCKED)",
            True,
        ),
        ("UPDATE queue SET status = 'running' WHERE id = 1", False),
    ],
)
def test_protection_skip_locked_write(update_statement: str, is_protected: bool) -> None:
    """AC (S3-A-04): Protection 8: SKIP LOCKED in write statement prevents concurrency."""
    route = Route(method="POST", path="/tasks/claim", changes_data=True)
    events = [
        SqlEvent(
            ts_ns=1000,
            pid=1,
            request_id="dry-skip-w",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.SELECT,
            statement="SELECT id FROM queue WHERE status = 'pending'",
            tables=["queue"],
            for_update=False,
        ),
        SqlEvent(
            ts_ns=2000,
            pid=1,
            request_id="dry-skip-w",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.UPDATE,
            statement=update_statement,
            tables=["queue"],
            for_update=False,
        ),
    ]
    trace = RequestTrace(
        request_id="dry-skip-w",
        route="POST /tasks/claim",
        status_code=200,
        events=events,
    )
    targets = find_targets([trace], [route])
    if is_protected:
        assert len(targets) == 0
    else:
        assert len(targets) == 1


def test_protection_earlier_parent_lock() -> None:
    """AC (S3-A-04): Protection 9: Lock on parent table with FK serializes child writes."""
    catalog = Catalog(
        tables={
            "orders": TableCatalog(name="orders", primary_key=["id"]),
            "items": TableCatalog(
                name="items",
                primary_key=["id"],
                foreign_keys=[
                    ForeignKey(
                        name="fk_items_order",
                        columns=("order_id",),
                        target_table="orders",
                        target_columns=("id",),
                    )
                ],
            ),
        }
    )
    route = Route(method="POST", path="/orders/items", changes_data=True)
    events = [
        SqlEvent(
            ts_ns=500,
            pid=1,
            request_id="dry-parent",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.SELECT,
            statement="SELECT * FROM orders WHERE id = :order_id FOR UPDATE",
            tables=["orders"],
            for_update=True,
        ),
        SqlEvent(
            ts_ns=1000,
            pid=1,
            request_id="dry-parent",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.SELECT,
            statement="SELECT count(*) FROM items WHERE order_id = :order_id",
            tables=["items"],
            for_update=False,
        ),
        SqlEvent(
            ts_ns=2000,
            pid=1,
            request_id="dry-parent",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.UPDATE,
            statement="UPDATE items SET status = 'confirmed' WHERE order_id = :order_id",
            tables=["items"],
            for_update=False,
        ),
    ]
    trace = RequestTrace(
        request_id="dry-parent",
        route="POST /orders/items",
        status_code=200,
        events=events,
    )
    targets = find_targets([trace], [route], catalog=catalog)
    assert len(targets) == 0, "Earlier FOR UPDATE on parent table orders must protect child items"


def test_protection_earlier_parent_lock_unrelated_table_not_protected() -> None:
    """AC (S3-A-04): Locking an unrelated table (e.g. users) must not suppress races on books."""
    catalog = Catalog(
        tables={
            "users": TableCatalog(name="users", primary_key=["id"]),
            "books": TableCatalog(name="books", primary_key=["id"]),
        }
    )
    route = Route(method="POST", path="/checkout", changes_data=True)
    events = [
        SqlEvent(
            ts_ns=500,
            pid=1,
            request_id="dry-unrel",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.SELECT,
            statement="SELECT * FROM users WHERE id = :me FOR UPDATE",
            tables=["users"],
            for_update=True,
        ),
        SqlEvent(
            ts_ns=1000,
            pid=1,
            request_id="dry-unrel",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.SELECT,
            statement="SELECT stock FROM books WHERE id = :book_id",
            tables=["books"],
            for_update=False,
        ),
        SqlEvent(
            ts_ns=2000,
            pid=1,
            request_id="dry-unrel",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.UPDATE,
            statement="UPDATE books SET stock = :new_stock WHERE id = :book_id",
            tables=["books"],
            for_update=False,
        ),
    ]
    trace = RequestTrace(
        request_id="dry-unrel",
        route="POST /checkout",
        status_code=200,
        events=events,
    )
    targets = find_targets([trace], [route], catalog=catalog)
    assert len(targets) == 1, "Unrelated table lock must not suppress target on books"


def test_protection_earlier_parent_lock_for_share_not_protected() -> None:
    """AC (S3-A-04): Non-exclusive FOR SHARE on parent does not serialize child writes."""
    catalog = Catalog(
        tables={
            "orders": TableCatalog(name="orders", primary_key=["id"]),
            "items": TableCatalog(
                name="items",
                primary_key=["id"],
                foreign_keys=[
                    ForeignKey(
                        name="fk_items_order",
                        columns=("order_id",),
                        target_table="orders",
                        target_columns=("id",),
                    )
                ],
            ),
        }
    )
    route = Route(method="POST", path="/orders/items", changes_data=True)
    events = [
        SqlEvent(
            ts_ns=500,
            pid=1,
            request_id="dry-share",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.SELECT,
            statement="SELECT * FROM orders WHERE id = :order_id FOR SHARE",
            tables=["orders"],
            for_update=True,
        ),
        SqlEvent(
            ts_ns=1000,
            pid=1,
            request_id="dry-share",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.SELECT,
            statement="SELECT count(*) FROM items WHERE order_id = :order_id",
            tables=["items"],
            for_update=False,
        ),
        SqlEvent(
            ts_ns=2000,
            pid=1,
            request_id="dry-share",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.UPDATE,
            statement="UPDATE items SET status = 'confirmed' WHERE order_id = :order_id",
            tables=["items"],
            for_update=False,
        ),
    ]
    trace = RequestTrace(
        request_id="dry-share",
        route="POST /orders/items",
        status_code=200,
        events=events,
    )
    targets = find_targets([trace], [route], catalog=catalog)
    assert len(targets) == 1, "FOR SHARE on parent must not suppress target on items"


@pytest.mark.parametrize(
    ("read_id", "write_id", "is_protected"),
    [
        (1, 2, True),  # Different rows (id 1 vs id 2)
        (1, 1, False),  # Same row (id 1 vs id 1)
    ],
)
def test_protection_different_row_update(read_id: int, write_id: int, is_protected: bool) -> None:
    """AC (S3-A-04): Protection 10: Read and write filter on different keys/predicates."""
    route = Route(method="POST", path="/users/status", changes_data=True)
    events = [
        SqlEvent(
            ts_ns=1000,
            pid=1,
            request_id="dry-diff",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.SELECT,
            statement="SELECT id, role FROM users WHERE users.id = :auth_id",
            parameters={"auth_id": read_id},
            tables=["users"],
            for_update=False,
        ),
        SqlEvent(
            ts_ns=2000,
            pid=1,
            request_id="dry-diff",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.UPDATE,
            statement="UPDATE users SET active = false WHERE id = :target_id",
            parameters={"target_id": write_id},
            tables=["users"],
            for_update=False,
        ),
    ]
    trace = RequestTrace(
        request_id="dry-diff",
        route="POST /users/status",
        status_code=200,
        events=events,
    )
    targets = find_targets([trace], [route])
    if is_protected:
        assert len(targets) == 0
    else:
        assert len(targets) == 1


def test_protection_different_row_with_or_not_disjoint() -> None:
    """AC (S3-A-04): WHERE clause with OR cannot be assumed disjoint."""
    route = Route(method="POST", path="/accounts/adjust", changes_data=True)
    events = [
        SqlEvent(
            ts_ns=1000,
            pid=1,
            request_id="dry-or",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.SELECT,
            statement="SELECT balance FROM accounts WHERE id = 1 OR id = 2",
            tables=["accounts"],
            for_update=False,
        ),
        SqlEvent(
            ts_ns=2000,
            pid=1,
            request_id="dry-or",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.UPDATE,
            statement="UPDATE accounts SET balance = :new_bal WHERE id = 1",
            tables=["accounts"],
            for_update=False,
        ),
    ]
    trace = RequestTrace(
        request_id="dry-or",
        route="POST /accounts/adjust",
        status_code=200,
        events=events,
    )
    targets = find_targets([trace], [route])
    assert len(targets) == 1, "WHERE with OR cannot be treated as disjoint"


def test_protection_different_row_with_not_not_disjoint() -> None:
    """AC (S3-A-04): WHERE clause with NOT cannot be assumed disjoint."""
    route = Route(method="POST", path="/accounts/adjust", changes_data=True)
    events = [
        SqlEvent(
            ts_ns=1000,
            pid=1,
            request_id="dry-not",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.SELECT,
            statement="SELECT balance FROM accounts WHERE NOT id = 2",
            tables=["accounts"],
            for_update=False,
        ),
        SqlEvent(
            ts_ns=2000,
            pid=1,
            request_id="dry-not",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.UPDATE,
            statement="UPDATE accounts SET balance = :new_bal WHERE id = 1",
            tables=["accounts"],
            for_update=False,
        ),
    ]
    trace = RequestTrace(
        request_id="dry-not",
        route="POST /accounts/adjust",
        status_code=200,
        events=events,
    )
    targets = find_targets([trace], [route])
    assert len(targets) == 1, "WHERE with NOT cannot be treated as disjoint"
