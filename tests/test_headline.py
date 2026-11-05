"""The one-line headline of a finding (writeskew.output.headline). Lane E improves the words."""

from __future__ import annotations

from writeskew.core.models import Boundary, Difference
from writeskew.output.headline import headline

LAST_COPY = [Boundary(table="books", where={"id": 7}, set={"stock": 1})]
OVERSELL = [
    Difference(metric="orders.count", serial=1, burst=14),
    Difference(metric="orders.qty.sum", serial=1, burst=14),
    Difference(metric="orders.total_paise.sum", serial=59900, burst=838600),
]


def test_the_boundary_the_burst_size_and_the_biggest_count_difference() -> None:
    assert headline(LAST_COPY, 20, OVERSELL) == (
        "books.stock = 1, 20 requests at once. One at a time: 1 row in orders. At once: 14 rows."
    )


def test_the_biggest_count_difference_wins() -> None:
    differences = [
        Difference(metric="refunds.count", serial=0, burst=1),
        Difference(metric="orders.count", serial=1, burst=3),
    ]
    assert headline([], 5, differences) == (
        "5 requests at once. One at a time: 1 row in orders. At once: 3 rows."
    )


def test_without_a_count_difference_the_biggest_numeric_difference() -> None:
    lost_update = [
        Difference(metric="accounts.balance.sum", serial=300, burst=200),
        Difference(metric="accounts.version.sum", serial=3, burst=2),
    ]
    assert headline([], 2, lost_update) == (
        "2 requests at once. One at a time: accounts.balance.sum = 300. At once: 200."
    )


def test_only_status_codes_differ() -> None:
    codes = [Difference(metric="response.codes", serial=[201, 409], burst=[201, 500])]
    assert headline([], 2, codes) == (
        "2 requests at once. One at a time: status codes 201, 409. At once: 201, 500."
    )


def test_several_boundaries_are_all_named() -> None:
    two = [
        Boundary(table="coupons", where={"id": 1}, set={"uses_left": 1}),
        Boundary(table="users", where={"id": 3}, set={"credit": 0, "tier": 1}),
    ]
    assert headline(two, 2, OVERSELL[:1]) == (
        "coupons.uses_left = 1, users.credit = 0, users.tier = 1, 2 requests at once. "
        "One at a time: 1 row in orders. At once: 14 rows."
    )


def test_one_row_is_singular() -> None:
    one = [Difference(metric="orders.count", serial=0, burst=1)]
    assert headline([], 2, one) == (
        "2 requests at once. One at a time: 0 rows in orders. At once: 1 row."
    )
