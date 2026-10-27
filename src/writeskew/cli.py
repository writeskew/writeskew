"""writeskew command line (lane D). Each command names the task that builds it.

A command that is not built yet exits with code 3 and says which task builds it, so a
teammate (or their agent) never mistakes a stub for a broken feature.
"""

from __future__ import annotations

from pathlib import Path

import typer

from writeskew import __version__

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
    _todo("scan", "S1-D-01")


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
