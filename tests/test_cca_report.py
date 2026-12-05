"""Unit tests for task S5-D-05: CCA report PDF, conclusion, and README team/tools."""

from __future__ import annotations

import importlib.util
import re
import sys
import zlib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
REPORT_DIR = ROOT / "course" / "report"
CONCLUSION_PATH = REPORT_DIR / "08-conclusion.md"
BUILD_PDF_PATH = REPORT_DIR / "build_pdf.py"
PDF_PATH = REPORT_DIR / "writeskew-cca-report.pdf"
README_PATH = ROOT / "README.md"


def _load_build_pdf():  # type: ignore[no-untyped-def]
    spec = importlib.util.spec_from_file_location("build_pdf", BUILD_PDF_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["build_pdf"] = module
    spec.loader.exec_module(module)
    return module


def _extract_pdf_uris(pdf_bytes: bytes) -> set[str]:
    uris = {
        m.decode("latin-1", errors="replace") for m in re.findall(rb"/URI\s*\(([^)]+)\)", pdf_bytes)
    }
    for match in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", pdf_bytes, re.S):
        try:
            decompressed = zlib.decompress(match.group(1))
        except zlib.error:
            continue
        for uri in re.findall(rb"/URI\s*\(([^)]+)\)", decompressed):
            uris.add(uri.decode("latin-1", errors="replace"))
    return uris


def test_conclusion_section_exists_and_links_limitations_and_references() -> None:
    assert CONCLUSION_PATH.is_file()
    text = CONCLUSION_PATH.read_text(encoding="utf-8")
    assert "# 8. Conclusion, Limitations, and References" in text
    assert "## 8.1 Summary of Achievements" in text
    assert "## 8.2 Known Limitations and Future Work" in text
    assert "## 8.3 References" in text
    assert "docs/limitations.md" in text
    assert "racebench/results/2026-11-30-heldout.md" in text


def test_build_html_assembles_all_eight_sections_and_twenty_figures() -> None:
    pytest.importorskip("markdown", reason="needs the docs group")
    mod = _load_build_pdf()
    html_text = mod.build_html()
    assert 'id="sec-1"' in html_text
    assert 'id="sec-2"' in html_text
    assert 'id="sec-3"' in html_text
    assert 'id="sec-4"' in html_text
    assert 'id="sec-5"' in html_text
    assert 'id="sec-6"' in html_text
    assert 'id="sec-7"' in html_text
    assert 'id="sec-8"' in html_text

    for fig_id in (
        "fig-3-1",
        "fig-4-1",
        "fig-4-2",
        "fig-5-1",
        "fig-5-2",
        "fig-5-3",
        "fig-5-3a",
        "fig-5-3b",
        "fig-5-4",
        *(f"fig-6-{i}" for i in range(1, 12)),
    ):
        assert f'id="{fig_id}"' in html_text, f"Missing figure {fig_id}"

    assert mod.GITHUB_REPO_URL in html_text
    assert mod.JIRA_BOARD_URL in html_text
    assert "|---|" not in html_text


def test_all_eleven_evidence_screenshots_exist_and_links_resolve() -> None:
    evidence_dir = ROOT / "course" / "evidence"
    expected_files = (
        "jira-board.png",
        "jira-backlog.png",
        "jira-timeline.png",
        "jira-sprint-2-burndown.png",
        "jira-sprint-3-burndown.png",
        "jira-sprint-report.png",
        "github-repo-home.png",
        "github-tree.png",
        "github-commits.png",
        "github-reviewed-pr.png",
        "github-ci-checks.png",
    )
    for name in expected_files:
        path = evidence_dir / name
        assert path.is_file(), f"Missing evidence screenshot: {path}"
        assert path.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n", f"Invalid PNG header: {path}"

    mod = _load_build_pdf()
    for rel_path in mod.SECTION_ANCHORS:
        src = ROOT / rel_path
        assert src.is_file(), f"Missing report source file: {src}"
        mod._rewrite_links(src.read_text(encoding="utf-8"), src)


def test_cca_report_pdf_exists_and_has_valid_links() -> None:
    assert PDF_PATH.is_file(), f"Missing assembled PDF: {PDF_PATH}"
    pdf_bytes = PDF_PATH.read_bytes()
    assert pdf_bytes.startswith(b"%PDF-")
    assert len(pdf_bytes) > 500_000

    uris = _extract_pdf_uris(pdf_bytes)
    assert not any(u.startswith("file://") for u in uris), f"Found local file:// URIs: {uris}"
    assert "https://github.com/writeskew/writeskew" in uris
    assert "https://smrafi405.atlassian.net/jira/software/projects/SKEW/boards/1" in uris
    assert "https://pypi.org/project/writeskew/" in uris


def test_readme_has_team_and_tools_sections() -> None:
    text = README_PATH.read_text(encoding="utf-8")
    assert "## Team" in text
    assert "## Tools" in text
    for member in ("Mustaqeem-Rafi", "theo-73", "Pawanrudupa", "Javeria-taj"):
        assert member in text, f"Missing member {member} in README.md"
    assert "https://smrafi405.atlassian.net/jira/software/projects/SKEW/boards/1" in text
    assert "https://github.com/writeskew/writeskew" in text
    assert ".github/workflows/ci.yml" in text
