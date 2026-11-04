"""writeskew command line (lane D). Each command names the task that builds it.

A command that is not built yet exits with code 3 and says which task builds it, so a
teammate (or their agent) never mistakes a stub for a broken feature.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import typer
from pydantic import BaseModel, ValidationError

from writeskew import __version__
from writeskew.core.config import Config, ScanSection, load
from writeskew.core.models import AppInfo, ScanReport
from writeskew.pipeline import app_info

if TYPE_CHECKING:
    from writeskew.sandbox import DockerSandbox

# `writeskew scan` runs in two halves (S1-D-01). The host half starts and stops the sandbox;
# the inner half (`writeskew _inner`) runs in the driver container, where the app and its
# database answer. They meet in <app>/.writeskew/, which the driver sees at /writeskew/out:
SCAN_INPUT = "scan-input.json"  # host -> driver: the config and the app's name
FINDINGS_FILE = "writeskew-findings.json"  # driver -> host: the ScanReport (S1-D-02 renders it)


class ScanInput(BaseModel):
    config: Config
    app: AppInfo


class InnerScanError(RuntimeError):
    """The inner half of the scan failed. Its exit code and message come with it."""

    def __init__(self, exit_code: int, message: str) -> None:
        super().__init__(message or f"the scan in the driver container exited with {exit_code}")
        self.exit_code = exit_code


app = typer.Typer(
    name="writeskew",
    help=(
        "Your tests send one request at a time. "
        "writeskew sends them together and shows what breaks."
    ),
    no_args_is_help=True,
    add_completion=False,
)

NOT_BUILT = 3


def _todo(command: str, task: str) -> None:
    typer.secho(
        f"writeskew {command}: not built yet. Built by task {task} (see scrum/CALENDAR.md).",
        fg=typer.colors.YELLOW,
        err=True,
    )
    raise typer.Exit(NOT_BUILT)


@app.callback(invoke_without_command=True)
def _main(
    version: bool = typer.Option(False, "--version", help="Print the version and exit."),
) -> None:
    if version:
        typer.echo(f"writeskew {__version__}")
        raise typer.Exit()


@app.command()
def init(path: Path = typer.Argument(Path("."), help="App repo root")) -> None:
    """Detect the stack and write writeskew.toml (overrides only)."""
    _todo("init", "S4-D-04")


@app.command()
def scan(
    path: Path = typer.Argument(Path("."), help="App repo root (has docker-compose.yml)"),
    route: list[str] = typer.Option([], "--route", help="Only this route, e.g. 'POST /checkout'"),
    changed: bool = typer.Option(False, "--changed", help="Only routes changed in this branch"),
    burst_size: int | None = typer.Option(None, "--n", help="Copies per burst"),
    bursts: int | None = typer.Option(None, "--bursts", help="Bursts per target"),
) -> None:
    """Find, prove and report race bugs."""
    if route:
        _todo("scan --route", "S3-C-02")
    if changed:
        _todo("scan --changed", "S4-A-90")
    app_dir = path.resolve()
    try:
        config = with_overrides(load(app_dir), burst_size=burst_size, bursts=bursts)
    except ValidationError as err:
        typer.secho(f"writeskew scan: {err}", fg="red", err=True)
        raise typer.Exit(2) from None
    if not (app_dir / config.app.compose).exists():
        typer.secho(f"writeskew scan: no {config.app.compose} in {app_dir}", fg="red", err=True)
        raise typer.Exit(2)

    from writeskew.sandbox import DockerSandbox

    try:
        report = scan_on_host(app_dir, config, DockerSandbox(app_dir, config))
    except InnerScanError as err:
        typer.secho(f"writeskew scan: {err}", fg="red", err=True)
        raise typer.Exit(err.exit_code) from None
    # S1-D-02 replaces this line with the PRD's terminal summary.
    typer.echo(
        f"{report.app.name}: {len(report.findings)} finding(s), {len(report.passed)} passed. "
        f"Report: {app_dir / '.writeskew' / FINDINGS_FILE}"
    )
    raise typer.Exit(report.exit_code)


def with_overrides(config: Config, *, burst_size: int | None, bursts: int | None) -> Config:
    """`--n` and `--bursts` over writeskew.toml. A set `bursts` means "run all of them"."""
    given = {"burst_size": burst_size, "bursts": bursts}
    changes = {k: v for k, v in given.items() if v is not None}
    if not changes:
        return config
    scan_section = ScanSection.model_validate(
        {**config.scan.model_dump(exclude_unset=True), **changes}
    )
    return config.model_copy(update={"scan": scan_section})


def scan_on_host(app_dir: Path, config: Config, sandbox: DockerSandbox) -> ScanReport:
    """The host half: up, hand off, run `writeskew _inner` in the driver, read, always down."""
    from writeskew.sandbox.driver import write_handoff

    findings = sandbox.out_dir / FINDINGS_FILE
    try:
        sandbox.up()
        write_handoff(sandbox)
        handed = ScanInput(config=config, app=app_info(app_dir))
        # Only the fields that were set: in the driver, an unset `bursts` must stay unset,
        # or detection would run every burst instead of stopping (ADR-0003).
        text = handed.model_dump_json(indent=2, exclude_unset=True)
        (sandbox.out_dir / SCAN_INPUT).write_text(text + "\n")
        findings.unlink(missing_ok=True)  # never read an older scan's report as this one's
        proc = sandbox.exec_in_driver(["writeskew", "_inner"], check=False)
        if proc.returncode != 0:
            raise InnerScanError(proc.returncode, (proc.stderr or proc.stdout or "").strip())
        return ScanReport.model_validate_json(findings.read_text(encoding="utf-8"))
    finally:
        sandbox.down()


@app.command("_inner", hidden=True)
def inner(
    out: Path = typer.Option(Path("/writeskew/out"), "--out", help="The mounted .writeskew/"),
) -> None:
    """The inner half of `scan`. Runs in the driver container (S1-D-01)."""
    try:
        from writeskew.discovery import SqlDiscovery  # type: ignore[attr-defined]
    except ImportError:
        _todo("scan (discovery: SqlDiscovery)", "S1-A-04")

    from writeskew.execution.executor import SocketExecutor
    from writeskew.oracle.postgres import PostgresOracle
    from writeskew.pipeline import scan_inside
    from writeskew.sandbox.driver import DriverSandbox

    handed = ScanInput.model_validate_json((out / SCAN_INPUT).read_text(encoding="utf-8"))
    with DriverSandbox.from_handoff(out) as sandbox:
        oracle = PostgresOracle(sandbox.connect)
        report = scan_inside(
            sandbox,
            handed.config,
            SqlDiscovery(),
            SocketExecutor(oracle.normalize),
            oracle,
            app=handed.app,
        )
    (out / FINDINGS_FILE).write_text(report.model_dump_json(indent=2) + "\n", encoding="utf-8")


@app.command()
def show(finding_id: str = typer.Argument(..., help="e.g. WS-001")) -> None:
    """Timeline, code and difference for one finding."""
    _todo("show", "S2-D-01")


@app.command()
def verify(finding_id: str = typer.Argument(..., help="e.g. WS-001")) -> None:
    """Rerun the burst after a fix. 0 violations in 50 bursts = Fix verified."""
    _todo("verify", "S4-C-01")


@app.command()
def report(open_: bool = typer.Option(False, "--open", help="Open in the browser")) -> None:
    """Write or open the single-file HTML report."""
    _todo("report", "S2-D-01")


@app.command()
def doctor(path: Path = typer.Argument(Path("."), help="App repo root")) -> None:
    """Check Docker, the egress block and the server's real concurrency."""
    _todo("doctor", "S1-B-05")


@app.command()
def mcp() -> None:
    """Start the MCP server for AI coding agents (stdio)."""
    _todo("mcp", "S4-D-01")
