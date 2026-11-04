"""Repeat, rate and evidence level (writeskew.oracle.evidence), with a fake executor."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path

import pytest

from writeskew.core.config import ScanSection, load
from writeskew.core.models import (
    EvidenceLevel,
    HttpRequest,
    NormalizedState,
    Rate,
    Run,
    RunKind,
)
from writeskew.oracle.evidence import (
    IMPACT,
    BurstPolicy,
    detection_policy,
    level,
    run_target,
)

SANDBOX = object()  # run_target only hands it to the executor


def orders(count: int) -> NormalizedState:
    return NormalizedState(metrics={"orders.count": count, "response.codes": [201, 409]})


OK = orders(1)  # what one at a time leaves: 1 order from 1 copy


def buyer(user: int) -> HttpRequest:
    return HttpRequest(
        method="POST",
        path="/checkout",
        headers={"Authorization": f"Bearer user-{user}"},
        json_body={"book_id": 7, "qty": 1},
    )


TWO_BUYERS = [buyer(1), buyer(2)]


class FakeExecutor:
    """Serial runs leave OK; burst runs leave the scripted states, in order."""

    def __init__(self, bursts: Iterable[NormalizedState], *, warm_ups: int = 0) -> None:
        self._bursts = list(bursts)
        self._warm_ups = warm_ups
        self.calls: list[tuple[str, list[HttpRequest]]] = []

    def serial(self, sandbox: object, copies: list[HttpRequest]) -> Run:
        assert sandbox is SANDBOX
        self.calls.append(("serial", copies))
        return _run(RunKind.SERIAL, copies, OK)

    def burst(self, sandbox: object, copies: list[HttpRequest]) -> Run:
        assert sandbox is SANDBOX
        self.calls.append(("burst", copies))
        if self._warm_ups:
            self._warm_ups -= 1
            return _run(RunKind.BURST, copies, orders(99))  # a warm-up: ignored
        return _run(RunKind.BURST, copies, self._bursts.pop(0))

    @property
    def kinds(self) -> list[str]:
        return [f"{kind} x{len(copies)}" for kind, copies in self.calls]


def _run(kind: RunKind, copies: list[HttpRequest], state: NormalizedState) -> Run:
    return Run(
        kind=kind,
        n=len(copies),
        statuses=[201] * len(copies),
        state=state,
        started_at=datetime(2026, 11, 4, tzinfo=UTC),
    )


NO_WARM_UP = {"warm_up_rounds": 0}


def test_detection_stops_at_the_second_violation() -> None:
    executor = FakeExecutor([OK, orders(2), OK, orders(2), OK, OK])
    rate, worst, runs = run_target(SANDBOX, executor, TWO_BUYERS, BurstPolicy(**NO_WARM_UP))
    assert rate == Rate(violations=2, bursts=4)
    assert worst == orders(2)
    assert executor.kinds == ["serial x2"] + ["burst x2"] * 4
    assert [r.kind for r in runs] == [RunKind.SERIAL] + [RunKind.BURST] * 4


def test_without_a_stop_every_burst_runs_and_counts() -> None:
    executor = FakeExecutor([orders(2), OK, orders(2), orders(2), OK])
    policy = BurstPolicy(max_bursts=5, stop_at=None, **NO_WARM_UP)
    rate, _, runs = run_target(SANDBOX, executor, TWO_BUYERS, policy)
    assert rate == Rate(violations=3, bursts=5)
    assert len(runs) == 6


def test_a_clean_route_runs_every_burst_and_has_no_worst_state() -> None:
    executor = FakeExecutor([OK] * 10)
    rate, worst, _ = run_target(SANDBOX, executor, TWO_BUYERS, BurstPolicy(**NO_WARM_UP))
    assert rate == Rate(violations=0, bursts=10)
    assert worst is None


def test_the_worst_state_is_the_burst_with_the_biggest_count_difference() -> None:
    executor = FakeExecutor([orders(3), orders(14), orders(5)])
    policy = BurstPolicy(max_bursts=3, stop_at=None, **NO_WARM_UP)
    _, worst, _ = run_target(SANDBOX, executor, TWO_BUYERS, policy)
    assert worst == orders(14)


def test_warm_up_bursts_go_first_through_the_route_and_are_not_counted() -> None:
    """The warm-up opens every worker's database connections (spike/README.md, Finding 5),
    so it sends as many copies as the largest burst, cycling through the given identities."""
    executor = FakeExecutor([orders(2), orders(2)], warm_ups=3)
    policy = BurstPolicy(warm_up_rounds=3, warm_up_copies=20)
    rate, _, runs = run_target(SANDBOX, executor, TWO_BUYERS, policy)
    assert executor.kinds == ["burst x20"] * 3 + ["serial x2", "burst x2", "burst x2"]
    assert executor.calls[0][1] == TWO_BUYERS * 10
    assert rate == Rate(violations=2, bursts=2)
    assert len(runs) == 3


def test_the_impact_policy_is_one_burst_after_its_own_serial_run() -> None:
    twenty = [buyer(u) for u in range(1, 21)]
    executor = FakeExecutor([orders(14)])
    rate, worst, _ = run_target(SANDBOX, executor, twenty, IMPACT)
    assert executor.kinds == ["serial x20", "burst x20"]
    assert rate == Rate(violations=1, bursts=1)
    assert worst == orders(14)


def test_run_target_needs_at_least_one_copy() -> None:
    with pytest.raises(ValueError, match="at least one copy"):
        run_target(SANDBOX, FakeExecutor([]), [], BurstPolicy())


@pytest.mark.parametrize(
    ("rate", "want"),
    [
        (Rate(violations=2, bursts=2), EvidenceLevel.REPRODUCED),
        (Rate(violations=9, bursts=10), EvidenceLevel.REPRODUCED),
        (Rate(violations=1, bursts=10), EvidenceLevel.SUSPECTED),
        (Rate(violations=0, bursts=10), EvidenceLevel.SUSPECTED),
    ],
)
def test_reproduced_needs_at_least_two_violations(rate: Rate, want: EvidenceLevel) -> None:
    assert level(rate) == want


def test_the_default_detection_policy_is_adr_0003() -> None:
    assert detection_policy(ScanSection()) == BurstPolicy(
        max_bursts=10, stop_at=2, warm_up_rounds=3, warm_up_copies=20
    )


def test_bursts_set_in_the_config_runs_every_burst(tmp_path: Path) -> None:
    """`--bursts` or `[scan] bursts` asks for a full rate ("7 of 10"), so no early stop."""
    (tmp_path / "writeskew.toml").write_text("[scan]\nbursts = 6\n")
    policy = detection_policy(load(tmp_path).scan)
    assert (policy.max_bursts, policy.stop_at) == (6, None)
    assert detection_policy(ScanSection(bursts=10)).stop_at is None


def test_the_warm_up_is_as_large_as_the_impact_burst() -> None:
    assert detection_policy(ScanSection(impact_size=30)).warm_up_copies == 30
