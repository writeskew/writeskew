"""PostgreSQL fixtures for the oracle tests.

Tests that use `make_schema` skip when WRITESKEW_TEST_PG is not set (CI's `check` job sets
it from its Postgres service). Each test gets its own throwaway schema, dropped afterwards,
so tests never see each other's tables or the database's `public` schema.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Callable, Iterator

import psycopg
import pytest
from psycopg import sql


@pytest.fixture
def pg_dsn() -> str:
    dsn = os.environ.get("WRITESKEW_TEST_PG")
    if not dsn:
        pytest.skip("WRITESKEW_TEST_PG is not set (a PostgreSQL DSN for tests)")
    return dsn


@pytest.fixture
def pg(pg_dsn: str) -> Iterator[psycopg.Connection]:
    with psycopg.connect(pg_dsn, autocommit=True) as conn:
        yield conn


@pytest.fixture
def make_schema(pg: psycopg.Connection) -> Iterator[Callable[[str], str]]:
    """make_schema(ddl) creates a fresh schema, runs `ddl` inside it, returns its name."""
    made: list[str] = []

    def make(ddl: str) -> str:
        name = f"ws_test_{uuid.uuid4().hex[:10]}"
        made.append(name)
        pg.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(name)))
        pg.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(name)))
        pg.execute(ddl.encode())
        pg.execute("RESET search_path")
        return name

    yield make
    for name in made:
        pg.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(name)))
