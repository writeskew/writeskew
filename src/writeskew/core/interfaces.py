"""The seams between lanes, as typing.Protocol classes (contract version 0.1).

The scan pipeline (cli.scan, lane D) only talks to these. Each lane ships one concrete
class or function that satisfies its protocol. Tests for one lane use fakes of the others,
built from tests/fixtures/, so a lane can finish its task before the lane it depends on.

    scan .
      Sandbox.up()                                          B
      Discovery.routes() / dry_run() / targets()            A   (uses Sandbox)
      for each target:
        Sandbox.seed(plan) ; Sandbox.snapshot()             B
        Executor.serial() x2 ; Executor.burst() x bursts    C   (uses Sandbox.restore)
        Oracle.normalize() ; Oracle.compare()               C
        -> Finding                                          C
      Output.terminal() / json() / html() / pytest()        D   (+ E templates)
      Sandbox.down()                                        B
"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol, runtime_checkable

from .models import (
    Difference,
    Finding,
    HttpRequest,
    IdentityMode,
    NormalizedState,
    RequestTrace,
    Route,
    Run,
    ScanReport,
    SeedPlan,
    Target,
)


@runtime_checkable
class Sandbox(Protocol):
    """Lane B. Owns Docker, the database, identities and third-party stubs."""

    base_url: str  # e.g. "http://api:8000" from the driver container
    host_port: tuple[str, int]  # where the burst engine connects
    db_dsn: str  # inside the sandbox network only (guarded, FR-7)
    trace_dir: Path  # where the in-app hook writes SqlEvent JSON lines

    def up(self) -> None: ...
    def down(self) -> None: ...
    def snapshot(self) -> None: ...
    def restore(self) -> None: ...
    def seed(self, plan: SeedPlan) -> None: ...
    def identities(self, n: int, mode: IdentityMode) -> list[dict[str, str]]:
        """n header dicts, one per copy, e.g. {'Authorization': 'Bearer user-3'}."""
        ...

    def stub_calls(self) -> dict[str, int]:
        """Calls recorded by each third-party stub since the last restore."""
        ...


@runtime_checkable
class Discovery(Protocol):
    """Lane A. Finds the routes that read, then write, the same table."""

    def routes(self, sandbox: Sandbox) -> list[Route]: ...
    def dry_run(self, sandbox: Sandbox, routes: list[Route]) -> list[RequestTrace]: ...
    def targets(self, traces: list[RequestTrace], routes: list[Route]) -> list[Target]: ...
    def boundary_plan(self, target: Target, trace: RequestTrace) -> SeedPlan:
        """Which checked values to put at their limit. Shared with lane B (FR-10)."""
        ...


@runtime_checkable
class Executor(Protocol):
    """Lane C. Sends the copies one at a time or together."""

    def serial(self, sandbox: Sandbox, copies: list[HttpRequest]) -> Run: ...
    def burst(self, sandbox: Sandbox, copies: list[HttpRequest]) -> Run: ...


@runtime_checkable
class Oracle(Protocol):
    """Lane C. Turns a database into comparable numbers and compares them."""

    def normalize(self, sandbox: Sandbox, statuses: list[int]) -> NormalizedState: ...
    def compare(self, serial: NormalizedState, burst: NormalizedState) -> list[Difference]: ...


@runtime_checkable
class Output(Protocol):
    """Lane D (+ lane E templates and copy)."""

    def terminal(self, report: ScanReport) -> str: ...
    def json(self, report: ScanReport, path: Path) -> None: ...
    def html(self, report: ScanReport, path: Path) -> None: ...
    def pytest(self, finding: Finding, target: Target, out_dir: Path) -> Path: ...
