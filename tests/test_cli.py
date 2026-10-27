from typer.testing import CliRunner

from writeskew import __version__
from writeskew.cli import NOT_BUILT, app

runner = CliRunner()


def test_version() -> None:
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert __version__ in result.output


def test_stub_commands_name_their_task() -> None:
    result = runner.invoke(app, ["scan", "."])
    assert result.exit_code == NOT_BUILT
    assert "S1-D-01" in result.output
