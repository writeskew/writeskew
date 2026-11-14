"""HTML report rendering and `writeskew report` CLI (S2-D-01)."""

from __future__ import annotations

import re
import webbrowser
from pathlib import Path

import pytest
from typer.testing import CliRunner

from writeskew.cli import SCAN_ERROR, app
from writeskew.core.models import ScanReport
from writeskew.output import html_report, json_report

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "scan_report_bookshop.json"
REPORT = ScanReport.model_validate_json(FIXTURE.read_text(encoding="utf-8"))
runner = CliRunner()


def test_render_has_no_external_resource_loads() -> None:
    html = html_report.render(REPORT)
    assert not re.search(r"https?://", html)
    assert not re.search(r"<(link|iframe|img)\b", html)
    assert "@import" not in html
    assert all(ref.startswith("#") for ref in re.findall(r'\b(?:src|href)="([^"]*)"', html))


def test_write_creates_single_file_html_report(tmp_path: Path) -> None:
    path = html_report.write(REPORT, tmp_path)
    assert path == tmp_path / html_report.REPORT_FILE
    assert path.exists()
    content = path.read_text(encoding="utf-8")
    assert "WS-001" in content
    assert "1 copy in stock, 20 buyers at once." in content


def test_cli_report_writes_html_and_opens_when_requested(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out_dir = tmp_path / ".writeskew"
    out_dir.mkdir()
    json_report.write(REPORT, out_dir)

    opened: list[str] = []
    monkeypatch.setattr(webbrowser, "open", lambda url: opened.append(url) or True)

    result = runner.invoke(app, ["report", str(tmp_path)])
    assert result.exit_code == 0, result.output
    report_path = out_dir / html_report.REPORT_FILE
    assert report_path.exists()
    assert str(report_path) in result.output
    assert opened == []

    result_open = runner.invoke(app, ["report", "--open", str(tmp_path)])
    assert result_open.exit_code == 0, result_open.output
    assert opened == [report_path.resolve().as_uri()]


def test_cli_report_errors_when_findings_missing(tmp_path: Path) -> None:
    result = runner.invoke(app, ["report", str(tmp_path)])
    assert result.exit_code == SCAN_ERROR
    assert "writeskew scan" in result.output
