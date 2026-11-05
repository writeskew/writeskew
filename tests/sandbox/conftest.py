"""PostgreSQL fixtures for the sandbox tests.

Snapshot and restore work on the `public` schema of a whole database, so each test gets
its own throwaway database (created and dropped here). Tests that use these fixtures skip
when WRITESKEW_TEST_PG is not set; CI's `check` job sets it from its Postgres service.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo


@pytest.fixture
def fresh_db_dsn() -> Iterator[str]:
    admin_dsn = os.environ.get("WRITESKEW_TEST_PG")
    if not admin_dsn:
        pytest.skip("WRITESKEW_TEST_PG is not set (a PostgreSQL DSN for tests)")
    name = f"ws_test_{uuid.uuid4().hex[:10]}"
    with psycopg.connect(admin_dsn, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    yield make_conninfo(admin_dsn, dbname=name)
    with psycopg.connect(admin_dsn, autocommit=True) as admin:
        admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


@pytest.fixture
def db(fresh_db_dsn: str) -> Iterator[psycopg.Connection]:
    """An autocommit connection to a fresh, empty database."""
    with psycopg.connect(fresh_db_dsn, autocommit=True) as conn:
        yield conn
