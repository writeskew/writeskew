"""`writeskew verify` command: its exit codes and messages (S4-C-01). No Docker needed."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from test_verify import detect
from typer.testing import CliRunner

import writeskew.cli as cli
from writeskew.cli import SCAN_ERROR, app
from writeskew.core.config import Config
from writeskew.core.models import EvidenceLevel, Rate, ScanReport
from writeskew.output import json_report
from writeskew.verify import write_records

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "scan_report_bookshop.json"
REPORT = ScanReport.model_validate_json(FIXTURE.read_text(encoding="utf-8"))
runner = CliRunner()


def prepare(tmp_path: Path, *, records: bool = True) -> Path:
    out_dir = tmp_path / ".writeskew"
    out_dir.mkdir()
    json_report.write(REPORT, out_dir)
    if records:
        _, saved = detect()
        saved.records[0] = saved.records[0].model_copy(update={"finding_id": "WS-001"})
        write_records(saved, out_dir)
    (tmp_path / Config().app.compose).write_text("services: {}\n", encoding="utf-8")
    return tmp_path


def fake_host(monkeypatch: pytest.MonkeyPatch, level: EvidenceLevel, rate: Rate) -> list[Any]:
    calls: list[Any] = []

    def run(app_dir: Path, config: Config, sandbox: Any, **kwargs: Any) -> ScanReport:
        calls.append(kwargs)
        finding = REPORT.findings[0].model_copy(update={"level": level, "rate": rate})
        return REPORT.model_copy(update={"findings": [finding]})

    monkeypatch.setattr(cli, "scan_on_host", run)
    monkeypatch.setattr("writeskew.sandbox.DockerSandbox", lambda *a, **k: object())
    return calls


def test_a_fixed_route_prints_pass_and_exits_zero(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = fake_host(monkeypatch, EvidenceLevel.FIX_VERIFIED, Rate(violations=0, bursts=50))
    result = runner.invoke(app, ["verify", "ws-001", str(prepare(tmp_path))])
    assert result.exit_code == 0, result.output
    assert "Fix verified 0 of 50 bursts" in result.output
    assert calls == [{"verify": "WS-001"}]


def test_a_route_that_still_races_prints_fail_and_exits_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_host(monkeypatch, EvidenceLevel.REPRODUCED, Rate(violations=50, bursts=50))
    result = runner.invoke(app, ["verify", "WS-001", str(prepare(tmp_path))])
    assert result.exit_code == 1
    assert "Reproduced 50 of 50 bursts" in result.output


def test_an_existing_html_report_is_rewritten(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_host(monkeypatch, EvidenceLevel.FIX_VERIFIED, Rate(violations=0, bursts=50))
    root = prepare(tmp_path)
    html = root / ".writeskew" / "writeskew-report.html"
    html.write_text("old", encoding="utf-8")
    runner.invoke(app, ["verify", "WS-001", str(root)])
    assert html.read_text(encoding="utf-8") != "old"


def test_errors_exit_two_with_a_message(tmp_path: Path) -> None:
    no_scan = runner.invoke(app, ["verify", "WS-001", str(tmp_path)])
    assert no_scan.exit_code == SCAN_ERROR
    root = prepare(tmp_path, records=False)
    no_state = runner.invoke(app, ["verify", "WS-001", str(root)])
    assert no_state.exit_code == SCAN_ERROR
    assert "writeskew scan" in no_state.output
    unknown = runner.invoke(app, ["verify", "WS-999", str(root)])
    assert unknown.exit_code == SCAN_ERROR
    assert "not found" in unknown.output
