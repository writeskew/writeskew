"""SocketExecutor: core.interfaces.Executor on the raw-socket engine (FR-12, FR-13).

Every run starts from the snapshot (Sandbox.restore), sends the copies one at a time
(serial.py) or together (burst.py), then reads the database into a NormalizedState with
the `normalize` it was given (the oracle's, so this module stays standard library only).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import UTC, datetime

from writeskew.core.interfaces import Sandbox
from writeskew.core.models import HttpRequest, NormalizedState, Run, RunKind

from .burst import burst
from .serial import serial

Normalize = Callable[[Sandbox, list[int]], NormalizedState]


class SocketExecutor:
    def __init__(
        self,
        normalize: Normalize,
        *,
        settle_ms: int = 100,
        connect_timeout: float = 10.0,
        read_timeout: float = 15.0,
    ) -> None:
        self._normalize = normalize
        self._settle_ms = settle_ms
        self._timeouts = {"connect_timeout": connect_timeout, "read_timeout": read_timeout}

    def serial(self, sandbox: Sandbox, copies: Sequence[HttpRequest]) -> Run:
        sandbox.restore()
        started_at = datetime.now(UTC)
        statuses = serial(sandbox.host_port, copies, **self._timeouts)
        return self._run(RunKind.SERIAL, sandbox, copies, statuses, started_at)

    def burst(self, sandbox: Sandbox, copies: Sequence[HttpRequest]) -> Run:
        sandbox.restore()
        started_at = datetime.now(UTC)
        result = burst(sandbox.host_port, copies, self._settle_ms, **self._timeouts)
        return self._run(
            RunKind.BURST,
            sandbox,
            copies,
            result.statuses,
            started_at,
            release_spread_us=result.release_spread_us,
        )

    def _run(
        self,
        kind: RunKind,
        sandbox: Sandbox,
        copies: Sequence[HttpRequest],
        statuses: list[int],
        started_at: datetime,
        *,
        release_spread_us: float | None = None,
    ) -> Run:
        return Run(
            kind=kind,
            n=len(copies),
            statuses=statuses,
            state=self._normalize(sandbox, statuses),
            release_spread_us=release_spread_us,
            started_at=started_at,
        )
