"""Serial-equivalence compare: where a burst left the database differently (FR-16).

A correct app ends a burst in a state that some one-at-a-time order could also reach. With
identical copies every one-at-a-time order gives the same metrics, so any metric that differs
from the serial run is a violation.
"""

from __future__ import annotations

from writeskew.core.models import Difference, NormalizedState

Value = int | float | list[int]


def compare(serial: NormalizedState, burst: NormalizedState) -> list[Difference]:
    """Every metric whose value differs, over the metrics of both states.

    A metric that only one state has compares as empty on the other side: 0 rows, a sum of
    0, or no status codes. The order is the serial state's metrics, then the burst's others.
    """
    names = [*serial.metrics, *(m for m in burst.metrics if m not in serial.metrics)]
    differences = []
    for name in names:
        before, after = _pair(serial.metrics.get(name), burst.metrics.get(name))
        if before != after:
            differences.append(Difference(metric=name, serial=before, burst=after))
    return differences


def _pair(serial: Value | None, burst: Value | None) -> tuple[Value, Value]:
    present = serial if serial is not None else burst
    empty: Value = [] if isinstance(present, list) else 0
    return (empty if serial is None else serial), (empty if burst is None else burst)
