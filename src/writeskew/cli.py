"""writeskew command line (lane D). Each command names the task that builds it.

A command that is not built yet exits with code 3 and says which task builds it, so a
teammate (or their agent) never mistakes a stub for a broken feature.
"""

from __future__ import annotations

import os
import sys
import tomllib
import webbrowser
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING, NoReturn

import typer
from pydantic import BaseModel

from writeskew import __version__
from writeskew.core.config import CONFIG_FILE, Config, ScanSection, load
from writeskew.core.models import AppInfo, ScanReport
from writeskew.output import html_report, json_report
from writeskew.output.json_report import FINDINGS_FILE
from writeskew.output.terminal import render, render_finding, use_color
from writeskew.pipeline import app_info, check_config

if TYPE_CHECKING:
    from writeskew.sandbox import DockerSandbox

# `writeskew scan` runs in two halves (S1-D-01). The host half starts and stops the sandbox;
# the inner half (`writeskew _inner`) runs in the driver container, where the app and its
# database answer. They meet in <app>/.writeskew/, which the driver sees at /writeskew/out:
SCAN_INPUT = "scan-input.json"  # host -> driver: the config and the app's name
# driver -> host: the ScanReport, in FINDINGS_FILE (output/json_report.py)


class ScanInput(BaseModel):
    config: Config
    app: AppInfo
    routes: list[str] = []
    changed_lines: dict[str, list[tuple[int, int]]] | None = None  # S4-A-90
    verify: str | None = None  # a finding id: rerun it 50 times instead of scanning (S4-C-01)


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

# Exit codes: 0 no Reproduced finding, 1 a Reproduced finding (FR-22), 2 the scan could not
# run or finish (a bad config, Docker, a crash), 3 not built yet. A crash must never exit
# with 1, or a script would read it as a bug found.
SCAN_ERROR = 2
NOT_BUILT = 3


def _fail(message: str) -> NoReturn:
    typer.secho(f"writeskew scan: {message}", fg="red", err=True)
    raise typer.Exit(SCAN_ERROR)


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
    app_dir = path.resolve()
    try:
        config = with_overrides(load(app_dir), burst_size=burst_size, bursts=bursts)
        check_config(config)
    except tomllib.TOMLDecodeError as err:
        _fail(f"{app_dir / CONFIG_FILE}: {err}")
    except ValueError as err:  # a pydantic ValidationError is a ValueError too
        _fail(str(err))
    if not (app_dir / config.app.compose).exists():
        _fail(f"no {config.app.compose} in {app_dir}")

    changed_lines: dict[str, list[tuple[int, int]]] | None = None
    if changed:
        from writeskew.discovery.changed import changed_line_ranges

        changed_lines = changed_line_ranges(app_dir)
        if not changed_lines:
            from datetime import UTC, datetime

            empty_report = ScanReport(
                tool_version=__version__,
                app=app_info(app_dir),
                started_at=datetime.now(UTC),
                duration_s=0.0,
                routes_total=0,
                routes_changing_data=0,
                targets=0,
            )
            out_dir = app_dir / ".writeskew"
            out_dir.mkdir(parents=True, exist_ok=True)
            json_report.write(empty_report, out_dir)
            color = use_color(os.environ, is_tty=sys.stdout.isatty())
            typer.echo(render(empty_report, color=color), nl=False, color=color)
            raise typer.Exit(empty_report.exit_code)

    from writeskew.sandbox import DockerSandbox

    try:
        report = scan_on_host(
            app_dir,
            config,
            DockerSandbox(app_dir, config),
            routes=route,
            changed_lines=changed_lines,
        )
    except InnerScanError as err:
        typer.secho(f"writeskew scan: {err}", fg="red", err=True)
        raise typer.Exit(err.exit_code) from None
    except Exception as err:  # Docker, the network or a bug: an error, never a finding
        _fail(f"stopped by an error, not a finding. {type(err).__name__}: {err}")
    color = use_color(os.environ, is_tty=sys.stdout.isatty())
    typer.echo(render(report, color=color), nl=False, color=color)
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


def scan_on_host(
    app_dir: Path,
    config: Config,
    sandbox: DockerSandbox,
    *,
    routes: Sequence[str] = (),
    changed_lines: dict[str, list[tuple[int, int]]] | None = None,
    verify: str | None = None,
) -> ScanReport:
    """The host half: up, hand off, run `writeskew _inner` in the driver, read, always down.

    With `verify`, the driver reruns that finding 50 times (S4-C-01) and rewrites the report
    it finds in `.writeskew/`, so that report is kept instead of deleted."""
    from writeskew.sandbox.driver import write_handoff

    findings = sandbox.out_dir / FINDINGS_FILE
    try:
        sandbox.up()
        write_handoff(sandbox)
        extra: dict[str, object] = {"routes": list(routes)} if routes else {}
        if changed_lines is not None:
            extra["changed_lines"] = changed_lines
        if verify:
            extra["verify"] = verify
        handed = ScanInput(config=config, app=app_info(app_dir), **extra)
        # Only the fields that were set: in the driver, an unset `bursts` must stay unset,
        # or detection would run every burst instead of stopping (ADR-0003).
        text = handed.model_dump_json(indent=2, exclude_unset=True)
        (sandbox.out_dir / SCAN_INPUT).write_text(text + "\n", encoding="utf-8")
        if not verify:
            findings.unlink(missing_ok=True)  # never read an older scan's report as this one's
        proc = sandbox.exec_in_driver(["writeskew", "_inner"], check=False)
        if proc.returncode != 0:
            # Only "not built" passes through. Anything else, a traceback's 1 included, is
            # an error: the inner half reports findings in the report file, not its exit code.
            code = NOT_BUILT if proc.returncode == NOT_BUILT else SCAN_ERROR
            message = (proc.stderr or proc.stdout or "").strip()
            raise InnerScanError(
                code, message or f"the scan in the driver container exited with {proc.returncode}"
            )
        return json_report.read(sandbox.out_dir)
    finally:
        sandbox.down()


@app.command("_inner", hidden=True)
def inner(
    out: Path = typer.Option(Path("/writeskew/out"), "--out", help="The mounted .writeskew/"),
) -> None:
    """The inner half of `scan`. Runs in the driver container (S1-D-01)."""
    from writeskew.discovery import SqlDiscovery
    from writeskew.execution.executor import SocketExecutor
    from writeskew.oracle.postgres import PostgresOracle
    from writeskew.pipeline import scan_inside
    from writeskew.sandbox.driver import DriverSandbox
    from writeskew.verify import (
        VerifyError,
        VerifyRecords,
        apply_to_report,
        collector,
        read_records,
        verify_inside,
        write_records,
    )

    handed = ScanInput.model_validate_json((out / SCAN_INPUT).read_text(encoding="utf-8"))
    if handed.verify:
        stored = json_report.read(out)
        finding = next((f for f in stored.findings if f.id == handed.verify), None)
        record = (read_records(out) or VerifyRecords()).get(handed.verify)
        if finding is None or record is None:
            typer.secho(f"no saved scan state for {handed.verify}", fg="red", err=True)
            raise typer.Exit(SCAN_ERROR)
        with DriverSandbox.from_handoff(out) as sandbox:
            oracle = PostgresOracle(sandbox.connect)
            try:
                verified = verify_inside(
                    sandbox,
                    handed.config,
                    SqlDiscovery(),
                    SocketExecutor(oracle.normalize),
                    oracle,
                    finding,
                    record,
                )
            except VerifyError as err:
                typer.secho(str(err), fg="red", err=True)
                raise typer.Exit(SCAN_ERROR) from None
        json_report.write(apply_to_report(stored, verified), out)
        return
    records = VerifyRecords()
    with DriverSandbox.from_handoff(out) as sandbox:
        oracle = PostgresOracle(sandbox.connect)
        report = scan_inside(
            sandbox,
            handed.config,
            SqlDiscovery(),
            SocketExecutor(oracle.normalize),
            oracle,
            app=handed.app,
            routes=handed.routes,
            changed_lines=handed.changed_lines,
            app_dir=getattr(sandbox, "app_dir", None),
            on_finding=collector(records),
        )
    json_report.write(report, out)
    write_records(records, out)  # what `writeskew verify` needs (S4-C-01)


def _load_findings(command: str, path: Path) -> tuple[Path, ScanReport]:
    out_dir = path.resolve() / ".writeskew"
    findings_path = out_dir / FINDINGS_FILE
    if not findings_path.exists():
        typer.secho(
            f"writeskew {command}: no {findings_path} — run 'writeskew scan' first.",
            fg="red",
            err=True,
        )
        raise typer.Exit(SCAN_ERROR)
    return out_dir, json_report.read(out_dir)


@app.command()
def show(
    finding_id: str = typer.Argument(..., help="e.g. WS-001"),
    path: Path = typer.Argument(Path("."), help="App repo root"),
) -> None:
    """Timeline, code and difference for one finding."""
    _, scan_report = _load_findings("show", path)
    target_id = finding_id.upper()
    finding = next((f for f in scan_report.findings if f.id.upper() == target_id), None)
    if finding is None:
        typer.secho(f"writeskew show: finding {finding_id} not found.", fg="red", err=True)
        raise typer.Exit(SCAN_ERROR)
    color = use_color(os.environ, is_tty=sys.stdout.isatty())
    typer.echo(render_finding(finding, color=color), nl=False, color=color)


@app.command()
def verify(
    finding_id: str = typer.Argument(..., help="e.g. WS-001"),
    path: Path = typer.Argument(Path("."), help="App repo root"),
) -> None:
    """Rerun the burst after a fix. 0 violations in 50 bursts = Fix verified.

    Exit codes: 0 Fix verified, 1 still Reproduced, 2 it could not run."""
    from writeskew.core.models import EvidenceLevel
    from writeskew.verify import read_records

    out_dir, stored = _load_findings("verify", path)
    wanted = finding_id.upper()
    finding = next((f for f in stored.findings if f.id.upper() == wanted), None)
    if finding is None:
        _fail_verify(f"finding {finding_id} not found in {out_dir / FINDINGS_FILE}.")
    records = read_records(out_dir)
    if records is None or records.get(finding.id) is None:
        _fail_verify(f"no saved state for {finding.id} in {out_dir}: run 'writeskew scan' again.")
    app_dir = path.resolve()
    try:
        config = load(app_dir)
        check_config(config)
    except tomllib.TOMLDecodeError as err:
        _fail_verify(f"{app_dir / CONFIG_FILE}: {err}")
    except ValueError as err:
        _fail_verify(str(err))
    if not (app_dir / config.app.compose).exists():
        _fail_verify(f"no {config.app.compose} in {app_dir}")

    from writeskew.sandbox import DockerSandbox

    try:
        updated = scan_on_host(app_dir, config, DockerSandbox(app_dir, config), verify=finding.id)
    except InnerScanError as err:
        typer.secho(f"writeskew verify: {err}", fg="red", err=True)
        raise typer.Exit(err.exit_code) from None
    except Exception as err:  # Docker, the network or a bug: an error, never a result
        _fail_verify(f"stopped by an error, not a result. {type(err).__name__}: {err}")
    result = next(f for f in updated.findings if f.id == finding.id)
    if (out_dir / html_report.REPORT_FILE).exists():
        html_report.write(updated, out_dir)  # keep an existing report in step
    if result.level is EvidenceLevel.FIX_VERIFIED:
        typer.echo(f"PASS {result.id} {result.route}   Fix verified {result.rate}")
        raise typer.Exit(0)
    typer.echo(f"FAIL {result.id} {result.route}   Reproduced {result.rate}")
    raise typer.Exit(1)


def _fail_verify(message: str) -> NoReturn:
    typer.secho(f"writeskew verify: {message}", fg="red", err=True)
    raise typer.Exit(SCAN_ERROR)


@app.command()
def report(
    open_: bool = typer.Option(False, "--open", help="Open in the browser"),
    path: Path = typer.Argument(Path("."), help="App repo root"),
) -> None:
    """Write or open the single-file HTML report."""
    out_dir, scan_report = _load_findings("report", path)
    report_path = html_report.write(scan_report, out_dir)
    typer.echo(str(report_path))
    if open_:
        webbrowser.open(report_path.resolve().as_uri())


@app.command()
def doctor(path: Path = typer.Argument(Path("."), help="App repo root")) -> None:
    """Check Docker, the egress block and the server's real concurrency."""
    from writeskew.sandbox.compose import compute_project_name
    from writeskew.sandbox.doctor import DoctorStatus, run_doctor

    app_dir = path.resolve()
    project_name = compute_project_name(app_dir)
    typer.echo(f"writeskew doctor  {project_name}")

    results = run_doctor(app_dir)
    for res in results:
        typer.echo(f"  {res.status.value:<4}  {res.detail}")
        for sub in getattr(res, "sublines", ()):
            typer.echo(sub)

    if not all(r.status == DoctorStatus.PASS for r in results):
        raise typer.Exit(1)


@app.command()
def mcp(
    path: Path = typer.Argument(Path("."), help="App repo root"),
) -> None:
    """Start the MCP server for AI coding agents (stdio)."""
    try:
        from writeskew.mcp.server import run_stdio
    except ImportError as err:
        typer.secho(
            f"writeskew mcp: MCP SDK not installed ({err}). Install 'writeskew[mcp]'.",
            fg="red",
            err=True,
        )
        raise typer.Exit(SCAN_ERROR) from None
    run_stdio(path.resolve())
