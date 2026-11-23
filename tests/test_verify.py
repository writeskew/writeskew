"""writeskew verify (S4-C-01, FR-25): 50 bursts to Fix verified. Runs without Docker."""

from __future__ import annotations

from pathlib import Path

import pytest
from test_pipeline import (
    FIXTURE_FINDING,
    MANY,
    TWO_ORDERS,
    FakeDiscovery,
    FakeExecutor,
    FakeOracle,
    FakeSandbox,
    run_scan,
)

from writeskew.core.config import Config, ScanSection
from writeskew.core.models import EvidenceLevel, Finding, Rate
from writeskew.verify import (
    VERIFY_BURSTS,
    VerifyError,
    VerifyRecords,
    apply_to_report,
    collector,
    level_after_verify,
    read_records,
    verify_inside,
    write_records,
)

CONFIG = Config(scan=ScanSection(burst_size=2))
DETECTED_KEY = (MANY, 2)


def detect() -> tuple[Finding, VerifyRecords]:
    """A bookshop scan that reproduces the bug in many-users mode, and what it saved."""
    records = VerifyRecords()
    executor = FakeExecutor({DETECTED_KEY: [TWO_ORDERS, TWO_ORDERS]})
    report = run_scan(executor, config=CONFIG, on_finding=collector(records))
    assert [f.level for f in report.findings] == [EvidenceLevel.REPRODUCED]
    return report.findings[0], records


def verify(executor: FakeExecutor, finding: Finding, records: VerifyRecords) -> Finding:
    record = records.get(finding.id)
    assert record is not None
    return verify_inside(
        FakeSandbox(), CONFIG, FakeDiscovery(), executor, FakeOracle(), finding, record
    )


def bursts_sent(executor: FakeExecutor, size: int) -> int:
    return sum(1 for c in executor.calls if c.startswith("burst") and c.endswith(f"x{size}"))


def test_the_scan_saves_what_verify_needs_for_every_finding() -> None:
    finding, records = detect()
    record = records.get("ws-001")  # the id is matched without case
    assert record is not None
    assert (record.route, record.identity, record.n) == (finding.route, finding.identity, 2)
    assert record.plan.boundaries == finding.boundary
    assert len(record.copies) == 2


def test_a_fixed_route_is_fix_verified_after_50_clean_bursts() -> None:
    finding, records = detect()
    executor = FakeExecutor({})  # every burst leaves the one-at-a-time state
    verified = verify(executor, finding, records)
    assert verified.level is EvidenceLevel.FIX_VERIFIED
    assert verified.rate == Rate(violations=0, bursts=VERIFY_BURSTS)
    assert verified.id == finding.id
    # 50 counted bursts, plus the 3 warm-up bursts, all at the detection size or larger
    assert bursts_sent(executor, 2) == VERIFY_BURSTS


def test_a_route_that_still_races_stays_reproduced_with_the_new_rate() -> None:
    finding, records = detect()
    executor = FakeExecutor({}, steady={DETECTED_KEY: TWO_ORDERS})
    verified = verify_inside(
        FakeSandbox(),
        CONFIG,
        FakeDiscovery(),
        executor,
        FakeOracle(),
        finding,
        records.records[0],
    )
    assert verified.level is EvidenceLevel.REPRODUCED
    assert verified.rate == Rate(violations=VERIFY_BURSTS, bursts=VERIFY_BURSTS)
    assert verified.worst_burst == TWO_ORDERS
    assert verified.differences  # recomputed against the baseline


def test_one_violation_in_fifty_is_not_fix_verified() -> None:
    finding, records = detect()
    executor = FakeExecutor({DETECTED_KEY: [TWO_ORDERS]})  # only the first burst is bad
    verified = verify(executor, finding, records)
    assert verified.level is EvidenceLevel.REPRODUCED
    assert verified.rate == Rate(violations=1, bursts=VERIFY_BURSTS)


def test_the_levels_after_verify() -> None:
    assert level_after_verify(Rate(violations=0, bursts=50)) is EvidenceLevel.FIX_VERIFIED
    assert level_after_verify(Rate(violations=1, bursts=50)) is EvidenceLevel.REPRODUCED


def test_discovery_runs_again_for_that_route_only() -> None:
    finding, records = detect()
    sandbox = FakeSandbox()
    verify_inside(
        sandbox,
        CONFIG,
        FakeDiscovery(),
        FakeExecutor({}),
        FakeOracle(),
        finding,
        records.records[0],
    )
    assert sandbox.calls.count("dry run") == 1
    assert sandbox.plan is not None and sandbox.plan.identity is finding.identity


def test_when_the_fix_removed_the_pattern_the_stored_plan_and_copies_are_used() -> None:
    finding, records = detect()

    class NoTargets(FakeDiscovery):
        def targets(self, traces, routes):  # type: ignore[no-untyped-def]
            return []

    executor = FakeExecutor({})
    verified = verify_inside(
        FakeSandbox(),
        CONFIG,
        NoTargets(),
        executor,
        FakeOracle(),
        finding,
        records.records[0],
    )
    assert verified.level is EvidenceLevel.FIX_VERIFIED
    assert bursts_sent(executor, 2) == VERIFY_BURSTS
    sent = [(c.method, c.path, c.json_body) for c in executor.copies[-1]]
    assert sent == [(c.method, c.path, c.json_body) for c in records.records[0].copies]


def test_a_route_that_changes_its_own_result_cannot_be_verified() -> None:
    finding, records = detect()
    executor = FakeExecutor({}, serials={(MANY, 2): [FIXTURE_FINDING.serial, TWO_ORDERS]})
    with pytest.raises(VerifyError, match="disagree"):
        verify_inside(
            FakeSandbox(),
            CONFIG,
            FakeDiscovery(),
            executor,
            FakeOracle(),
            finding,
            records.records[0],
        )


def test_the_records_round_trip_through_the_findings_folder(tmp_path: Path) -> None:
    _, records = detect()
    assert read_records(tmp_path) is None
    write_records(records, tmp_path)
    assert read_records(tmp_path) == records


def test_a_verified_finding_replaces_the_old_one_in_the_report() -> None:
    finding, records = detect()
    report = run_scan(FakeExecutor({DETECTED_KEY: [TWO_ORDERS, TWO_ORDERS]}), config=CONFIG)
    verified = verify(FakeExecutor({}), finding, records)
    updated = apply_to_report(report, verified)
    assert [f.level for f in updated.findings] == [EvidenceLevel.FIX_VERIFIED]
    assert updated.exit_code == 0
