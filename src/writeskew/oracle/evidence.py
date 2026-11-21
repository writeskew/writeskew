"""Repeat the burst until the evidence is in, then name the evidence level (FR-18, ADR-0003).

For one target and one identity mode:

1. Warm up: a few throwaway bursts through the route under test, as large as the largest
   burst, so every server worker has opened its database connections. On a cold app a
   request that has to open one reads late and the burst misses (spike/README.md, Finding 5).
2. The copies sent one at a time, twice from the same snapshot: the baseline (FR-14). If
   the two one-at-a-time states differ, the route changes its result by itself (a random
   prize, a clock): it is nondeterministic, and no burst is sent, because a difference
   there would prove nothing.
3. Bursts of the same copies. A burst whose state differs from the baseline is a violation.
   Detection stops at the 2nd violation, which is enough for Reproduced, unless the user set
   the number of bursts and so asked for the full rate ("7 of 10").

The executor restores the sandbox before every run (core/interfaces.py), so the warm-up and
each burst start from the same data. Warm-up runs are not counted and not returned.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import NamedTuple

from writeskew.core.config import ScanSection
from writeskew.core.interfaces import Executor, Sandbox
from writeskew.core.models import (
    Difference,
    EvidenceLevel,
    HttpRequest,
    IdentityMode,
    NormalizedState,
    Rate,
    Run,
)

from .compare import compare

REPRODUCED_AT = 2  # violations; PRD "Evidence levels"


@dataclass(frozen=True)
class BurstPolicy:
    max_bursts: int = 10
    stop_at: int | None = REPRODUCED_AT  # stop after this many violations; None runs all
    warm_up_rounds: int = 3
    warm_up_copies: int = 20
    baseline_runs: int = 2  # one-at-a-time runs; 2 or more checks for nondeterminism (FR-14)


# The one large burst for the headline ("14 orders from 1 copy"), after detection warmed up
# and checked the route for nondeterminism.
IMPACT = BurstPolicy(max_bursts=1, stop_at=None, warm_up_rounds=0, baseline_runs=1)

SHRINK_SIZES: tuple[int, ...] = (2, 3, 5, 10)

# Shrink candidates under N (FR-19, S3-C-90): 10 bursts each, stop at the 2nd violation,
# no warm-up and one baseline run (detection already warmed up and proved determinism).
SHRINK = BurstPolicy(
    max_bursts=10,
    stop_at=REPRODUCED_AT,
    warm_up_rounds=0,
    baseline_runs=1,
)


class TargetResult(NamedTuple):
    rate: Rate
    worst: NormalizedState | None  # the burst state furthest from the baseline, if any
    runs: list[Run]  # the serial runs, then every counted burst
    nondeterministic: bool = False  # the serial runs differed, so no burst was sent


def detection_policy(scan: ScanSection, *, warm_up: bool = True) -> BurstPolicy:
    """The ADR-0003 detection policy for a `[scan]` section."""
    full_rate = "bursts" in scan.model_fields_set
    return BurstPolicy(
        max_bursts=scan.bursts,
        stop_at=None if full_rate else REPRODUCED_AT,
        warm_up_rounds=3 if warm_up else 0,
        warm_up_copies=scan.impact_size,
    )


def format_mode_rates(rates: Sequence[tuple[IdentityMode, Rate]]) -> str:
    """Per-mode detection rates note when more than one identity mode was tried (S3-C-02)."""
    if len(rates) < 2:
        return ""
    parts = ", ".join(f"{mode.value} {rate}" for mode, rate in rates)
    return f"Rates by identity mode: {parts}."


def run_target(
    sandbox: Sandbox,
    executor: Executor,
    copies: Sequence[HttpRequest],
    policy: BurstPolicy,
) -> TargetResult:
    """Warm up, run the copies one at a time (twice, by default), then burst them until the
    policy stops. If the one-at-a-time runs disagree, stop there: nondeterministic."""
    if not copies:
        raise ValueError("run_target needs at least one copy")
    if policy.baseline_runs < 1:
        raise ValueError("run_target needs at least one one-at-a-time run")
    warm = _cycle(copies, max(policy.warm_up_copies, len(copies)))
    for _ in range(policy.warm_up_rounds):
        executor.burst(sandbox, warm)

    runs = [executor.serial(sandbox, list(copies)) for _ in range(policy.baseline_runs)]
    serial = runs[0]
    if any(compare(serial.state, other.state) for other in runs[1:]):
        return TargetResult(Rate(violations=0, bursts=0), None, runs, nondeterministic=True)

    violations = 0
    worst: NormalizedState | None = None
    worst_score: tuple[float, int] | None = None
    for burst_idx in range(1, policy.max_bursts + 1):
        tagged_copies = [
            copy.model_copy(
                update={
                    "headers": {
                        **copy.headers,
                        "X-Writeskew-Request": f"b{burst_idx}-c{copy_idx}",
                    }
                }
            )
            for copy_idx, copy in enumerate(copies)
        ]
        run = executor.burst(sandbox, tagged_copies)
        runs.append(run)
        differences = compare(serial.state, run.state)
        if not differences:
            continue
        violations += 1
        score = _score(differences)
        if worst_score is None or score > worst_score:
            worst, worst_score = run.state, score
        if policy.stop_at is not None and violations >= policy.stop_at:
            break
    bursts = len(runs) - policy.baseline_runs
    return TargetResult(Rate(violations=violations, bursts=bursts), worst, runs)


def level(rate: Rate) -> EvidenceLevel:
    """Reproduced from the 2nd violation on. Fewer stays Suspected (never fails a build)."""
    if rate.violations >= REPRODUCED_AT:
        return EvidenceLevel.REPRODUCED
    return EvidenceLevel.SUSPECTED


def shrink_sizes(n: int) -> list[int]:
    """Candidate burst sizes (2, 3, 5, 10, 20, ...) strictly smaller than `n` (FR-19)."""
    if n <= 2:
        return []
    sizes = [s for s in SHRINK_SIZES if s < n]
    step = 20
    while step < n:
        sizes.append(step)
        step *= 2
    return sizes


def shrink(
    sandbox: Sandbox,
    executor: Executor,
    copies: Sequence[HttpRequest],
    policy: BurstPolicy = SHRINK,
) -> int:
    """Find the smallest N (from 2 up to `len(copies)`) that still reproduces in at least
    2 bursts (FR-19, S3-C-90). When `len(copies)` is already 2, returns 2 with no runs."""
    n = len(copies)
    if n < 2:
        raise ValueError("shrink needs at least two copies")
    for candidate in shrink_sizes(n):
        result = run_target(sandbox, executor, copies[:candidate], policy)
        if level(result.rate) is EvidenceLevel.REPRODUCED:
            return candidate
    return n


def _score(differences: list[Difference]) -> tuple[float, int]:
    """Bigger is worse: total change in row counts, then the number of changed metrics."""
    rows = sum(
        abs(d.burst - d.serial)
        for d in differences
        if d.metric.endswith(".count")
        and not isinstance(d.serial, list)
        and not isinstance(d.burst, list)
    )
    return rows, len(differences)


def _cycle(copies: Sequence[HttpRequest], n: int) -> list[HttpRequest]:
    return [copies[i % len(copies)] for i in range(n)]
