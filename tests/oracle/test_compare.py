"""Serial-equivalence compare (writeskew.oracle.compare)."""

from __future__ import annotations

from writeskew.core.models import Difference, NormalizedState
from writeskew.oracle.compare import compare


def state(**metrics: int | float | list[int]) -> NormalizedState:
    """NormalizedState from keyword metrics; `__` stands for `.` (orders__count)."""
    return NormalizedState(metrics={k.replace("__", "."): v for k, v in metrics.items()})


SERIAL = state(
    orders__count=1,
    orders__qty__sum=1,
    books__stock__sum=17,
    response__codes=[201, 409],
)


def test_the_same_state_has_no_differences() -> None:
    assert compare(SERIAL, SERIAL.model_copy(deep=True)) == []


def test_every_changed_metric_is_a_difference_in_the_serial_order() -> None:
    """The bookshop oversell: stock is the same either way; only the orders show it."""
    burst = state(
        orders__count=14,
        orders__qty__sum=14,
        books__stock__sum=17,
        response__codes=[201, 409],
    )
    assert compare(SERIAL, burst) == [
        Difference(metric="orders.count", serial=1, burst=14),
        Difference(metric="orders.qty.sum", serial=1, burst=14),
    ]


def test_list_valued_metrics_compare_as_whole_lists() -> None:
    only_created = state(
        orders__count=1, orders__qty__sum=1, books__stock__sum=17, response__codes=[201]
    )
    assert compare(SERIAL, only_created) == [
        Difference(metric="response.codes", serial=[201, 409], burst=[201]),
    ]


def test_a_new_status_code_is_a_difference() -> None:
    with_errors = state(
        orders__count=1,
        orders__qty__sum=1,
        books__stock__sum=17,
        response__codes=[201, 409, 500],
    )
    assert compare(SERIAL, with_errors) == [
        Difference(metric="response.codes", serial=[201, 409], burst=[201, 409, 500]),
    ]


def test_a_metric_missing_on_one_side_compares_as_empty() -> None:
    """A table only one run has counts as 0 rows (or no codes) in the other run."""
    burst = state(
        orders__count=1,
        orders__qty__sum=1,
        books__stock__sum=17,
        refunds__count=2,
    )
    assert compare(SERIAL, burst) == [
        Difference(metric="response.codes", serial=[201, 409], burst=[]),
        Difference(metric="refunds.count", serial=0, burst=2),
    ]


def test_a_missing_metric_that_would_be_empty_anyway_is_not_a_difference() -> None:
    assert compare(state(coupons__count=0, response__codes=[]), state()) == []


def test_an_int_and_an_equal_float_are_the_same_value() -> None:
    assert compare(state(orders__total__sum=15), state(orders__total__sum=15.0)) == []
