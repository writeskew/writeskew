"""Integration tests for `writeskew doctor` on real Docker (Lane B, FR-7, FR-8).

Marked @pytest.mark.docker. Requires Docker daemon to be running.
"""

from __future__ import annotations

import importlib.resources
from pathlib import Path

import pytest
from typer.testing import CliRunner

from writeskew.cli import app
from writeskew.sandbox.doctor import DoctorStatus, run_doctor


@pytest.mark.docker
def test_doctor_planted_bookshop_all_pass() -> None:
    """AC: On your machine: all PASS for the planted bookshop."""
    app_dir = Path("racebench/apps/bookshop/planted").resolve()
    results = run_doctor(app_dir)

    assert len(results) == 4
    names = [r.name for r in results]
    assert names == ["docker", "compose", "egress", "workers"]

    for r in results:
        assert r.status == DoctorStatus.PASS, f"Check {r.name} failed: {r.detail}"

    egress = next(r for r in results if r.name == "egress")
    assert "0 ways" in egress.detail
    assert any("sandbox" in s for s in egress.sublines)
    assert any("control" in s for s in egress.sublines)

    workers = next(r for r in results if r.name == "workers")
    assert "worker processes" in workers.detail


@pytest.mark.docker
def test_doctor_network_override_removed_egress_fails(tmp_path: Path) -> None:
    """AC: With the network override removed (simulate in a test by passing a

    different compose file), egress is FAIL.
    """
    app_dir = Path("racebench/apps/bookshop/planted").resolve()

    # Create an override identical to compose.writeskew.yml except internal: false
    orig_override = (
        importlib.resources.files("writeskew.sandbox")
        .joinpath("compose.writeskew.yml")
        .read_text(encoding="utf-8")
    )
    leaky_override = orig_override.replace("internal: true", "internal: false")
    override_file = tmp_path / "compose.leaky.yml"
    override_file.write_text(leaky_override, encoding="utf-8")

    results = run_doctor(app_dir, override_file=override_file)
    egress = next(r for r in results if r.name == "egress")
    assert egress.status == DoctorStatus.FAIL
    assert "egress NOT blocked" in egress.detail


@pytest.mark.docker
def test_cli_doctor_planted_bookshop_exit_0() -> None:
    """AC: Check command `writeskew doctor racebench/apps/bookshop/planted` exits with 0."""
    runner = CliRunner()
    result = runner.invoke(app, ["doctor", "racebench/apps/bookshop/planted"])
    assert result.exit_code == 0
    assert "PASS  Docker daemon reachable" in result.stdout
    assert "PASS  Docker Compose v2" in result.stdout
    assert "PASS  egress blocked" in result.stdout
    assert "PASS  app server runs" in result.stdout
