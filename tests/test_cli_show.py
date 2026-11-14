"""`writeskew show` and `terminal.render_finding` (S2-D-01)."""

from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from writeskew.cli import SCAN_ERROR, app
from writeskew.core.models import CallSite, ScanReport, TimelineEvent
from writeskew.output import json_report
from writeskew.output.terminal import render_finding

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "scan_report_bookshop.json"
REPORT = ScanReport.model_validate_json(FIXTURE.read_text(encoding="utf-8"))
runner = CliRunner()


def test_render_finding_includes_details_and_two_column_timeline() -> None:
    text = render_finding(REPORT.findings[0])
    assert "WS-001" in text
    assert "POST /checkout" in text
    assert "9 of 10 bursts" in text
    assert "1 copy in stock, 20 buyers at once." in text
    assert "app/checkout.py:23" in text
    assert "app/checkout.py:37" in text
    assert "orders.count: one at a time 1, at once 14" in text
    assert "buyer A" in text
    assert "buyer B" in text
    assert "|" in text


def test_render_finding_fits_100_columns_even_with_long_values() -> None:
    finding = REPORT.findings[0].model_copy(
        update={
            "headline": "A " + "very " * 25 + "long headline. One at a time: 1. At once: 2.",
            "read_sql": "SELECT " + ", ".join(f"col_{i}" for i in range(30)) + " FROM books",
            "timeline": [
                TimelineEvent(
                    t_ms=0.0,
                    request=0,
                    action="read",
                    detail="reads " + "x" * 60,
                    call_site=CallSite(file="app/very/long/module/path.py", line=123, function="f"),
                ),
                TimelineEvent(
                    t_ms=0.15,
                    request=1,
                    action="write",
                    detail="writes " + "y" * 60,
                    call_site=None,
                ),
            ],
        }
    )
    text = render_finding(finding)
    for line in text.splitlines():
        assert len(line) <= 100, f"line exceeds 100 chars ({len(line)}): {line!r}"


def test_cli_show_prints_finding_from_writeskew_dir(tmp_path: Path) -> None:
    out_dir = tmp_path / ".writeskew"
    out_dir.mkdir()
    json_report.write(REPORT, out_dir)

    result = runner.invoke(app, ["show", "ws-001", str(tmp_path)])
    assert result.exit_code == 0, result.output
    assert "WS-001" in result.output
    assert "buyer A" in result.output
    assert "buyer B" in result.output
    for line in result.output.splitlines():
        assert len(line) <= 100


def test_cli_show_errors_for_unknown_finding_or_missing_file(tmp_path: Path) -> None:
    missing = runner.invoke(app, ["show", "WS-001", str(tmp_path)])
    assert missing.exit_code == SCAN_ERROR

    out_dir = tmp_path / ".writeskew"
    out_dir.mkdir()
    json_report.write(REPORT, out_dir)

    unknown = runner.invoke(app, ["show", "WS-999", str(tmp_path)])
    assert unknown.exit_code == SCAN_ERROR
    assert "not found" in unknown.output
