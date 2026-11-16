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


def test_the_oracle_includes_stub_calls_from_a_fake_sandbox() -> None:
    class FakeConn:
        read_only: bool = False
        isolation_level: object = None

        def __enter__(self) -> FakeConn:
            return self

        def __exit__(self, *_args: object) -> None:
            return None

        def execute(self, *_args: object) -> list[object]:
            return []

    class FakeStubSandbox:
        def __init__(self) -> None:
            self._calls = [{"payments": 1}, {"payments": 2}]

        def stub_calls(self) -> dict[str, int]:
            return self._calls.pop(0)

    sandbox = FakeStubSandbox()
    oracle = PostgresOracle(FakeConn)  # type: ignore[arg-type]
    serial = oracle.normalize(sandbox, [201])  # type: ignore[arg-type]
    burst = oracle.normalize(sandbox, [201, 201])  # type: ignore[arg-type]
    assert oracle.compare(serial, burst) == [
        Difference(metric="stub.payments.calls", serial=1, burst=2),
    ]


def test_the_oracle_reads_database_state_and_stub_calls_together(make_schema, pg_dsn) -> None:
    class FakeStubSandbox:
        def stub_calls(self) -> dict[str, int]:
            return {"payments": 1, "email": 0}

    schema = make_schema(
        "CREATE TABLE payments (id SERIAL PRIMARY KEY, amount INTEGER NOT NULL);"
        "INSERT INTO payments (amount) VALUES (500);"
    )
    oracle = PostgresOracle(lambda: psycopg.connect(pg_dsn), schema=schema)
    state = oracle.normalize(FakeStubSandbox(), [201])  # type: ignore[arg-type]
    assert state.metrics == {
        "payments.count": 1,
        "payments.amount.sum": 500,
        "response.codes": [201],
        "stub.email.calls": 0,
        "stub.payments.calls": 1,
    }
