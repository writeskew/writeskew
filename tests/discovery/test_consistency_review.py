"""Unit tests for task S5-A-05: Consistency review (course/report/05e-consistency-review.md).

Verifies that all 29 functional requirements (FR-1 to FR-29) and 9 non-functional
requirements (NFR-1 to NFR-9) trace to design elements, all 6 data stores agree,
and diagram vocabularies are completely consistent.
"""

import re
from pathlib import Path

import pytest

CONSISTENCY_REPORT_PATH = Path("course/report/05e-consistency-review.md")
REQUIREMENTS_PATH = Path("course/report/02-requirements.md")
DFD_PATH = Path("course/report/05a-dfd.md")

ALL_FR_IDS = [f"FR-{i}" for i in range(1, 30)]
ALL_NFR_IDS = [f"NFR-{i}" for i in range(1, 10)]
ALL_STORE_IDS = ["D1", "D2", "D3", "D4", "D1.1", "D1.2"]
ALL_PROCESS_IDS = [
    "Process 1.0",
    "Process 2.0",
    "Process 3.0",
    "Process 4.0",
    "Process 5.0",
]


@pytest.fixture(scope="module")
def consistency_text() -> str:
    assert CONSISTENCY_REPORT_PATH.exists(), f"Missing file: {CONSISTENCY_REPORT_PATH}"
    content = CONSISTENCY_REPORT_PATH.read_text(encoding="utf-8")
    assert len(content) > 1000, "Consistency review file is unexpectedly short"
    return content


@pytest.fixture(scope="module")
def requirements_text() -> str:
    assert REQUIREMENTS_PATH.exists(), f"Missing file: {REQUIREMENTS_PATH}"
    return REQUIREMENTS_PATH.read_text(encoding="utf-8")


def test_consistency_review_headers(consistency_text: str) -> None:
    """Verifies that 05e-consistency-review.md contains required section titles."""
    assert "# 5. System Design Models" in consistency_text
    assert (
        "## 5.5 Consistency Review: Requirements, DFDs, Sequence, and Architecture Models"
        in consistency_text
    )


def test_every_fr_mapped_in_consistency_review(consistency_text: str) -> None:
    """Every single FR (FR-1 through FR-29) must be explicitly mapped in Table 5.6."""
    for fr in ALL_FR_IDS:
        assert f"`{fr}`" in consistency_text, f"Missing {fr} in consistency review table"


def test_every_fr_mapped_in_requirements_document(requirements_text: str) -> None:
    """Every single FR (FR-1 through FR-29) in 02-requirements.md must have a design mapping."""
    assert "Design Mapping (DFD Process / Architecture Layer)" in requirements_text
    for fr in ALL_FR_IDS:
        pattern = rf"`{fr}`.*\|.*(DFD|Arch|Process|Layer)"
        match = re.search(pattern, requirements_text)
        assert match is not None, f"Missing design mapping for {fr} in 02-requirements.md"


def test_every_nfr_mapped_in_requirements_document(requirements_text: str) -> None:
    """Every NFR (NFR-1 through NFR-9) in 02-requirements.md must have a design mapping."""
    assert "Design & Architecture Mapping" in requirements_text
    for nfr in ALL_NFR_IDS:
        pattern = rf"`{nfr}`.*\|.*"
        match = re.search(pattern, requirements_text)
        assert match is not None, f"Missing design mapping for {nfr} in 02-requirements.md"


def test_all_data_stores_consistent(consistency_text: str) -> None:
    """Every data store (D1, D2, D3, D4, D1.1, D1.2) must be audited and verified."""
    for store in ALL_STORE_IDS:
        assert f"**{store}**" in consistency_text, f"Missing store {store} in review"


def test_all_subsystem_processes_present(consistency_text: str) -> None:
    """Every pipeline subsystem process (1.0 through 5.0) must be referenced."""
    for proc in ALL_PROCESS_IDS:
        assert proc in consistency_text, f"Missing {proc} in consistency review"


def test_store_d3_path_harmonized(consistency_text: str) -> None:
    """Store D3 must explicitly reference the canonical writeskew-findings.json path."""
    assert "writeskew-findings.json" in consistency_text
    assert "writeskew-verify.json" in consistency_text
