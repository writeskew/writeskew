"""Tests for Target.reason and plain-language target explanations (Lane A, FR-21, S4-A-04).

Verifies:
- Target.reason contract field defaults to empty string and is populated by find_targets.
- Reasons follow Javeria's writing rules (src/writeskew/output/explain/README.md):
  1. Short sentence, one idea (<= 22 words).
  2. Active voice, present tense.
  3. Approved terms only (read, write, lock, unique constraint).
  4. Same-file line shorthand (:line) vs cross-file path.
- Reasons for all RaceBench targets read naturally.
- Suspected findings in pipeline show Target.reason.
"""

from __future__ import annotations

import json
from pathlib import Path

from writeskew.core.models import (
    BugClass,
    CallSite,
    EvidenceLevel,
    Finding,
    NormalizedState,
    Rate,
    RequestTrace,
    Route,
    SqlEvent,
    Target,
)
from writeskew.discovery.catalog import Catalog, TableCatalog
from writeskew.discovery.targets import find_targets, generate_target_reason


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


def test_target_reason_field_contract_default() -> None:
    """Target.reason contract field defaults to empty string and accepts a string."""
    t = Target(
        route=Route(method="POST", path="/checkout", changes_data=True),
        table="books",
        likely_class=BugClass.LIMIT_OVERRUN,
        read_sql="SELECT * FROM books WHERE id = 1",
        write_sql="UPDATE books SET stock = stock - 1 WHERE id = 1",
        read_site=CallSite(file="app/checkout.py", line=23, function="checkout"),
        write_site=CallSite(file="app/checkout.py", line=29, function="checkout"),
        checked_columns=["books.stock"],
    )
    assert t.reason == ""

    t_with_reason = Target(
        route=Route(method="POST", path="/checkout", changes_data=True),
        table="books",
        likely_class=BugClass.LIMIT_OVERRUN,
        read_sql="SELECT * FROM books WHERE id = 1",
        write_sql="UPDATE books SET stock = stock - 1 WHERE id = 1",
        read_site=CallSite(file="app/checkout.py", line=23, function="checkout"),
        write_site=CallSite(file="app/checkout.py", line=29, function="checkout"),
        checked_columns=["books.stock"],
        reason=(
            "reads books.stock at app/checkout.py:23 and writes it at :29 with no lock in between"
        ),
    )
    assert t_with_reason.reason == (
        "reads books.stock at app/checkout.py:23 and writes it at :29 with no lock in between"
    )


def test_generate_target_reason_same_file_shorthand() -> None:
    """When read and write are in the same file, write location uses :line shorthand."""
    reason = generate_target_reason(
        table="books",
        likely_class=BugClass.LIMIT_OVERRUN,
        checked_columns=["books.stock"],
        read_site=CallSite(file="app/checkout.py", line=23, function="checkout"),
        write_site=CallSite(file="app/checkout.py", line=29, function="checkout"),
    )
    expected = (
        "reads books.stock at app/checkout.py:23 and writes it at :29 with no lock in between"
    )
    assert reason == expected
    # Writing rules check: sentence length <= 22 words
    words = reason.split()
    assert len(words) <= 22


def test_generate_target_reason_different_files() -> None:
    """When read and write are in different files, both full paths are shown."""
    reason = generate_target_reason(
        table="accounts",
        likely_class=BugClass.LIMIT_OVERRUN,
        checked_columns=["accounts.balance"],
        read_site=CallSite(file="app/dependencies.py", line=26, function="get_account"),
        write_site=CallSite(file="app/routers/withdrawals.py", line=25, function="withdraw"),
    )
    expected = (
        "reads accounts.balance at app/dependencies.py:26 and writes it at "
        "app/routers/withdrawals.py:25 with no lock in between"
    )
    assert reason == expected
    assert len(reason.split()) <= 22


def test_generate_target_reason_duplicate_creation() -> None:
    """Duplicate creation explains absence of unique constraint."""
    reason = generate_target_reason(
        table="users",
        likely_class=BugClass.DUPLICATE_CREATION,
        checked_columns=["users.email"],
        read_site=CallSite(file="app/signup.py", line=21, function="signup"),
        write_site=CallSite(file="app/signup.py", line=25, function="signup"),
    )
    expected = (
        "reads users.email at app/signup.py:21 and writes it at :25 with no unique constraint"
    )
    assert reason == expected
    assert len(reason.split()) <= 22


def test_generate_target_reason_lost_update() -> None:
    """Lost update explains absence of lock."""
    reason = generate_target_reason(
        table="wallets",
        likely_class=BugClass.LOST_UPDATE,
        checked_columns=["wallets.balance"],
        read_site=CallSite(file="app/wallet.py", line=22, function="deposit"),
        write_site=CallSite(file="app/wallet.py", line=27, function="deposit"),
    )
    expected = (
        "reads wallets.balance at app/wallet.py:22 and writes it at :27 with no lock in between"
    )
    assert reason == expected
    assert len(reason.split()) <= 22


def test_generate_target_reason_retry_duplication() -> None:
    """Retry duplication explains absence of unique constraint."""
    reason = generate_target_reason(
        table="payments",
        likely_class=BugClass.RETRY_DUPLICATION,
        checked_columns=["payments.idempotency_key"],
        read_site=CallSite(file="app/payments.py", line=25, function="pay"),
        write_site=CallSite(file="app/payments.py", line=38, function="pay"),
    )
    expected = (
        "reads payments.idempotency_key at app/payments.py:25 and writes it at :38 "
        "with no unique constraint"
    )
    assert reason == expected
    assert len(reason.split()) <= 22


def test_generate_target_reason_all_racebench_targets() -> None:
    """AC: Reasons for all RaceBench targets read naturally and follow writing rules."""
    racebench_specs = [
        # Bookshop
        (
            "books",
            BugClass.LIMIT_OVERRUN,
            ["books.stock"],
            "app/checkout.py",
            23,
            "app/checkout.py",
            37,
        ),
        (
            "users",
            BugClass.DUPLICATE_CREATION,
            ["users.email"],
            "app/signup.py",
            21,
            "app/signup.py",
            25,
        ),
        (
            "wallets",
            BugClass.LOST_UPDATE,
            ["wallets.balance"],
            "app/wallet.py",
            22,
            "app/wallet.py",
            27,
        ),
        # Couponshop
        (
            "coupons",
            BugClass.LIMIT_OVERRUN,
            ["coupons.used_count"],
            "app/coupons.py",
            24,
            "app/coupons.py",
            36,
        ),
        (
            "payments",
            BugClass.RETRY_DUPLICATION,
            ["payments.idempotency_key"],
            "app/payments.py",
            25,
            "app/payments.py",
            38,
        ),
        (
            "points",
            BugClass.LOST_UPDATE,
            ["points.balance"],
            "app/services/points.py",
            10,
            "app/services/points.py",
            16,
        ),
        # Ledger
        (
            "accounts",
            BugClass.LIMIT_OVERRUN,
            ["accounts.balance"],
            "app/dependencies.py",
            26,
            "app/routers/withdrawals.py",
            25,
        ),
        (
            "accounts",
            BugClass.DUPLICATE_CREATION,
            ["accounts.account_number"],
            "app/repository.py",
            15,
            "app/repository.py",
            19,
        ),
        (
            "invoices",
            BugClass.DUPLICATE_CREATION,
            ["invoices.invoice_number"],
            "app/routers/invoices.py",
            24,
            "app/routers/invoices.py",
            32,
        ),
        (
            "accounts",
            BugClass.LOST_UPDATE,
            ["accounts.balance"],
            "app/routers/transfers.py",
            29,
            "app/routers/transfers.py",
            49,
        ),
        (
            "payouts",
            BugClass.RETRY_DUPLICATION,
            ["payouts.idempotency_key"],
            "app/routers/payouts.py",
            26,
            "app/routers/payouts.py",
            40,
        ),
        (
            "notifications",
            BugClass.RETRY_DUPLICATION,
            ["notifications.idempotency_key"],
            "app/routers/notifications.py",
            27,
            "app/routers/notifications.py",
            45,
        ),
    ]

    for table, bclass, cols, r_file, r_line, w_file, w_line in racebench_specs:
        read_site = CallSite(file=r_file, line=r_line, function="fn")
        write_site = CallSite(file=w_file, line=w_line, function="fn")
        reason = generate_target_reason(table, bclass, cols, read_site, write_site)

        # 1. Starts with active voice 'reads '
        assert reason.startswith("reads ")
        # 2. Contains column reference
        assert cols[0] in reason
        # 3. Contains call site line numbers
        assert str(r_line) in reason
        assert str(w_line) in reason
        # 4. Word count strictly <= 22 words (Javeria rule 1)
        word_count = len(reason.split())
        assert word_count <= 22, f"Reason too long ({word_count} words): {reason}"
        # 5. Ends with approved protection clause
        assert reason.endswith("with no lock in between") or reason.endswith(
            "with no unique constraint"
        )


def test_generate_target_reason_fallbacks() -> None:
    """Missing call sites or checked columns fall back cleanly without breaking."""
    # Missing sites
    r1 = generate_target_reason("books", BugClass.LIMIT_OVERRUN, ["books.stock"], None, None)
    assert r1 == "reads books.stock and writes it with no lock in between"

    # Missing read site
    w_site = CallSite(file="app/checkout.py", line=29, function="checkout")
    r2 = generate_target_reason("books", BugClass.LIMIT_OVERRUN, ["books.stock"], None, w_site)
    assert r2 == "reads books.stock and writes it at app/checkout.py:29 with no lock in between"

    # Missing write site
    r_site = CallSite(file="app/checkout.py", line=23, function="checkout")
    r3 = generate_target_reason("books", BugClass.LIMIT_OVERRUN, ["books.stock"], r_site, None)
    assert r3 == "reads books.stock at app/checkout.py:23 and writes it with no lock in between"

    # Multiple columns
    r4 = generate_target_reason(
        "users", BugClass.DUPLICATE_CREATION, ["users.org", "users.email"], r_site, w_site
    )
    assert r4 == (
        "reads users.org and users.email at app/checkout.py:23 and writes it at :29 "
        "with no unique constraint"
    )

    # Fallback to table when checked_columns is empty
    r5 = generate_target_reason("items", BugClass.LIMIT_OVERRUN, [], r_site, w_site)
    assert r5 == "reads items at app/checkout.py:23 and writes it at :29 with no lock in between"


def test_find_targets_populates_target_reason() -> None:
    """find_targets() attaches non-empty reason to each detected Target."""
    routes = [
        Route(method="POST", path="/checkout", changes_data=True),
        Route(method="POST", path="/signup", changes_data=True),
        Route(method="POST", path="/wallet/deposit", changes_data=True),
    ]

    catalog = Catalog(
        tables={
            "books": TableCatalog(name="books", primary_key=["id"]),
            "users": TableCatalog(name="users", primary_key=["id"]),
            "orders": TableCatalog(name="orders", primary_key=["id"]),
            "wallets": TableCatalog(name="wallets", primary_key=["user_id"]),
        }
    )

    traces = [
        load_fixture_trace("trace_bookshop_checkout.jsonl", "POST /checkout"),
        load_fixture_trace("trace_bookshop_signup.jsonl", "POST /signup"),
        load_fixture_trace("trace_bookshop_wallet_deposit.jsonl", "POST /wallet/deposit"),
    ]

    targets = find_targets(traces, routes, catalog=catalog)
    assert len(targets) == 3

    t_checkout = next(t for t in targets if t.route.path == "/checkout")
    assert t_checkout.reason == (
        "reads books.stock at app/checkout.py:23 and writes it at :37 with no lock in between"
    )

    t_signup = next(t for t in targets if t.route.path == "/signup")
    assert t_signup.reason == (
        "reads users.email at app/signup.py:21 and writes it at :25 with no unique constraint"
    )

    t_deposit = next(t for t in targets if t.route.path == "/wallet/deposit")
    assert t_deposit.reason == (
        "reads wallets.balance at app/wallet.py:22 and writes it at :27 with no lock in between"
    )


def test_suspected_finding_carries_target_reason() -> None:
    """A Finding with EvidenceLevel.SUSPECTED displays target.reason as explanation."""
    target = Target(
        route=Route(method="POST", path="/checkout", changes_data=True),
        table="books",
        likely_class=BugClass.LIMIT_OVERRUN,
        read_sql="SELECT * FROM books WHERE id = 1",
        write_sql="UPDATE books SET stock = stock - 1 WHERE id = 1",
        read_site=CallSite(file="app/checkout.py", line=23, function="checkout"),
        write_site=CallSite(file="app/checkout.py", line=29, function="checkout"),
        checked_columns=["books.stock"],
        reason=(
            "reads books.stock at app/checkout.py:23 and writes it at :29 with no lock in between"
        ),
    )

    finding = Finding(
        id="WS-002",
        route="POST /checkout",
        bug_class=target.likely_class,
        level=EvidenceLevel.SUSPECTED,
        rate=Rate(violations=1, bursts=10),
        n=20,
        smallest_n=None,
        identity="same-user",  # type: ignore[arg-type]
        boundary=[],
        serial=NormalizedState(metrics={}),
        worst_burst=NormalizedState(metrics={}),
        differences=[],
        headline="1 copy in stock, 20 buyers at once.",
        explanation=target.reason,
    )

    assert finding.level is EvidenceLevel.SUSPECTED
    assert finding.explanation == (
        "reads books.stock at app/checkout.py:23 and writes it at :29 with no lock in between"
    )
