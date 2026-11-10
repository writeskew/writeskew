"""Normalization rules that need no database (writeskew.oracle.normalize)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from writeskew.oracle.normalize import (
    Column,
    dupe_counted,
    response_codes,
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
