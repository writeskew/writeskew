import shutil
import tomllib
from pathlib import Path

from typer.testing import CliRunner

from writeskew import __version__
from writeskew.cli import NOT_BUILT, SCAN_ERROR, _todo, app

REPO_ROOT = Path(__file__).resolve().parents[1]
runner = CliRunner()


def test_version() -> None:
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert __version__ in result.output


def test_stub_helper_names_its_task(capsys: object) -> None:
    import pytest
    import typer

    with pytest.raises(typer.Exit) as raised:
        _todo("demo", "S4-A-90")
    assert raised.value.exit_code == NOT_BUILT
    assert "S4-A-90" in capsys.readouterr().err  # type: ignore[attr-defined]


def test_init_on_bookshop_writes_exact_auth_block(tmp_path: Path) -> None:
    bookshop_dir = tmp_path / "bookshop"
    shutil.copytree(
        REPO_ROOT / "racebench" / "apps" / "bookshop" / "planted",
        bookshop_dir,
        ignore=shutil.ignore_patterns(".writeskew", "writeskew.toml"),
    )

    result = runner.invoke(app, ["init", str(bookshop_dir)])
    assert result.exit_code == 0, result.output
    written = (bookshop_dir / "writeskew.toml").read_text(encoding="utf-8")
    assert tomllib.loads(written) == {
        "auth": {
            "header": "Authorization: Bearer user-{id}",
            "users": "SELECT id FROM users ORDER BY id",
        }
    }
    assert "[app]" not in written


def test_init_on_couponshop_writes_comment_only(tmp_path: Path) -> None:
    couponshop_dir = tmp_path / "couponshop"
    shutil.copytree(
        REPO_ROOT / "racebench" / "apps" / "couponshop" / "planted",
        couponshop_dir,
        ignore=shutil.ignore_patterns(".writeskew", "writeskew.toml"),
    )

    result = runner.invoke(app, ["init", str(couponshop_dir)])
    assert result.exit_code == 0, result.output
    written = (couponshop_dir / "writeskew.toml").read_text(encoding="utf-8")
    assert written.strip().startswith("#")
    assert tomllib.loads(written) == {}


def test_init_writes_non_default_compose_and_service_overrides(tmp_path: Path) -> None:
    (tmp_path / "compose.yaml").write_text(
        "services:\n"
        "  db:\n"
        "    image: postgres:16-alpine\n"
        "  backend:\n"
        "    build: .\n"
        "    environment:\n"
        "      DATABASE_URL: postgresql://app:app@db:5432/app\n",
        encoding="utf-8",
    )

    result = runner.invoke(app, ["init", str(tmp_path)])
    assert result.exit_code == 0, result.output
    written = (tmp_path / "writeskew.toml").read_text(encoding="utf-8")
    assert tomllib.loads(written) == {
        "app": {
            "compose": "compose.yaml",
            "service": "backend",
        }
    }


def test_init_fails_without_compose_file(tmp_path: Path) -> None:
    result = runner.invoke(app, ["init", str(tmp_path)])
    assert result.exit_code == SCAN_ERROR
    assert "docker-compose.yml" in result.output
