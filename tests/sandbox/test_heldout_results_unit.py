"""Unit tests for the published RaceBench held-out measurement report (S5-B-01)."""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
HELDOUT_REPORT = REPO_ROOT / "racebench" / "results" / "2026-11-30-heldout.md"
ROOT_README = REPO_ROOT / "README.md"
RACEBENCH_README = REPO_ROOT / "racebench" / "README.md"


def test_heldout_report_exists_and_contains_required_metrics() -> None:
    assert HELDOUT_REPORT.is_file(), f"Missing held-out results file: {HELDOUT_REPORT}"
    text = HELDOUT_REPORT.read_text(encoding="utf-8")

    # Frozen detection commit SHA recorded
    assert re.search(r"\b[0-9a-f]{40}\b", text), "Missing 40-char frozen commit SHA"
    assert "ef3eb7912b2d58660b7b81418ab7a9f25526ee0a" in text

    # All four bug classes and core PRD metrics present
    for required in (
        "limit_overrun",
        "duplicate_creation",
        "lost_update",
        "retry_duplication",
        "False alarms",
        "Attribution",
        "Stability",
        "33.2s",
    ):
        assert required in text, f"Missing {required!r} in held-out report"


def test_heldout_report_does_not_leak_code_or_routes() -> None:
    text = HELDOUT_REPORT.read_text(encoding="utf-8")

    # Must not reveal held-out source file paths/lines or HTTP route endpoints
    assert not re.search(r"\b[\w/]+\.py:\d+\b", text), "Held-out file:line leaked in report"
    assert not re.search(r"\b(GET|POST|PUT|PATCH|DELETE)\s+/", text), (
        "Held-out HTTP route leaked in report"
    )


def test_readmes_reference_heldout_metrics() -> None:
    root_text = ROOT_README.read_text(encoding="utf-8")
    assert "racebench/results/2026-11-30-heldout.md" in root_text
    assert "Recall per class" in root_text
    assert "False alarms" in root_text
    assert "75.0%" in root_text

    rb_text = RACEBENCH_README.read_text(encoding="utf-8")
    assert "results/2026-11-30-heldout.md" in rb_text
    assert "ef3eb79" in rb_text
