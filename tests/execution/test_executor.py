"""SocketExecutor (writeskew.execution.executor): restore, send, normalize -> Run."""

from __future__ import annotations

from pathlib import Path

from writeskew.core.interfaces import Executor
from writeskew.core.models import HttpRequest, NormalizedState, RunKind
from writeskew.execution.executor import SocketExecutor


class RecordingSandbox:
    """A sandbox whose restore() notes how many requests the server had seen by then."""

    base_url = "http://api:8000"
    db_dsn = "postgresql://u:p@db:5432/app"
    trace_dir = Path("/writeskew/out/trace")

    def __init__(self, server) -> None:
        self.server = server
        self.host_port = server.host_port
        self.requests_seen_at_restore: list[int] = []

    def restore(self) -> None:
        self.requests_seen_at_restore.append(len(self.server.stats()["requests"]))


def copies(n: int) -> list[HttpRequest]:
    return [HttpRequest(method="POST", path="/status/201", json_body={"i": i}) for i in range(n)]


def normalized(sandbox: RecordingSandbox, statuses: list[int]) -> NormalizedState:
    return NormalizedState(metrics={"response.codes": sorted(set(statuses)), "seen": len(statuses)})


def test_a_burst_run_restores_first_then_sends_then_normalizes(http_server) -> None:
    sandbox = RecordingSandbox(http_server)
    run = SocketExecutor(normalized).burst(sandbox, copies(3))
    assert sandbox.requests_seen_at_restore == [0]  # restored before anything was sent
    assert (run.kind, run.n, run.statuses) == (RunKind.BURST, 3, [201, 201, 201])
    assert run.state.metrics == {"response.codes": [201], "seen": 3}
    assert run.release_spread_us is not None and run.release_spread_us >= 0
    assert len(http_server.stats()["requests"]) == 3


def test_a_serial_run_restores_first_and_has_no_release_spread(http_server) -> None:
    sandbox = RecordingSandbox(http_server)
    run = SocketExecutor(normalized).serial(sandbox, copies(2))
    assert sandbox.requests_seen_at_restore == [0]
    assert (run.kind, run.n, run.statuses, run.release_spread_us) == (
        RunKind.SERIAL,
        2,
        [201, 201],
        None,
    )


def test_it_is_an_executor() -> None:
    assert isinstance(SocketExecutor(normalized), Executor)
