"""The scan pipeline (writeskew.pipeline) with fakes built from the fixtures. No Docker."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from writeskew.cli import with_overrides
from writeskew.core.config import Config, ScanSection
from writeskew.core.models import (
    BugClass,
    Difference,
    EvidenceLevel,
    Finding,
    HttpRequest,
    IdentityMode,
    NormalizedState,
    RequestTrace,
    Route,
    Run,
    RunKind,
    ScanReport,
    SeedPlan,
    SqlEvent,
    Target,
)
from writeskew.discovery import routes_from_openapi
from writeskew.oracle.compare import compare
from writeskew.output import html_report
from writeskew.pipeline import scan

FIXTURES = Path(__file__).parent / "fixtures"
FIXTURE_REPORT = json.loads((FIXTURES / "scan_report_bookshop.json").read_text())
FIXTURE_FINDING = Finding.model_validate(FIXTURE_REPORT["findings"][0])
SERIAL, WORST = FIXTURE_FINDING.serial, FIXTURE_FINDING.worst_burst  # 1 order / 14 orders
TWO_ORDERS = NormalizedState(metrics={**SERIAL.metrics, "orders.count": 2})
CHECKOUT_BODY = {"book_id": 7, "qty": 1}


def bookshop_routes() -> list[Route]:
    """The real route mapping of the bookshop's schema, with the dry run's body filled in."""
    routes = routes_from_openapi(json.loads((FIXTURES / "openapi_bookshop.json").read_text()))
    for r in routes:
        if r.key == "POST /checkout":
            r.example_body = CHECKOUT_BODY
    return routes


def dry_run_trace() -> RequestTrace:
    lines = (FIXTURES / "trace_bookshop_checkout.jsonl").read_text().splitlines()
    events = [SqlEvent.model_validate_json(line) for line in lines]
    return RequestTrace(
        request_id="dry-0001", route="POST /checkout", status_code=201, events=events
    )


def target_for(route: Route, trace: RequestTrace) -> Target:
    read, write = trace.events[1], trace.events[2]
    return Target(
        route=route,
        table="books",
        likely_class=BugClass.LIMIT_OVERRUN,
        read_sql=read.statement,
        write_sql=write.statement,
        read_site=read.call_site,
        write_site=write.call_site,
        checked_columns=["books.stock"],
    )


class FakeDiscovery:
    def __init__(
        self, routes: list[Route] | None = None, *, fail_at: str = "", reverse: bool = False
    ) -> None:
        self._routes = routes if routes is not None else bookshop_routes()
        self.fail_at = fail_at
        self.reverse = reverse  # return the targets in the opposite order to the routes

    def routes(self, sandbox: Any) -> list[Route]:
        return self._routes

    def dry_run(self, sandbox: Any, routes: list[Route]) -> list[RequestTrace]:
        sandbox.calls.append("dry run")
        return [
            dry_run_trace().model_copy(update={"route": r.key}) for r in routes if r.changes_data
        ]

    def targets(self, traces: list[RequestTrace], routes: list[Route]) -> list[Target]:
        if self.fail_at == "targets":
            raise RuntimeError("discovery broke while finding targets")
        by_key = {t.route: t for t in traces}
        found = [target_for(r, by_key[r.key]) for r in routes if r.changes_data]
        return found[::-1] if self.reverse else found

    def boundary_plan(self, target: Target, trace: RequestTrace) -> SeedPlan:
        return SeedPlan(boundaries=FIXTURE_FINDING.boundary)


class FakeSandbox:
    base_url = "http://api:8000"
    host_port = ("api", 8000)
    db_dsn = "postgresql://bookshop:bookshop@db:5432/bookshop"
    trace_dir = Path("/writeskew/out/trace")

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.plan: SeedPlan | None = None

    def up(self) -> None:
        self.calls.append("up")

    def down(self) -> None:
        self.calls.append("down")

    def snapshot(self) -> None:
        self.calls.append("snapshot")

    def restore(self) -> None:
        self.calls.append("restore")

    def seed(self, plan: SeedPlan) -> None:
        self.plan = plan
        self.calls.append(f"seed {plan.identity.value} users={plan.users}")

    def identities(self, n: int, mode: IdentityMode) -> list[dict[str, str]]:
        users = [1] * n if mode == IdentityMode.SAME_USER else list(range(1, n + 1))
        return [{"Authorization": f"Bearer user-{u}"} for u in users]

    def stub_calls(self) -> dict[str, int]:
        return {}


Key = tuple[IdentityMode, int]  # (identity mode, copies per burst)


class FakeExecutor:
    """Serial runs leave the states scripted in `serials` per (identity, N) in turn, else
    SERIAL. Bursts leave the states scripted per (identity, N) in turn, or the `steady` state
    for that key on every burst (warm-ups included), else SERIAL."""

    def __init__(
        self,
        script: dict[Key, list[NormalizedState]],
        steady: dict[Key, NormalizedState] | None = None,
        serials: dict[Key, list[NormalizedState]] | None = None,
    ) -> None:
        self._script = {k: list(v) for k, v in script.items()}
        self._steady = steady or {}
        self._serials = {k: list(v) for k, v in (serials or {}).items()}
        self.calls: list[str] = []
        self.copies: list[list[HttpRequest]] = []

    def serial(self, sandbox: FakeSandbox, copies: list[HttpRequest]) -> Run:
        assert sandbox.plan is not None
        scripted = self._serials.get((sandbox.plan.identity, len(copies)), [])
        return self._run(RunKind.SERIAL, sandbox, copies, scripted.pop(0) if scripted else SERIAL)

    def burst(self, sandbox: FakeSandbox, copies: list[HttpRequest]) -> Run:
        assert sandbox.plan is not None
        key = (sandbox.plan.identity, len(copies))
        script = self._script.get(key, [])
        state = self._steady.get(key) or (script.pop(0) if script else SERIAL)
        return self._run(RunKind.BURST, sandbox, copies, state)

    def _run(
        self, kind: RunKind, sandbox: FakeSandbox, copies: list[HttpRequest], state: NormalizedState
    ) -> Run:
        assert sandbox.plan is not None
        self.calls.append(f"{kind.value} {sandbox.plan.identity.value} x{len(copies)}")
        self.copies.append(copies)
        return Run(
            kind=kind,
            n=len(copies),
            statuses=[201] * len(copies),
            state=state,
            started_at=datetime(2026, 11, 5, tzinfo=UTC),
        )


class FakeOracle:
    def normalize(self, sandbox: Any, statuses: list[int]) -> NormalizedState:
        raise AssertionError("the executor normalizes; the pipeline only compares")

    def compare(self, serial: NormalizedState, burst: NormalizedState) -> list[Any]:
        return compare(serial, burst)


SAME, MANY = IdentityMode.SAME_USER, IdentityMode.MANY_USERS
OK_STATE = SERIAL  # a burst that left the baseline state: no violation
OVERSELL = {
    # same-user: every burst leaves one order, so the first mode finds nothing
    (MANY, 2): [TWO_ORDERS, TWO_ORDERS],  # found in 2 of 2 bursts: Reproduced in mode 2 only
}
IMPACT = {(MANY, 20): WORST}  # every 20-copy burst with many users: 14 orders from 1 copy


def run_scan(
    executor: FakeExecutor, sandbox: FakeSandbox | None = None, **kwargs: Any
) -> ScanReport:
    sandbox = sandbox or FakeSandbox()
    return scan(
        Path("/apps/bookshop"),
        kwargs.pop("config", Config()),
        kwargs.pop("discovery", FakeDiscovery()),
        lambda app_dir, config: sandbox,
        executor,
        FakeOracle(),
        **kwargs,
    )


def keys(value: Any) -> Any:
    """The structure of a JSON value: dict keys at every level, ignoring the values."""
    if isinstance(value, dict):
        return {k: keys(v) for k, v in value.items()}
    if isinstance(value, list) and value and isinstance(value[0], dict):
        return [keys(value[0])]
    return None


def test_the_bookshop_scan_has_the_shape_of_the_fixture_report() -> None:
    report = run_scan(FakeExecutor(OVERSELL, IMPACT))
    as_json = json.loads(report.model_dump_json())
    finding = as_json["findings"][0]
    assert keys({**as_json, "findings": [finding]}) == keys(
        {**FIXTURE_REPORT, "findings": [{**FIXTURE_REPORT["findings"][0], "timeline": []}]}
    )
    assert (report.routes_total, report.routes_changing_data, report.targets) == (3, 1, 1)
    assert report.passed == [] and report.exit_code == 1

    f = report.findings[0]
    assert (f.id, f.route, f.bug_class, f.level) == (
        "WS-001",
        "POST /checkout",
        BugClass.LIMIT_OVERRUN,
        EvidenceLevel.REPRODUCED,
    )
    assert (str(f.rate), f.n, f.smallest_n, f.identity) == ("2 of 2 bursts", 2, 2, MANY)
    assert "It breaks with as few as <strong>2</strong> buyers at once." in html_report.render(
        report
    )
    assert f.boundary == FIXTURE_FINDING.boundary
    assert (f.serial, f.worst_burst) == (SERIAL, WORST)
    assert f.differences == FIXTURE_FINDING.differences
    assert (str(f.read_site), str(f.write_site)) == ("app/checkout.py:23", "app/checkout.py:37")
    assert f.read_sql is not None and f.read_sql.startswith("SELECT books.id")
    assert f.write_sql is not None and f.write_sql.startswith("UPDATE books SET stock")
    assert f.headline == (
        "books.stock = 1, 20 requests at once. One at a time: 1 row in orders. At once: 14 rows."
    )


def test_every_copy_carries_the_route_its_body_and_one_identity() -> None:
    executor = FakeExecutor(OVERSELL, IMPACT)
    run_scan(executor)
    impact = executor.copies[-1]
    assert len(impact) == 20
    assert {(c.method, c.path) for c in impact} == {("POST", "/checkout")}
    assert all(c.json_body == CHECKOUT_BODY for c in impact)
    assert [c.headers["Authorization"] for c in impact] == [
        f"Bearer user-{u}" for u in range(1, 21)
    ]


def test_runs_start_from_clean_seeded_data_and_leave_it_clean() -> None:
    """Found in the S1-D-01 integration run: without these restores, each snapshot kept the
    dry run's order and the previous mode's last burst ("one at a time: 6 rows")."""
    sandbox = FakeSandbox()
    executor = FakeExecutor(OVERSELL, IMPACT)
    run_scan(executor, sandbox)
    assert [c for c in sandbox.calls if not c.startswith("burst")] == [
        "up",
        "snapshot",  # the app's own data, before the dry run writes anything
        "dry run",
        "restore",  # undo the dry run
        "seed same-user users=20",
        "snapshot",
        "restore",  # runs, then back to seeded data
        "seed many-users users=20",
        "snapshot",
        "restore",
        "seed many-users users=20",
        "snapshot",
        "restore",  # the impact burst, chosen mode
        "down",
    ]
    # Per mode: 3 warm-up bursts of 20, the serial runs, then 2-copy bursts. Impact: 20, 20.
    assert executor.calls[:4] == ["burst same-user x20"] * 3 + ["serial same-user x2"]
    assert executor.calls[-2:] == ["serial many-users x20", "burst many-users x20"]


def test_a_clean_route_passes_and_is_not_a_finding() -> None:
    report = run_scan(FakeExecutor({}))
    assert report.findings == []
    assert report.passed == ["POST /checkout"]
    assert report.exit_code == 0


def test_a_route_that_changes_its_own_result_is_nondeterministic_not_a_finding() -> None:
    """FR-14 (S2-C-01): the two one-at-a-time runs differ, as `/lottery`'s random prize
    does. The route is listed as nondeterministic, no detection burst is sent, and the
    other identity mode is not tried, even though every burst would differ."""
    executor = FakeExecutor(
        {}, steady={(SAME, 2): TWO_ORDERS}, serials={(SAME, 2): [SERIAL, TWO_ORDERS]}
    )
    report = run_scan(executor)
    assert report.findings == []
    assert report.passed == []
    assert report.nondeterministic == ["POST /checkout"]
    assert report.exit_code == 0
    assert executor.calls == ["burst same-user x20"] * 3 + ["serial same-user x2"] * 2


def test_runs_check_for_nondeterminism_before_the_detection_bursts() -> None:
    executor = FakeExecutor(OVERSELL, IMPACT)
    report = run_scan(executor)
    assert report.nondeterministic == []
    assert executor.calls[3:6] == ["serial same-user x2"] * 2 + ["burst same-user x2"]


def test_the_first_mode_that_reproduces_stops_the_search() -> None:
    """S2-C-02: same-user already gives Reproduced, so many-users is never seeded or run, and
    the impact burst uses the same mode."""
    script = {(SAME, 2): [TWO_ORDERS, TWO_ORDERS]}
    sandbox = FakeSandbox()
    executor = FakeExecutor(script, {(SAME, 20): WORST})
    report = run_scan(executor, sandbox)
    f = report.findings[0]
    assert (f.level, f.identity, str(f.rate)) == (EvidenceLevel.REPRODUCED, SAME, "2 of 2 bursts")
    assert f.worst_burst == WORST
    assert not [c for c in sandbox.calls if "many-users" in c]
    assert not [c for c in executor.calls if "many-users" in c]
    assert executor.calls[-2:] == ["serial same-user x20", "burst same-user x20"]
    assert report.exit_code == 1


def test_a_bug_only_many_users_can_show_is_reproduced_after_a_clean_first_mode() -> None:
    sandbox = FakeSandbox()
    executor = FakeExecutor(OVERSELL, IMPACT)
    report = run_scan(executor, sandbox)
    f = report.findings[0]
    assert (f.level, f.identity, str(f.rate)) == (EvidenceLevel.REPRODUCED, MANY, "2 of 2 bursts")
    assert "seed same-user users=20" in sandbox.calls  # the first mode was tried and found nothing
    assert executor.calls.count("burst same-user x2") == 10  # all 10 bursts, 0 violations


def test_the_modes_are_tried_in_config_order() -> None:
    """With many-users listed first, a bug both modes show is found by many-users alone."""
    config = Config(scan=ScanSection(identities=[MANY, SAME]))
    script = {(MANY, 2): [TWO_ORDERS, TWO_ORDERS], (SAME, 2): [TWO_ORDERS, TWO_ORDERS]}
    executor = FakeExecutor(script, IMPACT)
    report = run_scan(executor, config=config)
    assert report.findings[0].identity == MANY
    assert not [c for c in executor.calls if "same-user" in c]


def test_without_a_reproduced_mode_the_first_mode_with_most_violations_is_suspected() -> None:
    once = {(SAME, 2): [TWO_ORDERS], (MANY, 2): [OK_STATE, OK_STATE, TWO_ORDERS]}
    report = run_scan(FakeExecutor(once))
    f = report.findings[0]
    assert (f.level, f.identity) == (EvidenceLevel.SUSPECTED, SAME)  # 1 of 10 in both modes
    assert str(f.rate) == "1 of 10 bursts"
    assert report.exit_code == 0


def test_a_violation_in_the_second_mode_only_is_suspected_not_a_pass() -> None:
    executor = FakeExecutor({(MANY, 2): [TWO_ORDERS]})
    report = run_scan(executor)
    f = report.findings[0]
    assert (f.level, f.identity, str(f.rate)) == (EvidenceLevel.SUSPECTED, MANY, "1 of 10 bursts")
    assert report.passed == [] and report.exit_code == 0
    assert "serial many-users x20" not in executor.calls  # no impact burst for Suspected


def test_suspected_findings_do_not_fail_the_build_but_a_reproduced_one_does() -> None:
    routes = [
        Route(method="POST", path="/a", changes_data=True, example_body={"x": 1}),
        Route(method="POST", path="/b", changes_data=True, example_body={"x": 2}),
    ]
    suspected = {(SAME, 2): [TWO_ORDERS], (MANY, 2): [TWO_ORDERS]}  # one violation per mode
    only_suspected = run_scan(FakeExecutor(suspected), discovery=FakeDiscovery(routes))
    assert [f.level for f in only_suspected.findings] == [EvidenceLevel.SUSPECTED]
    assert only_suspected.passed == ["POST /b"] and only_suspected.exit_code == 0

    reproduced = {(SAME, 2): [TWO_ORDERS, TWO_ORDERS] * 2}
    mixed = run_scan(FakeExecutor(reproduced, {(SAME, 20): WORST}), discovery=FakeDiscovery(routes))
    assert {f.level for f in mixed.findings} == {EvidenceLevel.REPRODUCED}
    assert mixed.exit_code == 1


def test_no_targets_gives_an_empty_report_and_exit_zero() -> None:
    read_only = [Route(method="GET", path="/books", changes_data=False)]
    executor = FakeExecutor({})
    report = run_scan(executor, discovery=FakeDiscovery(read_only))
    assert (report.targets, report.findings, report.passed, report.nondeterministic) == (
        0,
        [],
        [],
        [],
    )
    assert report.exit_code == 0
    assert executor.calls == []


def test_one_violation_is_suspected_and_runs_no_impact_burst() -> None:
    once = {(MANY, 2): [TWO_ORDERS]}
    config = Config(scan=ScanSection(identities=[MANY]))
    executor = FakeExecutor(once)
    report = run_scan(executor, config=config)
    f = report.findings[0]
    assert (f.level, str(f.rate)) == (EvidenceLevel.SUSPECTED, "1 of 10 bursts")
    assert f.smallest_n is None
    assert f.worst_burst == TWO_ORDERS
    assert f.headline.startswith("books.stock = 1, 2 requests at once.")
    assert "serial many-users x20" not in executor.calls  # no impact run for Suspected
    assert report.exit_code == 0


def test_findings_are_numbered_in_route_order() -> None:
    routes = [
        Route(method="POST", path="/a", changes_data=True, example_body={"x": 1}),
        Route(method="POST", path="/b", changes_data=True, example_body={"x": 2}),
    ]
    script = {(MANY, 2): [TWO_ORDERS] * 4}
    config = Config(scan=ScanSection(identities=[MANY]))
    report = run_scan(
        FakeExecutor(script, IMPACT), discovery=FakeDiscovery(routes, reverse=True), config=config
    )
    assert [(f.id, f.route) for f in report.findings] == [
        ("WS-001", "POST /a"),
        ("WS-002", "POST /b"),
    ]


def test_down_runs_even_when_a_step_raises() -> None:
    sandbox = FakeSandbox()
    with pytest.raises(RuntimeError, match="finding targets"):
        run_scan(
            FakeExecutor(OVERSELL, IMPACT), sandbox, discovery=FakeDiscovery(fail_at="targets")
        )
    assert sandbox.calls == ["up", "snapshot", "dry run", "restore", "down"]


def test_a_scan_with_no_identity_modes_is_refused_before_it_touches_the_app() -> None:
    """`[scan] identities = []` passes the config's validation; the scan would only fail at
    the end, on `max()` of nothing, after the dry run had already run."""
    sandbox = FakeSandbox()
    config = Config(scan=ScanSection(identities=[]))
    with pytest.raises(ValueError, match=r"\[scan\] identities is empty"):
        run_scan(FakeExecutor(OVERSELL, IMPACT), sandbox, config=config)
    assert sandbox.calls == ["up", "down"]


def test_a_route_without_a_body_from_the_dry_run_is_a_clear_error() -> None:
    routes = [
        Route(method="POST", path="/checkout", changes_data=True, request_schema={"type": "object"})
    ]
    sandbox = FakeSandbox()
    with pytest.raises(ValueError, match=r"POST /checkout.*no example_body"):
        run_scan(FakeExecutor({}), sandbox, discovery=FakeDiscovery(routes))
    assert sandbox.calls[-1] == "down"


def test_routes_with_dry_run_errors_appear_in_scan_report_skipped() -> None:
    routes = [
        Route(
            method="POST",
            path="/checkout",
            changes_data=True,
            example_body=CHECKOUT_BODY,
        ),
        Route(
            method="POST",
            path="/signup",
            changes_data=True,
            skip_reason="no valid input (422)",
        ),
    ]
    report = run_scan(FakeExecutor(OVERSELL, IMPACT), discovery=FakeDiscovery(routes))
    assert report.skipped == {"POST /signup": "no valid input (422)"}


def test_finding_explanation_is_filled_from_template() -> None:
    report = run_scan(FakeExecutor(OVERSELL, IMPACT))
    assert len(report.findings) == 1
    explanation = report.findings[0].explanation
    assert "books.stock = 1" in explanation
    assert "race window" in explanation


def test_copies_carry_the_same_idempotency_key_from_route_headers() -> None:
    routes = [
        Route(
            method="POST",
            path="/payments",
            changes_data=True,
            example_body={"amount": 500},
        )
    ]
    object.__setattr__(routes[0], "headers", {"Idempotency-Key": "ws-key-42"})
    executor = FakeExecutor(OVERSELL, IMPACT)
    run_scan(executor, discovery=FakeDiscovery(routes))

    assert executor.copies
    for batch in executor.copies:
        assert all(copy.headers.get("Idempotency-Key") == "ws-key-42" for copy in batch)
        assert all("Authorization" in copy.headers for copy in batch)


def test_retry_target_sends_identical_idempotency_key_and_reports_stub_difference() -> None:
    routes = [
        Route(
            method="POST",
            path="/payments",
            changes_data=True,
            example_body={"amount": 500},
        )
    ]
    retry_serial = NormalizedState(metrics={"stub.payments.calls": 1, "response.codes": [201]})
    retry_burst = NormalizedState(metrics={"stub.payments.calls": 2, "response.codes": [201]})

    class RetryDiscovery(FakeDiscovery):
        def targets(self, traces: list[RequestTrace], routes: list[Route]) -> list[Target]:
            return [
                target_for(r, next(t for t in traces if t.route == r.key)).model_copy(
                    update={"likely_class": BugClass.RETRY_DUPLICATION}
                )
                for r in routes
                if r.changes_data
            ]

    executor = FakeExecutor(
        {(SAME, 2): [retry_burst, retry_burst]},
        steady={(SAME, 20): retry_burst},
        serials={(SAME, 2): [retry_serial, retry_serial], (SAME, 20): [retry_serial]},
    )
    report = run_scan(executor, discovery=RetryDiscovery(routes))

    keys_seen = {copy.headers.get("Idempotency-Key") for batch in executor.copies for copy in batch}
    assert len(keys_seen) == 1 and next(iter(keys_seen)) is not None

    assert len(report.findings) == 1
    finding = report.findings[0]
    assert finding.bug_class == BugClass.RETRY_DUPLICATION
    assert finding.level == EvidenceLevel.REPRODUCED
    assert finding.differences == [Difference(metric="stub.payments.calls", serial=1, burst=2)]


def test_routes_filter_limits_targets_by_method_and_path_or_path_only() -> None:
    routes = [
        Route(method="GET", path="/books", changes_data=False),
        Route(method="POST", path="/checkout", changes_data=True, example_body={"book_id": 7}),
        Route(method="POST", path="/signup", changes_data=True, example_body={"email": "a@b.c"}),
    ]
    script = {(MANY, 2): [TWO_ORDERS, TWO_ORDERS]}
    for selector in (["POST /checkout"], ["/checkout"]):
        report = run_scan(
            FakeExecutor(script, IMPACT),
            discovery=FakeDiscovery(routes),
            routes=selector,
        )
        assert [f.route for f in report.findings] == ["POST /checkout"]
        assert (report.routes_total, report.routes_changing_data, report.targets) == (3, 2, 1)


def test_unknown_route_selector_raises_and_stops_sandbox() -> None:
    sandbox = FakeSandbox()
    with pytest.raises(ValueError, match="unknown route 'POST /missing'"):
        run_scan(FakeExecutor({}), sandbox, routes=["POST /missing"])
    assert sandbox.calls == ["up", "down"]


def test_n_and_bursts_overrides_flow_through_scan_without_early_stop() -> None:
    config = with_overrides(Config(), burst_size=4, bursts=5)
    script = {(SAME, 4): [TWO_ORDERS, OK_STATE, TWO_ORDERS, TWO_ORDERS, OK_STATE]}
    executor = FakeExecutor(script, {(SAME, 20): WORST})
    report = run_scan(executor, config=config)

    finding = report.findings[0]
    assert finding.n == 4
    assert finding.rate.violations == 3 and finding.rate.bursts == 5
    assert executor.calls.count("burst same-user x4") == 5


def test_per_mode_rates_note_and_single_warm_up_across_identity_modes() -> None:
    executor = FakeExecutor(OVERSELL, IMPACT)
    multi = run_scan(executor)
    assert (
        "Rates by identity mode: same-user 0 of 10 bursts, many-users 2 of 2 bursts."
        in multi.findings[0].explanation
    )
    # Warm-up (x20) runs 3 times for the first mode and is skipped on the second mode;
    # impact adds 1 more burst x20, so total burst x20 calls across the target is 4.
    assert executor.calls.count("burst same-user x20") == 3
    assert executor.calls.count("burst many-users x20") == 1

    single = run_scan(FakeExecutor({(SAME, 2): [TWO_ORDERS, TWO_ORDERS]}, {(SAME, 20): WORST}))
    assert "Rates by identity mode:" not in single.findings[0].explanation


def test_reproduced_finding_detected_at_larger_n_shrinks_to_smallest_n() -> None:
    config = Config(scan=ScanSection(burst_size=10))
    script = {
        (SAME, 10): [TWO_ORDERS, TWO_ORDERS],
        (SAME, 2): [OK_STATE] * 10,
        (SAME, 3): [TWO_ORDERS, TWO_ORDERS],
    }
    executor = FakeExecutor(script, {(SAME, 20): WORST})
    report = run_scan(executor, config=config)

    finding = report.findings[0]
    assert finding.n == 10
    assert finding.smallest_n == 3
    assert "burst same-user x5" not in executor.calls
    assert "It breaks with as few as <strong>3</strong> buyers at once." in html_report.render(
        report
    )
