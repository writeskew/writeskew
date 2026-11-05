"""The one-line headline of a finding (S1-D-01). Lane E will improve the words.

    books.stock = 1, 20 requests at once. One at a time: 1 row in orders. At once: 14 rows.

The words are generic on purpose: writeskew does not know that books are "copies" or that
requests are "buyers". Keep every headline rule in this one function.
"""

from __future__ import annotations

from writeskew.core.models import Boundary, Difference


def headline(boundaries: list[Boundary], n: int, differences: list[Difference]) -> str:
    """The boundary, the burst size, and the difference that shows the bug best."""
    limits = [f"{b.table}.{col} = {value}" for b in boundaries for col, value in b.set.items()]
    start = ", ".join([*limits, f"{n} requests at once."])
    return f"{start} {_biggest(differences)}"


def _biggest(differences: list[Difference]) -> str:
    """Row counts first (they show limit overruns), then other numbers, then status codes."""
    numeric = [d for d in differences if not isinstance(d.serial, list | type(None))]
    counts = [d for d in numeric if d.metric.endswith(".count")]
    if counts or numeric:
        d = max(counts or numeric, key=lambda d: abs(_number(d.burst) - _number(d.serial)))
        if d in counts:
            table = d.metric.removesuffix(".count")
            return f"One at a time: {_rows(d.serial)} in {table}. At once: {_rows(d.burst)}."
        return f"One at a time: {d.metric} = {d.serial}. At once: {d.burst}."
    if differences:
        d = differences[0]
        return f"One at a time: status codes {_codes(d.serial)}. At once: {_codes(d.burst)}."
    return "No difference."


def _number(value: int | float | list[int]) -> float:
    return float(value) if not isinstance(value, list) else 0.0


def _rows(value: int | float | list[int]) -> str:
    return f"{value} row" if value == 1 else f"{value} rows"


def _codes(value: int | float | list[int]) -> str:
    return ", ".join(str(v) for v in value) if isinstance(value, list) else str(value)
