"""Normalization rules that need no database (writeskew.oracle.normalize)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from writeskew.core.models import Difference
from writeskew.oracle.compare import compare
from writeskew.oracle.normalize import (
    Column,
    dupe_counted,
    read_state,
    response_codes,
    stub_metrics,
    summable,
    to_number,
)

SERIAL_DEFAULT = "nextval('orders_id_seq'::regclass)"


def col(
    type_name: str,
    *,
    is_key: bool = False,
    is_identity: bool = False,
    default: str | None = None,
    is_unique: bool = False,
) -> Column:
    return Column("orders", "c", type_name, is_key, is_identity, default, is_unique)


@pytest.mark.parametrize(
    ("column", "want"),
    [
        pytest.param(col("int4"), True, id="integer"),
        pytest.param(col("int2"), True, id="smallint"),
        pytest.param(col("int8"), True, id="bigint"),
        pytest.param(col("numeric"), True, id="numeric"),
        pytest.param(col("float4"), True, id="real"),
        pytest.param(col("float8"), True, id="double precision"),
        pytest.param(col("int4", default="0"), True, id="a plain default is fine"),
        pytest.param(col("int4", is_key=True, default=SERIAL_DEFAULT), False, id="serial pk"),
        pytest.param(col("int4", is_key=True), False, id="foreign key"),
        pytest.param(col("int8", is_identity=True), False, id="identity, not a key"),
        pytest.param(col("int4", default=SERIAL_DEFAULT), False, id="serial, not a key"),
        pytest.param(col("timestamp"), False, id="timestamp"),
        pytest.param(col("timestamptz"), False, id="timestamptz"),
        pytest.param(col("varchar"), False, id="text"),
        pytest.param(col("bool"), False, id="boolean"),
        pytest.param(col("uuid"), False, id="uuid"),
    ],
)
def test_only_numeric_columns_that_are_not_keys_or_generated_ids_are_summed(
    column: Column, want: bool
) -> None:
    assert summable(column) is want


@pytest.mark.parametrize(
    ("column", "want"),
    [
        pytest.param(col("text"), True, id="text"),
        pytest.param(col("varchar"), True, id="varchar"),
        pytest.param(col("bpchar"), True, id="char(n)"),
        pytest.param(col("citext"), True, id="citext"),
        pytest.param(col("varchar", is_unique=True), False, id="unique"),
        pytest.param(col("varchar", is_key=True), False, id="text key"),
        pytest.param(col("int4"), False, id="integer, until lane A's catalog"),
        pytest.param(col("timestamp"), False, id="timestamp"),
        pytest.param(col("uuid"), False, id="uuid"),
        pytest.param(col("bool"), False, id="boolean"),
    ],
)
def test_duplicates_are_counted_in_text_columns_without_a_key_or_unique_rule(
    column: Column, want: bool
) -> None:
    assert dupe_counted(column) is want


def test_response_codes_are_a_sorted_set() -> None:
    assert response_codes([409, 201, 409, 0, 201]) == [0, 201, 409]
    assert response_codes([]) == []


def test_whole_sums_become_int_and_fractional_sums_float() -> None:
    whole = to_number(Decimal("59900"))
    assert whole == 59900 and isinstance(whole, int)
    assert to_number(Decimal("15.50")) == 15.5
    assert to_number(Decimal("Infinity")) == float("inf")


def test_stub_metrics_adds_calls_per_service_including_zero_when_no_stub_was_called() -> None:
    assert stub_metrics({"payments": 0, "email": 0}) == {
        "stub.email.calls": 0,
        "stub.payments.calls": 0,
    }
    assert stub_metrics({"stripe": 1, "razorpay": 0, "sendgrid": 0, "twilio": 0}) == {
        "stub.email.calls": 0,
        "stub.payments.calls": 1,
        "stub.sms.calls": 0,
    }
    assert stub_metrics({}) == {}
    assert stub_metrics(None) == {}

    class UnimplementedSandbox:
        def stub_calls(self) -> dict[str, int]:
            raise NotImplementedError

    assert stub_metrics(UnimplementedSandbox()) == {}  # type: ignore[arg-type]


def test_fake_sandbox_serial_one_call_burst_two_calls_gives_difference_on_stub_payments_calls() -> (
    None
):
    class FakeCatalogConn:
        def execute(self, *_args: object) -> list[object]:
            return []

    class FakeStubSandbox:
        def __init__(self, scripted: list[dict[str, int]]) -> None:
            self._scripted = list(scripted)

        def stub_calls(self) -> dict[str, int]:
            return self._scripted.pop(0)

    sandbox = FakeStubSandbox(
        [
            {"payments": 1, "email": 0},
            {"payments": 2, "email": 0},
        ]
    )
    conn = FakeCatalogConn()
    serial = read_state(conn, [201], stub_calls=sandbox)  # type: ignore[arg-type]
    burst = read_state(conn, [201, 201], stub_calls=sandbox)  # type: ignore[arg-type]
    assert serial.metrics["stub.email.calls"] == 0
    assert burst.metrics["stub.email.calls"] == 0
    assert compare(serial, burst) == [
        Difference(metric="stub.payments.calls", serial=1, burst=2),
    ]
