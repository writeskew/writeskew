"""PostgresOracle and the guarded normalize() (writeskew.oracle)."""

from __future__ import annotations

import psycopg
import pytest

from writeskew.core.interfaces import Oracle
from writeskew.core.models import Difference, NormalizedState
from writeskew.oracle.normalize import normalize
from writeskew.oracle.postgres import PostgresOracle
from writeskew.sandbox.guard import OutsideSandboxError


def test_normalize_refuses_a_database_outside_the_sandbox() -> None:
    """S1-B-03: lane C connects through the guard. No database is needed: it never connects."""
    with pytest.raises(OutsideSandboxError):
        normalize("postgresql://ws:ws@localhost:5432/app", [201], allowed_hosts={"db"})


def test_the_oracle_reads_the_state_through_the_connection_it_is_given(make_schema, pg_dsn):
    schema = make_schema(
        "CREATE TABLE books (id SERIAL PRIMARY KEY, stock INTEGER NOT NULL);"
        "INSERT INTO books (stock) VALUES (1), (4);"
    )
    oracle = PostgresOracle(lambda: psycopg.connect(pg_dsn), schema=schema)
    state = oracle.normalize(None, [201, 409, 201])  # type: ignore[arg-type]
    assert state.metrics == {"books.count": 2, "books.stock.sum": 5, "response.codes": [201, 409]}


def test_the_oracle_compares_like_compare() -> None:
    oracle = PostgresOracle(lambda: pytest.fail("compare needs no connection"))
    one = NormalizedState(metrics={"orders.count": 1})
    two = NormalizedState(metrics={"orders.count": 2})
    assert oracle.compare(one, two) == [Difference(metric="orders.count", serial=1, burst=2)]
    assert isinstance(oracle, Oracle)
