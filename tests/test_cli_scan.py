"""`writeskew scan` split in two (S1-D-01): the host part and the hidden `_inner` part."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from pydantic import ValidationError
from typer.testing import CliRunner

from writeskew.cli import (
    FINDINGS_FILE,
    SCAN_INPUT,
    InnerScanError,
    ScanInput,
    app,
    scan_on_host,
    with_overrides,
)
from writeskew.core.config import Config
from writeskew.core.models import ScanReport
from writeskew.oracle.evidence import detection_policy
from writeskew.sandbox.driver import HANDOFF_FILE

FIXTURE_REPORT = (Path(__file__).parent / "fixtures" / "scan_report_bookshop.json").read_text()
runner = CliRunner()


class HostSandbox:
    """A DockerSandbox stand-in: its driver either writes the fixture report or fails."""

    host_port = ("api", 8000)
    base_url = "http://api:8000"
    db_dsn = "postgresql://bookshop:bookshop@db:5432/bookshop"
    allowed_hosts = frozenset({"api", "db", "driver"})

    def __init__(
        self,
        app_dir: Path,
        *,
        inner_exit: int = 0,
        inner_error: str = "",
        report_json: str = FIXTURE_REPORT,
    ) -> None:
        self.report_json = report_json
        self.out_dir = app_dir / ".writeskew"
        self.trace_dir = self.out_dir / "trace"
        self.inner_exit, self.inner_error = inner_exit, inner_error
        self.calls: list[str] = []
        self.seen_in_out_dir: list[str] = []

    def up(self) -> None:
        self.calls.append("up")

    def down(self) -> None:
        self.calls.append("down")

    def exec_in_driver(self, cmd: list[str], check: bool = True) -> subprocess.CompletedProcess:
        self.calls.append(" ".join(cmd))
        self.seen_in_out_dir = sorted(p.name for p in self.out_dir.iterdir())
        if self.inner_exit == 0:
            (self.out_dir / FINDINGS_FILE).write_text(self.report_json)
        return subprocess.CompletedProcess(cmd, self.inner_exit, "", self.inner_error)


def test_the_host_hands_off_runs_the_inner_part_and_reads_its_report(tmp_path: Path) -> None:
    sandbox = HostSandbox(tmp_path)
    report = scan_on_host(tmp_path, Config(), sandbox)  # type: ignore[arg-type]
    assert sandbox.calls == ["up", "writeskew _inner", "down"]
    assert sandbox.seen_in_out_dir == sorted([SCAN_INPUT, HANDOFF_FILE])  # before _inner
    assert report == ScanReport.model_validate_json(FIXTURE_REPORT)
    handed = ScanInput.model_validate_json((tmp_path / ".writeskew" / SCAN_INPUT).read_text())
    assert handed.config == Config() and handed.app.name == tmp_path.name


def test_a_failing_inner_part_is_an_error_and_the_sandbox_still_stops(tmp_path: Path) -> None:
    sandbox = HostSandbox(tmp_path, inner_exit=3, inner_error="not built yet (S1-A-04)")
    with pytest.raises(InnerScanError, match="S1-A-04") as raised:
        scan_on_host(tmp_path, Config(), sandbox)  # type: ignore[arg-type]
    assert raised.value.exit_code == 3
    assert sandbox.calls[-1] == "down"


def test_an_old_report_is_never_read_as_this_scans(tmp_path: Path) -> None:
    (tmp_path / ".writeskew").mkdir()
    (tmp_path / ".writeskew" / FINDINGS_FILE).write_text(FIXTURE_REPORT)
    sandbox = HostSandbox(tmp_path, inner_exit=1, inner_error="boom")
    with pytest.raises(InnerScanError):
        scan_on_host(tmp_path, Config(), sandbox)  # type: ignore[arg-type]
    assert not (tmp_path / ".writeskew" / FINDINGS_FILE).exists()


def test_n_and_bursts_from_the_command_line_override_the_config() -> None:
    config = with_overrides(Config(), burst_size=5, bursts=4)
    assert (config.scan.burst_size, config.scan.bursts) == (5, 4)
    assert "bursts" in config.scan.model_fields_set  # so detection runs every burst (ADR-0003)
    assert with_overrides(Config(), burst_size=None, bursts=None).scan.model_fields_set == set()


def test_scan_without_a_compose_file_says_so_and_starts_nothing(tmp_path: Path) -> None:
    result = runner.invoke(app, ["scan", str(tmp_path)])
    assert result.exit_code == 2
    assert "docker-compose.yml" in result.output


def test_scan_changed_passes_diff_lines_or_skips_when_clean(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app_dir = _scan_dir(tmp_path)
    monkeypatch.setattr("writeskew.sandbox.DockerSandbox", lambda d, c: HostSandbox(d))

    # 1. Clean (no changed lines): exits 0 cleanly without launching sandbox
    monkeypatch.setattr("writeskew.discovery.changed.changed_line_ranges", lambda d: {})
    clean_res = runner.invoke(app, ["scan", str(app_dir), "--changed"])
    assert clean_res.exit_code == 0

    # 2. Non-empty changed lines: passes changed_lines into ScanInput
    monkeypatch.setattr(
        "writeskew.discovery.changed.changed_line_ranges",
        lambda d: {"app/checkout.py": [(20, 30)]},
    )
    dirty_res = runner.invoke(app, ["scan", str(app_dir), "--changed"])
    assert dirty_res.exit_code == 1
    handed = ScanInput.model_validate_json((app_dir / ".writeskew" / SCAN_INPUT).read_text())
    assert handed.changed_lines == {"app/checkout.py": [(20, 30)]}


def test_scan_route_option_is_written_to_scan_input_and_exits_with_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("writeskew.sandbox.DockerSandbox", lambda d, c: HostSandbox(d))
    result = runner.invoke(app, ["scan", str(_scan_dir(tmp_path)), "--route", "POST /checkout"])
    assert result.exit_code == 1
    handed = ScanInput.model_validate_json((tmp_path / ".writeskew" / SCAN_INPUT).read_text())
    assert handed.routes == ["POST /checkout"]


def test_scan_max_targets_option_is_written_to_scan_input(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("writeskew.sandbox.DockerSandbox", lambda d, c: HostSandbox(d))
    result = runner.invoke(app, ["scan", str(_scan_dir(tmp_path)), "--max-targets", "2"])
    assert result.exit_code == 1
    handed = ScanInput.model_validate_json((tmp_path / ".writeskew" / SCAN_INPUT).read_text())
    assert handed.max_targets == 2


def test_a_burst_of_one_copy_is_refused() -> None:
    """A burst needs at least 2 copies to race (ScanSection: burst_size >= 2)."""
    with pytest.raises(ValidationError, match="burst_size"):
        with_overrides(Config(), burst_size=1, bursts=None)


def test_scan_explains_a_bad_override_without_a_traceback(tmp_path: Path) -> None:
    (tmp_path / "docker-compose.yml").write_text("services: {}\n")
    result = runner.invoke(app, ["scan", str(tmp_path), "--n", "1"])
    assert result.exit_code == 2
    assert "burst_size" in result.output and "Traceback" not in result.output


class DockerDown(HostSandbox):
    def up(self) -> None:
        self.calls.append("up")
        raise RuntimeError("Cannot connect to the Docker daemon")


def _never_started(app_dir: Path, config: Config) -> HostSandbox:
    raise AssertionError("the sandbox must not start")


def _scan_dir(tmp_path: Path, toml: str | None = None) -> Path:
    (tmp_path / "docker-compose.yml").write_text("services: {}\n")
    if toml is not None:
        (tmp_path / "writeskew.toml").write_text(toml)
    return tmp_path


def test_a_crash_in_the_driver_is_an_error_not_a_finding(tmp_path: Path) -> None:
    """Exit code 1 means "Reproduced" (FR-22). A traceback in the driver also exits with 1,
    so the host must not pass that code through: a script would read a crash as a bug."""
    sandbox = HostSandbox(tmp_path, inner_exit=1, inner_error="Traceback ...\nKeyError: 'x'")
    with pytest.raises(InnerScanError, match="KeyError") as raised:
        scan_on_host(tmp_path, Config(), sandbox)  # type: ignore[arg-type]
    assert raised.value.exit_code == 2


def test_a_sandbox_that_fails_to_start_is_an_error_not_a_finding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    started: list[HostSandbox] = []

    def docker_down(app_dir: Path, config: Config) -> HostSandbox:
        started.append(DockerDown(app_dir))
        return started[-1]

    monkeypatch.setattr("writeskew.sandbox.DockerSandbox", docker_down)
    result = runner.invoke(app, ["scan", str(_scan_dir(tmp_path))])
    assert result.exit_code == 2
    assert "Docker daemon" in result.output
    assert started[0].calls == ["up", "down"]


def test_a_broken_config_file_is_explained_without_a_traceback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("writeskew.sandbox.DockerSandbox", _never_started)
    result = runner.invoke(app, ["scan", str(_scan_dir(tmp_path, "[scan\nburst_size = 20\n"))])
    assert result.exit_code == 2
    assert "writeskew.toml" in result.output and "Traceback" not in result.output


def test_a_config_with_no_identity_modes_is_refused_before_docker_starts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("writeskew.sandbox.DockerSandbox", _never_started)
    result = runner.invoke(app, ["scan", str(_scan_dir(tmp_path, "[scan]\nidentities = []\n"))])
    assert result.exit_code == 2
    assert "identities" in result.output and "Traceback" not in result.output


def test_the_hand_off_to_the_driver_is_utf8_whatever_the_host_locale(tmp_path: Path) -> None:
    """Windows writes text as cp1252 by default, and the driver reads the file as UTF-8."""
    app_dir = tmp_path / "bücher"
    app_dir.mkdir()
    scan_on_host(app_dir, Config(), HostSandbox(app_dir))  # type: ignore[arg-type]
    raw = (app_dir / ".writeskew" / SCAN_INPUT).read_bytes()
    assert ScanInput.model_validate_json(raw.decode("utf-8")).app.name == "bücher"


def test_the_driver_sees_bursts_as_unset_unless_the_user_set_it(tmp_path: Path) -> None:
    """Found in the S1-D-01 integration run: a JSON round trip marked every field as set, so
    detection ran all 10 bursts instead of stopping at the 2nd violation (ADR-0003)."""
    for config, stop_at in [
        (Config(), 2),
        (with_overrides(Config(), burst_size=None, bursts=4), None),
    ]:
        scan_on_host(tmp_path, config, HostSandbox(tmp_path))  # type: ignore[arg-type]
        raw = (tmp_path / ".writeskew" / SCAN_INPUT).read_text()
        in_driver = ScanInput.model_validate_json(raw).config.scan
        assert detection_policy(in_driver).stop_at == stop_at


def test_scan_prints_the_summary_and_exits_1_for_a_reproduced_bug(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("writeskew.sandbox.DockerSandbox", lambda d, c: HostSandbox(d))
    result = runner.invoke(app, ["scan", str(_scan_dir(tmp_path))])
    assert result.exit_code == 1
    assert "FAIL WS-001 POST /checkout   limit overrun   Reproduced 9 of 10 bursts" in result.output
    assert "     read   app/checkout.py:23   SELECT" in result.output
    assert "0 routes passed. Exit code 1." in result.output
    assert "\x1b[" not in result.output  # not a terminal, so no colour


def test_scan_exits_0_and_shows_what_passed_when_nothing_is_reproduced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clean = ScanReport.model_validate_json(FIXTURE_REPORT).model_copy(
        update={"findings": [], "passed": ["POST /checkout"]}
    )
    monkeypatch.setattr(
        "writeskew.sandbox.DockerSandbox",
        lambda d, c: HostSandbox(d, report_json=clean.model_dump_json()),
    )
    result = runner.invoke(app, ["scan", str(_scan_dir(tmp_path))])
    assert result.exit_code == 0
    assert "PASS POST /checkout" in result.output
    assert "1 route passed. Exit code 0." in result.output
