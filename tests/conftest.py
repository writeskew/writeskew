"""Shared test fixtures.

`pg_dsn`: a PostgreSQL DSN for tests that need a real database. CI sets WRITESKEW_TEST_PG
(a Postgres service in the `check` job). Locally, set it yourself or the tests skip.
Tests that use it must clean up after themselves (create their own schema).
"""

from __future__ import annotations

import os

import pytest


@pytest.fixture
def pg_dsn() -> str:
    dsn = os.environ.get("WRITESKEW_TEST_PG")
    if not dsn:
        pytest.skip("WRITESKEW_TEST_PG is not set (PostgreSQL tests skipped)")
    return dsn
