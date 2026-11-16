"""PostgresOracle: core.interfaces.Oracle for a PostgreSQL sandbox database (FR-16).

It reads the database through the connection factory it is given: in the driver
container that is DriverSandbox.connect, which goes through the sandbox guard (S1-B-03).
"""

from __future__ import annotations

from collections.abc import Callable

import psycopg

from writeskew.core.interfaces import Sandbox
from writeskew.core.models import Difference, NormalizedState

from .compare import compare
from .normalize import read_state


class PostgresOracle:
    def __init__(
        self, connect: Callable[[], psycopg.Connection], *, schema: str = "public"
    ) -> None:
        self._connect = connect
        self._schema = schema

    def normalize(self, sandbox: Sandbox, statuses: list[int]) -> NormalizedState:
        """The state after a run, read in one read-only snapshot of the database."""
        with self._connect() as conn:
            conn.read_only = True
            conn.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
            return read_state(conn, statuses, schema=self._schema, stub_calls=sandbox)

    def compare(self, serial: NormalizedState, burst: NormalizedState) -> list[Difference]:
        return compare(serial, burst)
