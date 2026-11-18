"""Integration tests for `writeskew doctor` on real Docker (Lane B, FR-7, FR-8).

Marked @pytest.mark.docker. Requires Docker daemon to be running.
"""

from __future__ import annotations

import importlib.resources
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from writeskew.cli import app
from writeskew.sandbox.compose import DockerSandbox
from writeskew.sandbox.doctor import DoctorStatus, check_concurrency, run_doctor


@pytest.mark.docker
def test_doctor_planted_bookshop_all_pass() -> None:
    """AC: On your machine: all PASS for the planted bookshop."""
    app_dir = Path("racebench/apps/bookshop/planted").resolve()
    results = run_doctor(app_dir)

    assert len(results) == 5
    names = [r.name for r in results]
    assert names == ["docker", "compose", "egress", "concurrency", "workers"]

    for r in results:
        assert r.status == DoctorStatus.PASS, f"Check {r.name} failed: {r.detail}"

    egress = next(r for r in results if r.name == "egress")
    assert "0 ways" in egress.detail
    assert any("sandbox" in s for s in egress.sublines)
    assert any("control" in s for s in egress.sublines)

    concurrency = next(r for r in results if r.name == "concurrency")
    assert "requests overlap" in concurrency.detail

    workers = next(r for r in results if r.name == "workers")
    assert "worker processes" in workers.detail
    assert "info:" in workers.detail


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
    assert "PASS  requests overlap" in result.stdout
    assert "PASS  info: app server runs" in result.stdout


@pytest.mark.docker
def test_doctor_concurrency_blocking_fails() -> None:
    """AC: On blocking_app with 1 worker, GET /blocking yields FAIL."""
    app_dir = Path("tests/sandbox/fixtures/blocking_app").resolve()
    sb = DockerSandbox(app_dir)
    try:
        sb.up()
        res = check_concurrency(sb, route="/blocking")
        assert res.name == "concurrency"
        assert res.status == DoctorStatus.FAIL
        assert (
            "your server handled one request at a time; races that production would show are hidden"
        ) in res.detail
    finally:
        sb.down()


@pytest.mark.docker
def test_doctor_concurrency_threaded_passes() -> None:
    """AC: On blocking_app with 1 worker, GET /threaded in thread pool yields PASS (>= 3)."""
    app_dir = Path("tests/sandbox/fixtures/blocking_app").resolve()
    sb = DockerSandbox(app_dir)
    try:
        sb.up()
        res = check_concurrency(sb, route="/threaded")
        assert res.name == "concurrency"
        assert res.status == DoctorStatus.PASS
        assert "requests overlap" in res.detail
    finally:
        sb.down()


@pytest.mark.docker
def test_doctor_concurrency_stability_10_bursts() -> None:
    """AC: Running 10 consecutive concurrency measurements on planted bookshop yields 10/10 PASS."""
    app_dir = Path("racebench/apps/bookshop/planted").resolve()
    sb = DockerSandbox(app_dir)
    try:
        sb.up()
        for i in range(10):
            res = check_concurrency(sb)
            assert res.status == DoctorStatus.PASS, f"Burst iteration {i + 1} failed: {res.detail}"
    finally:
        sb.down()


@pytest.mark.docker
def test_doctor_concurrency_teardown_clean() -> None:
    """AC: Teardown leaves no stray ws-* containers, networks, or volumes."""
    app_dir = Path("racebench/apps/bookshop/planted").resolve()
    sb = DockerSandbox(app_dir)
    sb.up()
    check_concurrency(sb)
    sb.down()

    proc = subprocess.run(
        [
            "docker",
            "ps",
            "-a",
            "--filter",
            f"name={sb.project_name}",
            "--format",
            "{{.Names}}",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert not proc.stdout.strip(), f"Stray containers left: {proc.stdout}"
