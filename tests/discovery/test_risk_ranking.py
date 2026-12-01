"""Unit tests for target risk ranking and `--max-targets` (FR-5, S3-A-90)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from writeskew.core.config import Config
from writeskew.core.models import (
    AppInfo,
    BugClass,
    CallSite,
    IdentityMode,
    NormalizedState,
    RequestTrace,
    Route,
    Run,
    RunKind,
    SeedPlan,
    SqlEvent,
    SqlKind,
    Target,
)
from writeskew.discovery.catalog import Catalog, ColumnInfo, TableCatalog
from writeskew.discovery.targets import find_targets, score_target_risk
from writeskew.pipeline import scan_inside


def _bookshop_catalog() -> Catalog:
    return Catalog(
        tables={
            "books": TableCatalog(
                name="books",
                columns=[
                    ColumnInfo(name="id", type_name="integer", nullable=False),
                    ColumnInfo(name="price_paise", type_name="integer", nullable=False),
                    ColumnInfo(name="stock", type_name="integer", nullable=False),
                ],
                primary_key=["id"],
            ),
            "wallets": TableCatalog(
                name="wallets",
                columns=[
                    ColumnInfo(name="user_id", type_name="integer", nullable=False),
                    ColumnInfo(name="balance", type_name="integer", nullable=False),
                ],
                primary_key=["user_id"],
            ),
            "users": TableCatalog(
                name="users",
                columns=[
                    ColumnInfo(name="id", type_name="integer", nullable=False),
                    ColumnInfo(name="name", type_name="varchar", nullable=False),
                    ColumnInfo(name="email", type_name="varchar", nullable=True),
                ],
                primary_key=["id"],
            ),
        }
    )


def test_bookshop_risk_order_is_checkout_deposit_signup() -> None:
    """AC (S3-A-90): bookshop targets rank checkout > deposit > signup."""
    checkout_route = Route(method="POST", path="/checkout", changes_data=True)
    signup_route = Route(method="POST", path="/signup", changes_data=True)
    deposit_route = Route(method="POST", path="/wallet/deposit", changes_data=True)

    # Deliberately pass traces in reverse/mixed order: signup, deposit, checkout
    traces = [
        RequestTrace(
            request_id="req-signup",
            route=signup_route.key,
            status_code=201,
            events=[
                SqlEvent(
                    ts_ns=1,
                    pid=1,
                    connection_id=1,
                    txn_seq=1,
                    kind=SqlKind.SELECT,
                    statement="SELECT id FROM users WHERE email = %(email)s",
                    tables=["users"],
                    call_site=CallSite(file="app/signup.py", line=21, function="signup"),
                ),
                SqlEvent(
                    ts_ns=2,
                    pid=1,
                    connection_id=1,
                    txn_seq=1,
                    kind=SqlKind.INSERT,
                    statement="INSERT INTO users (name, email) VALUES (%(name)s, %(email)s)",
                    tables=["users"],
                    call_site=CallSite(file="app/signup.py", line=25, function="signup"),
                ),
            ],
        ),
        RequestTrace(
            request_id="req-deposit",
            route=deposit_route.key,
            status_code=200,
            events=[
                SqlEvent(
                    ts_ns=10,
                    pid=1,
                    connection_id=2,
                    txn_seq=1,
                    kind=SqlKind.SELECT,
                    statement="SELECT balance FROM wallets WHERE user_id = %(uid)s",
                    tables=["wallets"],
                    call_site=CallSite(file="app/wallet.py", line=22, function="deposit"),
                ),
                SqlEvent(
                    ts_ns=11,
                    pid=1,
                    connection_id=2,
                    txn_seq=1,
                    kind=SqlKind.UPDATE,
                    statement="UPDATE wallets SET balance = %(bal)s WHERE user_id = %(uid)s",
                    tables=["wallets"],
                    call_site=CallSite(file="app/wallet.py", line=27, function="deposit"),
                ),
            ],
        ),
        RequestTrace(
            request_id="req-checkout",
            route=checkout_route.key,
            status_code=201,
            events=[
                SqlEvent(
                    ts_ns=20,
                    pid=1,
                    connection_id=3,
                    txn_seq=1,
                    kind=SqlKind.SELECT,
                    statement="SELECT stock FROM books WHERE id = %(id)s",
                    tables=["books"],
                    call_site=CallSite(file="app/checkout.py", line=23, function="checkout"),
                ),
                SqlEvent(
                    ts_ns=21,
                    pid=1,
                    connection_id=3,
                    txn_seq=1,
                    kind=SqlKind.UPDATE,
                    statement="UPDATE books SET stock = %(stock)s WHERE id = %(id)s",
                    tables=["books"],
                    call_site=CallSite(file="app/checkout.py", line=29, function="checkout"),
                ),
                SqlEvent(
                    ts_ns=22,
                    pid=1,
                    connection_id=3,
                    txn_seq=1,
                    kind=SqlKind.INSERT,
                    statement="INSERT INTO orders (book_id, qty) VALUES (1, 1)",
                    tables=["orders"],
                    call_site=CallSite(file="app/checkout.py", line=36, function="checkout"),
                ),
            ],
        ),
    ]

    targets = find_targets(
        traces,
        [signup_route, deposit_route, checkout_route],
        catalog=_bookshop_catalog(),
    )
    assert [t.route.path for t in targets] == ["/checkout", "/wallet/deposit", "/signup"]
    assert targets[0].risk > targets[1].risk > targets[2].risk > 0


def test_score_target_risk_factors() -> None:
    """Scores column keywords, numeric types, unique intent, and stub calls."""
    cat = _bookshop_catalog()

    low = score_target_risk(
        table="users",
        likely_class=BugClass.LOST_UPDATE,
        checked_columns=["users.name"],
        catalog=cat,
    )
    unique_col = score_target_risk(
        table="users",
        likely_class=BugClass.DUPLICATE_CREATION,
        checked_columns=["users.email"],
        catalog=cat,
    )
    money_col = score_target_risk(
        table="wallets",
        likely_class=BugClass.LOST_UPDATE,
        checked_columns=["wallets.balance"],
        catalog=cat,
    )
    stubbed = score_target_risk(
        table="orders",
        likely_class=BugClass.RETRY_DUPLICATION,
        checked_columns=["orders.idempotency_key"],
        trace=RequestTrace(
            request_id="r", route="POST /pay", status_code=200, events=[], stub_calls=1
        ),
        catalog=cat,
    )

    assert low < unique_col < money_col
    assert stubbed > low


def test_pipeline_max_targets_cuts_the_tail() -> None:
    """`--max-targets` scans only the top N riskiest targets."""
    r_low = Route(method="POST", path="/signup", changes_data=True, example_body={})
    r_mid = Route(method="POST", path="/wallet/deposit", changes_data=True, example_body={})
    r_top = Route(method="POST", path="/checkout", changes_data=True, example_body={})

    t_low = Target(
        route=r_low,
        table="users",
        likely_class=BugClass.DUPLICATE_CREATION,
        read_sql="SELECT 1",
        write_sql="INSERT INTO users VALUES (1)",
        read_site=None,
        write_site=None,
        risk=35,
    )
    t_mid = Target(
        route=r_mid,
        table="wallets",
        likely_class=BugClass.LOST_UPDATE,
        read_sql="SELECT 1",
        write_sql="UPDATE wallets SET balance = 1",
        read_site=None,
        write_site=None,
        risk=70,
    )
    t_top = Target(
        route=r_top,
        table="books",
        likely_class=BugClass.LIMIT_OVERRUN,
        read_sql="SELECT 1",
        write_sql="UPDATE books SET stock = 0",
        read_site=None,
        write_site=None,
        risk=85,
    )
    traces = [
        RequestTrace(request_id="1", route=r_low.key, status_code=200, events=[]),
        RequestTrace(request_id="2", route=r_mid.key, status_code=200, events=[]),
        RequestTrace(request_id="3", route=r_top.key, status_code=200, events=[]),
    ]

    class _FakeDiscovery:
        def routes(self, sandbox: Any) -> list[Route]:
            return [r_low, r_mid, r_top]

        def dry_run(self, sandbox: Any, routes: list[Route]) -> list[RequestTrace]:
            return traces

        def targets(self, tr: list[RequestTrace], rts: list[Route]) -> list[Target]:
            return [t_low, t_mid, t_top]

        def boundary_plan(self, target: Target, trace: RequestTrace) -> SeedPlan:
            return SeedPlan(users=2)

    class _FakeSandbox:
        def snapshot(self) -> None:
            pass

        def restore(self) -> None:
            pass

        def seed(self, plan: SeedPlan) -> None:
            pass

        def identities(self, n: int, mode: IdentityMode) -> list[dict[str, str]]:
            return [{} for _ in range(n)]

    tested_paths: list[str] = []

    class _FakeExecutor:
        def _mk(self, kind: RunKind, copies: list[Any]) -> Run:
            tested_paths.append(copies[0].path)
            return Run(
                kind=kind,
                n=len(copies),
                statuses=[200] * len(copies),
                state=NormalizedState(metrics={"t.count": 1}),
                started_at=datetime.now(UTC),
            )

        def serial(self, sandbox: Any, copies: list[Any]) -> Run:
            return self._mk(RunKind.SERIAL, copies)

        def burst(self, sandbox: Any, copies: list[Any]) -> Run:
            return self._mk(RunKind.BURST, copies)

    class _FakeOracle:
        def compare(self, serial: Run, burst: Run) -> list[Any]:
            return []

        def timeline(self, **kwargs: Any) -> list[Any]:
            return []

    report = scan_inside(
        _FakeSandbox(),  # type: ignore[arg-type]
        Config(),
        _FakeDiscovery(),  # type: ignore[arg-type]
        _FakeExecutor(),  # type: ignore[arg-type]
        _FakeOracle(),  # type: ignore[arg-type]
        app=AppInfo(name="bookshop", stack="FastAPI"),
        max_targets=2,
    )
    assert report.targets == 2
    assert report.passed == ["POST /checkout", "POST /wallet/deposit"]
    assert set(tested_paths) == {"/checkout", "/wallet/deposit"}
