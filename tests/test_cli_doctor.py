"""Tests for `writeskew doctor` CLI command (Lane D/B, FR-7, FR-8)."""

from __future__ import annotations

from typer.testing import CliRunner

from writeskew.cli import app
from writeskew.sandbox.doctor import DoctorResult, DoctorStatus

runner = CliRunner()


def test_cli_doctor_help() -> None:
    result = runner.invoke(app, ["doctor", "--help"])
    assert result.exit_code == 0
    assert "Check Docker, the egress block and the server's real concurrency" in result.stdout


def test_cli_doctor_all_pass(monkeypatch) -> None:
    fake_results = [
        DoctorResult("docker", DoctorStatus.PASS, "Docker daemon reachable"),
        DoctorResult("compose", DoctorStatus.PASS, "Docker Compose v2 (5.5.1)"),
        DoctorResult(
            "egress",
            DoctorStatus.PASS,
            (
                "egress blocked: the sandbox got out 0 ways; "
                "the control container got out (proof the probe works)"
            ),
            sublines=[
                '        sandbox  {"reached": [], "blocked": {}}',
                '        control  {"reached": ["dns example.com"], "blocked": {}}',
            ],
        ),
        DoctorResult("workers", DoctorStatus.PASS, "app server runs 5 worker processes"),
    ]

    import writeskew.sandbox.doctor as doc_mod

    monkeypatch.setattr(doc_mod, "run_doctor", lambda app_dir, **kwargs: fake_results)

    result = runner.invoke(app, ["doctor", "racebench/apps/bookshop/planted"])
    assert result.exit_code == 0
    assert "writeskew doctor" in result.stdout
    assert "PASS  Docker daemon reachable" in result.stdout
    assert "PASS  Docker Compose v2 (5.5.1)" in result.stdout
    assert "PASS  egress blocked" in result.stdout
    assert 'sandbox  {"reached": [], "blocked": {}}' in result.stdout
    assert 'control  {"reached": ["dns example.com"], "blocked": {}}' in result.stdout
    assert "PASS  app server runs 5 worker processes" in result.stdout


def test_cli_doctor_fail_exits_nonzero(monkeypatch) -> None:
    fake_results = [
        DoctorResult("docker", DoctorStatus.PASS, "Docker daemon reachable"),
        DoctorResult("compose", DoctorStatus.PASS, "Docker Compose v2 (5.5.1)"),
        DoctorResult("egress", DoctorStatus.FAIL, "egress NOT blocked from the sandbox"),
    ]

    import writeskew.sandbox.doctor as doc_mod

    monkeypatch.setattr(doc_mod, "run_doctor", lambda app_dir, **kwargs: fake_results)

    result = runner.invoke(app, ["doctor", "racebench/apps/bookshop/planted"])
    assert result.exit_code != 0
    assert result.exit_code == 1
    assert "FAIL  egress NOT blocked from the sandbox" in result.stdout


def test_cli_doctor_not_proven_exits_nonzero(monkeypatch) -> None:
    """AC: Offline host gives NOT_PROVEN and exit code != 0."""
    fake_results = [
        DoctorResult("docker", DoctorStatus.PASS, "Docker daemon reachable"),
        DoctorResult("compose", DoctorStatus.PASS, "Docker Compose v2 (5.5.1)"),
        DoctorResult(
            "egress",
            DoctorStatus.NOT_PROVEN,
            (
                "egress looks blocked, but the control container could not get out either: "
                "host has no internet, block not proven"
            ),
        ),
        DoctorResult("workers", DoctorStatus.PASS, "app server runs 4 worker processes"),
    ]

    import writeskew.sandbox.doctor as doc_mod

    monkeypatch.setattr(doc_mod, "run_doctor", lambda app_dir, **kwargs: fake_results)

    result = runner.invoke(app, ["doctor", "racebench/apps/bookshop/planted"])
    assert result.exit_code != 0
    assert result.exit_code == 1
    assert "NOT_PROVEN  egress looks blocked" in result.stdout
