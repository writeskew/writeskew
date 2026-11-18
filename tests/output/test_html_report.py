"""HTML report rendering and `writeskew report` CLI (S2-D-01)."""

from __future__ import annotations

import re
import webbrowser
from pathlib import Path

import pytest
from typer.testing import CliRunner

from writeskew.cli import SCAN_ERROR, app
from writeskew.core.models import Boundary, BugClass, Difference, EvidenceLevel, Rate, ScanReport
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


def test_findings_render_reproduced_before_suspected() -> None:
    base = REPORT.findings[0]
    suspected = base.model_copy(
        update={
            "id": "WS-001",
            "route": "POST /suspected",
            "level": EvidenceLevel.SUSPECTED,
            "rate": Rate(violations=1, bursts=10),
        }
    )
    reproduced = base.model_copy(
        update={
            "id": "WS-002",
            "route": "POST /reproduced",
            "level": EvidenceLevel.REPRODUCED,
            "rate": Rate(violations=2, bursts=2),
        }
    )
    html = html_report.render(REPORT.model_copy(update={"findings": [suspected, reproduced]}))
    table_body = html.split("<tbody>", 1)[1].split("</tbody>", 1)[0]
    assert table_body.index("WS-002") < table_body.index("WS-001")
    assert html.index('id="ws-002"') < html.index('id="ws-001"')
    assert 'href="#ws-002"' in html.split("<main>", 1)[0]


def test_skipped_and_nondeterministic_routes_render_with_reasons() -> None:
    report = REPORT.model_copy(
        update={
            "nondeterministic": ["POST /lottery"],
            "skipped": {"DELETE /books/{id}": "needs auth: add [auth]"},
        }
    )
    html = html_report.render(report)
    assert "POST /lottery" in html
    assert "Skipped" in html
    assert "DELETE /books/{id}" in html
    assert "needs auth: add [auth]" in html


def test_lost_update_boundary_without_set_and_duplicate_creation_column() -> None:
    base = REPORT.findings[0]
    lost = base.model_copy(
        update={
            "id": "WS-001",
            "route": "POST /wallet/deposit",
            "bug_class": BugClass.LOST_UPDATE,
            "boundary": [
                Boundary(
                    table="wallets",
                    where={"user_id": 1},
                    set={},
                    reason="lost update: wallets.balance for user_id=1 started at 100; no limit",
                )
            ],
            "read_sql": "SELECT balance FROM wallets WHERE user_id = %(uid)s",
            "write_sql": "UPDATE wallets SET balance = %(bal)s WHERE user_id = %(uid)s",
            "differences": [
                Difference(metric="wallets.balance.sum", serial=5020, burst=5002),
            ],
        }
    )
    dup = base.model_copy(
        update={
            "id": "WS-002",
            "route": "POST /signup",
            "bug_class": BugClass.DUPLICATE_CREATION,
            "boundary": [],
            "read_sql": "SELECT id FROM users WHERE email = %(email)s",
            "write_sql": "INSERT INTO users (name, email) VALUES (%(name)s, %(email)s)",
            "differences": [
                Difference(metric="users.count", serial=51, burst=53),
                Difference(metric="users.name.dupes", serial=0, burst=2),
                Difference(metric="users.email.dupes", serial=0, burst=2),
            ],
        }
    )
    html = html_report.render(REPORT.model_copy(update={"findings": [lost, dup]}))
    assert "set to <code></code>" not in html
    assert "Reads the balance" in html
    assert "Saves the new balance" in html
    assert "<code>users.email</code>" in html
