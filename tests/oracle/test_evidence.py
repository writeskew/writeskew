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
    IdentityMode,
    NormalizedState,
    Rate,
    Run,
    RunKind,
)
from writeskew.oracle.evidence import (
    IMPACT,
    SHRINK,
    BurstPolicy,
    detection_policy,
    format_mode_rates,
    level,
    run_target,
    shrink,
    shrink_sizes,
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
    """Serial runs leave the scripted `serials` in order, then OK; burst runs leave the
    scripted states, in order."""

    def __init__(
        self,
        bursts: Iterable[NormalizedState],
        *,
        warm_ups: int = 0,
        serials: Iterable[NormalizedState] = (),
    ) -> None:
        self._bursts = list(bursts)
        self._serials = list(serials)
        self._warm_ups = warm_ups
        self.calls: list[tuple[str, list[HttpRequest]]] = []

    def serial(self, sandbox: object, copies: list[HttpRequest]) -> Run:
        assert sandbox is SANDBOX
        self.calls.append(("serial", copies))
        return _run(RunKind.SERIAL, copies, self._serials.pop(0) if self._serials else OK)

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
    rate, worst, runs, _ = run_target(SANDBOX, executor, TWO_BUYERS, BurstPolicy(**NO_WARM_UP))
    assert rate == Rate(violations=2, bursts=4)
    assert worst == orders(2)
    assert executor.kinds == ["serial x2"] * 2 + ["burst x2"] * 4
    assert [r.kind for r in runs] == [RunKind.SERIAL] * 2 + [RunKind.BURST] * 4


def test_without_a_stop_every_burst_runs_and_counts() -> None:
    executor = FakeExecutor([orders(2), OK, orders(2), orders(2), OK])
    policy = BurstPolicy(max_bursts=5, stop_at=None, **NO_WARM_UP)
    rate, _, runs, _ = run_target(SANDBOX, executor, TWO_BUYERS, policy)
    assert rate == Rate(violations=3, bursts=5)
    assert len(runs) == 7


def test_a_clean_route_runs_every_burst_and_has_no_worst_state() -> None:
    executor = FakeExecutor([OK] * 10)
    rate, worst, _, _ = run_target(SANDBOX, executor, TWO_BUYERS, BurstPolicy(**NO_WARM_UP))
    assert rate == Rate(violations=0, bursts=10)
    assert worst is None


def test_the_worst_state_is_the_burst_with_the_biggest_count_difference() -> None:
    executor = FakeExecutor([orders(3), orders(14), orders(5)])
    policy = BurstPolicy(max_bursts=3, stop_at=None, **NO_WARM_UP)
    _, worst, _, _ = run_target(SANDBOX, executor, TWO_BUYERS, policy)
    assert worst == orders(14)


def test_warm_up_bursts_go_first_through_the_route_and_are_not_counted() -> None:
    """The warm-up opens every worker's database connections (spike/README.md, Finding 5),
    so it sends as many copies as the largest burst, cycling through the given identities."""
    executor = FakeExecutor([orders(2), orders(2)], warm_ups=3)
    policy = BurstPolicy(warm_up_rounds=3, warm_up_copies=20)
    rate, _, runs, _ = run_target(SANDBOX, executor, TWO_BUYERS, policy)
    assert executor.kinds == ["burst x20"] * 3 + ["serial x2"] * 2 + ["burst x2"] * 2
    assert executor.calls[0][1] == TWO_BUYERS * 10
    assert rate == Rate(violations=2, bursts=2)
    assert len(runs) == 4


def test_the_impact_policy_is_one_burst_after_its_own_serial_run() -> None:
    twenty = [buyer(u) for u in range(1, 21)]
    executor = FakeExecutor([orders(14)])
    rate, worst, _, _ = run_target(SANDBOX, executor, twenty, IMPACT)
    assert executor.kinds == ["serial x20", "burst x20"]
    assert rate == Rate(violations=1, bursts=1)
    assert worst == orders(14)


def test_two_one_at_a_time_runs_that_differ_make_the_route_nondeterministic() -> None:
    """FR-14: a route like `/lottery` changes its own result. No burst is sent, so no
    violation can be counted against it."""
    prize = NormalizedState(metrics={"draws.prize.sum": 10, "response.codes": [201]})
    no_prize = NormalizedState(metrics={"draws.prize.sum": 0, "response.codes": [201]})
    executor = FakeExecutor([orders(2)] * 10, serials=[prize, no_prize])
    result = run_target(SANDBOX, executor, TWO_BUYERS, BurstPolicy(**NO_WARM_UP))
    assert result.nondeterministic
    assert result.rate == Rate(violations=0, bursts=0)
    assert result.worst is None
    assert executor.kinds == ["serial x2"] * 2
    assert [r.state for r in result.runs] == [prize, no_prize]


def test_two_equal_one_at_a_time_runs_are_deterministic() -> None:
    executor = FakeExecutor([OK] * 10)
    result = run_target(SANDBOX, executor, TWO_BUYERS, BurstPolicy(**NO_WARM_UP))
    assert not result.nondeterministic


def test_the_baseline_runs_twice_by_default_but_once_for_the_impact_burst() -> None:
    assert BurstPolicy().baseline_runs == 2
    assert detection_policy(ScanSection()).baseline_runs == 2
    assert IMPACT.baseline_runs == 1


def test_run_target_needs_at_least_one_one_at_a_time_run() -> None:
    with pytest.raises(ValueError, match="at least one one-at-a-time run"):
        run_target(SANDBOX, FakeExecutor([]), TWO_BUYERS, BurstPolicy(baseline_runs=0))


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


def test_detection_policy_can_skip_warm_up() -> None:
    policy = detection_policy(ScanSection(), warm_up=False)
    assert policy.warm_up_rounds == 0
    assert policy.stop_at == 2


def test_format_mode_rates_requires_multiple_modes() -> None:
    assert format_mode_rates([]) == ""
    assert format_mode_rates([(IdentityMode.SAME_USER, Rate(violations=2, bursts=2))]) == ""
    note = format_mode_rates(
        [
            (IdentityMode.SAME_USER, Rate(violations=0, bursts=10)),
            (IdentityMode.MANY_USERS, Rate(violations=2, bursts=2)),
        ]
    )
    assert note == "Rates by identity mode: same-user 0 of 10 bursts, many-users 2 of 2 bursts."


@pytest.mark.parametrize(
    ("n", "expected"),
    [
        (2, []),
        (3, [2]),
        (5, [2, 3]),
        (10, [2, 3, 5]),
        (20, [2, 3, 5, 10]),
        (45, [2, 3, 5, 10, 20, 40]),
    ],
)
def test_shrink_sizes_lists_candidates_strictly_below_n(n: int, expected: list[int]) -> None:
    assert shrink_sizes(n) == expected


def test_shrink_at_n_equals_2_returns_2_without_running_bursts() -> None:
    executor = FakeExecutor([])
    assert shrink(SANDBOX, executor, TWO_BUYERS) == 2
    assert executor.calls == []


def test_shrink_tries_2_3_5_and_stops_at_the_first_that_reproduces() -> None:
    ten_buyers = [buyer(u) for u in range(1, 11)]
    # N = 2 gets only 1 violation across 10 bursts (Suspected, not Reproduced);
    # N = 3 gets 2 violations by burst 3 and stops shrinking before N = 5.
    executor = FakeExecutor([orders(2)] + [OK] * 9 + [orders(2), OK, orders(2)])
    assert shrink(SANDBOX, executor, ten_buyers) == 3
    assert executor.kinds == [
        "serial x2",
        *(["burst x2"] * 10),
        "serial x3",
        *(["burst x3"] * 3),
    ]
    assert "burst x5" not in executor.kinds


def test_shrink_returns_original_n_when_no_smaller_size_reproduces() -> None:
    four_buyers = [buyer(u) for u in range(1, 5)]
    executor = FakeExecutor([OK] * 20)
    assert shrink(SANDBOX, executor, four_buyers) == 4
    assert executor.kinds == (["serial x2"] + ["burst x2"] * 10 + ["serial x3"] + ["burst x3"] * 10)


def test_shrink_needs_at_least_two_copies() -> None:
    for copies in ([], [buyer(1)]):
        with pytest.raises(ValueError, match="at least two copies"):
            shrink(SANDBOX, FakeExecutor([]), copies, SHRINK)
