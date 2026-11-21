# ruff: noqa: E402
"""Unit tests for racebench/measure.py metrics runner (Lane B, S4-B-02).

Runs completely in memory without Docker.
"""

from __future__ import annotations

import sys
from datetime import UTC, datetime
from pathlib import Path

# Ensure repository root is on sys.path for racebench imports
_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

import pytest
import yaml

from racebench.measure import (
    check_site_match,
    evaluate_app,
    format_markdown_report,
    load_bugs_yaml,
    main,
    normalize_site,
    resolve_app_dirs,
    run_suite,
)
from writeskew.core.config import Config
from writeskew.core.models import (
    AppInfo,
    BugClass,
    CallSite,
    EvidenceLevel,
    Finding,
    IdentityMode,
    NormalizedState,
    Rate,
    ScanReport,
)


def _make_dummy_finding(
    route: str,
    bug_class: BugClass,
    level: EvidenceLevel = EvidenceLevel.REPRODUCED,
    read_file: str = "app/checkout.py",
    read_line: int = 23,
    write_file: str = "app/checkout.py",
    write_line: int = 37,
) -> Finding:
    return Finding(
        id="WS-001",
        route=route,
        bug_class=bug_class,
        level=level,
        rate=Rate(violations=2, bursts=2),
        n=2,
        identity=IdentityMode.SAME_USER,
        boundary=[],
        serial=NormalizedState(metrics={}),
        worst_burst=NormalizedState(metrics={}),
        differences=[],
        read_site=CallSite(file=read_file, line=read_line, function="handler"),
        write_site=CallSite(file=write_file, line=write_line, function="handler"),
        headline="Test headline",
    )


def _make_dummy_report(findings: list[Finding], duration_s: float = 5.0) -> ScanReport:
    return ScanReport(
        tool_version="0.0.1.dev0",
        app=AppInfo(name="test_app", stack="FastAPI, SQLAlchemy 2, PostgreSQL"),
        started_at=datetime.now(UTC),
        duration_s=duration_s,
        routes_total=len(findings),
        routes_changing_data=len(findings),
        targets=len(findings),
        findings=findings,
    )


def test_site_match_exact_and_normalized_slashes() -> None:
    assert check_site_match("app/checkout.py:23", "app/checkout.py:23")
    assert check_site_match("app\\checkout.py:23", "app/checkout.py:23")
    assert check_site_match("./app/checkout.py:23", "app/checkout.py:23")
    assert not check_site_match("app/checkout.py:23", "app/other.py:23")
    assert not check_site_match("", "app/checkout.py:23")


def test_site_match_adjacent_lines_in_same_file() -> None:
    # Mutation line 29 vs commit line 37 in app/checkout.py (diff 8)
    assert check_site_match("app/checkout.py:29", "app/checkout.py:37")
    assert check_site_match("app/checkout.py:35", "app/checkout.py:37")
    # Diff > 8 should fail
    assert not check_site_match("app/checkout.py:10", "app/checkout.py:37")


def test_normalize_site_handles_none_and_callsite() -> None:
    assert normalize_site(None) == ""
    site = CallSite(file="app\\routers\\transfers.py", line=29, function="transfer")
    assert normalize_site(site) == "app/routers/transfers.py:29"


def test_load_bugs_yaml(tmp_path: Path) -> None:
    yaml_content = {
        "bugs": [
            {
                "route": "POST /checkout",
                "class": "limit_overrun",
                "read": "app/checkout.py:23",
                "write": "app/checkout.py:37",
            }
        ]
    }
    (tmp_path / "bugs.yaml").write_text(yaml.dump(yaml_content), encoding="utf-8")
    bugs = load_bugs_yaml(tmp_path)
    assert len(bugs) == 1
    assert bugs[0].route == "POST /checkout"
    assert bugs[0].bug_class == "limit_overrun"
    assert bugs[0].read_target == "app/checkout.py:23"
    assert bugs[0].write_target == "app/checkout.py:37"

    # Non-existent returns empty
    assert load_bugs_yaml(tmp_path / "nonexistent") == []


def test_resolve_app_dirs_filters_valid_twins(tmp_path: Path) -> None:
    app1 = tmp_path / "app1"
    (app1 / "planted").mkdir(parents=True)
    (app1 / "clean").mkdir(parents=True)

    app2 = tmp_path / "app2"
    app2.mkdir()  # no planted/clean

    resolved = resolve_app_dirs([str(tmp_path / "*")])
    assert len(resolved) == 1
    assert resolved[0].name == "app1"


def test_evaluate_app_with_mock_scanner(tmp_path: Path) -> None:
    planted_dir = tmp_path / "planted"
    clean_dir = tmp_path / "clean"
    planted_dir.mkdir(parents=True)
    clean_dir.mkdir(parents=True)

    bugs = {
        "bugs": [
            {
                "route": "POST /checkout",
                "class": "limit_overrun",
                "read": "app/checkout.py:23",
                "write": "app/checkout.py:37",
            }
        ]
    }
    (planted_dir / "bugs.yaml").write_text(yaml.dump(bugs), encoding="utf-8")
    (clean_dir / "bugs.yaml").write_text("bugs: []", encoding="utf-8")

    planted_finding = _make_dummy_finding(
        route="POST /checkout",
        bug_class=BugClass.LIMIT_OVERRUN,
        level=EvidenceLevel.REPRODUCED,
        read_line=23,
        write_line=37,
    )

    def mock_scanner(path: Path, config: Config) -> ScanReport:
        if "planted" in str(path):
            return _make_dummy_report([planted_finding], duration_s=2.5)
        return _make_dummy_report([], duration_s=1.5)

    result = evaluate_app(tmp_path, planted_scans=3, clean_scans=1, scanner=mock_scanner)

    assert result.app_name == tmp_path.name
    assert len(result.planted_bugs) == 1
    assert len(result.planted_runs) == 3
    assert len(result.clean_runs) == 1
    assert result.clean_false_alarms == 0

    ev = result.bug_evaluations[0]
    assert ev.is_reproduced
    assert ev.runs_reproduced == [1, 2, 3]
    assert ev.both_correct
    assert ev.read_correct
    assert ev.write_correct


def test_suite_result_metrics_aggregation(tmp_path: Path) -> None:
    app1 = tmp_path / "app1"
    (app1 / "planted").mkdir(parents=True)
    (app1 / "clean").mkdir(parents=True)

    bugs1 = {
        "bugs": [
            {
                "route": "POST /checkout",
                "class": "limit_overrun",
                "read": "app/checkout.py:23",
                "write": "app/checkout.py:37",
            },
            {
                "route": "POST /signup",
                "class": "duplicate_creation",
                "read": "app/signup.py:21",
                "write": "app/signup.py:25",
            },
        ]
    }
    (app1 / "planted" / "bugs.yaml").write_text(yaml.dump(bugs1), encoding="utf-8")
    (app1 / "clean" / "bugs.yaml").write_text("bugs: []", encoding="utf-8")

    f1 = _make_dummy_finding("POST /checkout", BugClass.LIMIT_OVERRUN)
    f2 = _make_dummy_finding("POST /signup", BugClass.DUPLICATE_CREATION)

    def mock_scanner(path: Path, config: Config) -> ScanReport:
        if "planted" in str(path):
            return _make_dummy_report([f1, f2], duration_s=3.0)
        return _make_dummy_report([], duration_s=2.0)

    suite = run_suite([app1], planted_scans=3, clean_scans=1, scanner=mock_scanner, verbose=False)

    assert suite.total_planted == 2
    assert suite.total_reproduced == 2
    assert suite.overall_recall_pct == 100.0
    assert suite.total_false_alarms == 0
    assert suite.stability_rate_pct == 100.0

    repro, tot, pct = suite.recall_for_class("limit_overrun")
    assert (repro, tot, pct) == (1, 1, 100.0)

    repro, tot, pct = suite.recall_for_class("duplicate_creation")
    assert (repro, tot, pct) == (1, 1, 100.0)

    # Markdown report formatting check
    md = format_markdown_report(suite, "2026-11-21")
    assert "# RaceBench Measurement Report — 2026-11-21" in md
    assert "Overall Recall" in md
    assert "False Alarms" in md
    assert "Stability" in md
    assert "POST /checkout" in md


def test_main_cli_returns_nonzero_on_false_alarm(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app_dir = tmp_path / "dummy_app"
    (app_dir / "planted").mkdir(parents=True)
    (app_dir / "clean").mkdir(parents=True)
    (app_dir / "planted" / "bugs.yaml").write_text("bugs: []", encoding="utf-8")
    (app_dir / "clean" / "bugs.yaml").write_text("bugs: []", encoding="utf-8")

    # Mock scanner to return a false alarm on clean
    alarm_finding = _make_dummy_finding("POST /clean_race", BugClass.LIMIT_OVERRUN)

    def mock_alarm_scanner(path: Path, config: Config) -> ScanReport:
        if "clean" in str(path):
            return _make_dummy_report([alarm_finding])
        return _make_dummy_report([])

    monkeypatch.setattr("racebench.measure.default_scanner", mock_alarm_scanner)

    out_file = tmp_path / "test-results.md"
    exit_code = main(["--apps", str(app_dir), "--out", str(out_file), "--quiet"])
    assert exit_code == 1
    assert out_file.exists()
    assert "ALARM" in out_file.read_text(encoding="utf-8")
