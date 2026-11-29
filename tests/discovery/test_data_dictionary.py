"""Unit tests for task S4-A-05: Data dictionary (course/report/05b-data-dictionary.md).

Verifies that every data store, every data flow on DFD Levels 0, 1, and 2,
and every core contract model from `src/writeskew/core/models.py` has a complete
entry in the data dictionary.
"""

import random
import re
from pathlib import Path

import pytest

REPORT_PATH = Path("course/report/05b-data-dictionary.md")
CORE_MODELS_PATH = Path("src/writeskew/core/models.py")

EXPECTED_STORES = [
    "D1",
    "D2",
    "D3",
    "D4",
    "D1.1",
    "D1.2",
]

EXPECTED_LEVEL_0_FLOWS = [
    "CLI Command & Options",
    "Terminal Summary, Exit Code (0/1), HTML Report, Generated Pytest File",
    "MCP Tool Invocation",
    "Tool Results & Structured Findings JSON",
    "Dry-Run Probes & Last-Byte Synchronized Bursts (HTTP)",
    "HTTP Responses & In-App SQL Traces",
    "Catalog Queries, Boundary Seeding SQL, Snapshot / Restore Commands (ws_snap_*)",
    "Catalog Metadata (PK, FK, unique indexes), Normalized Row Counts & Numeric Sums",
    "Pull Request Trigger & Workflow Job Invocation",
    "Binary Gate Pass/Fail Result & Exit Code (0/1)",
]

EXPECTED_LEVEL_1_FLOWS = [
    "list[Target] & boundary_plan",
    "list[HttpRequest] (serial & burst)",
    "Run pair (serial & burst)",
    "list[Finding] (WS-001..)",
    "ScanReport / findings",
    "SqlEvents via hook",
    "RequestTrace",
    "worst-burst SqlEvents",
    "snapshot()",
    "restore()",
    "targets/routes",
    "identity modes",
    "report options",
    "Report HTML, Terminal, Pytest",
    "JSON-RPC Tool Results",
    "Exit Code 0/1 & Gate Status",
    "pg_catalog queries",
    "burst HTTP requests",
]

EXPECTED_LEVEL_2_FLOWS = [
    "GET /openapi.json schema",
    "list[Route]",
    "data-changing Route records",
    "Route metadata (Idempotency-Key headers)",
    "pg_catalog schema & constraint records",
    "Catalog",
    "Catalog (foreign_keys, unique_indexes)",
    "Dry-run probe HTTP request",
    "stream SqlEvent JSON lines",
    "list[RequestTrace] (events, call_site, skip_reason)",
    "list[Target] & boundary_plan (checked_columns, call_site, bug_class)",
]

EXPECTED_CORE_MODELS = [
    "Route",
    "CallSite",
    "SqlEvent",
    "RequestTrace",
    "Target",
    "Boundary",
    "SeedPlan",
    "HttpRequest",
    "NormalizedState",
    "Run",
    "Difference",
    "Rate",
    "TimelineEvent",
    "Finding",
    "ScanReport",
]


@pytest.fixture(scope="module")
def dictionary_text() -> str:
    assert REPORT_PATH.exists(), f"Missing data dictionary file at {REPORT_PATH}"
    content = REPORT_PATH.read_text(encoding="utf-8")
    assert len(content) > 1000, "Data dictionary file is too short"
    return content


def test_data_dictionary_file_exists(dictionary_text: str) -> None:
    """Verifies that course/report/05b-data-dictionary.md exists and has valid title."""
    assert "# 5. System Design Models" in dictionary_text
    assert "## 5.2 Data Dictionary" in dictionary_text


def test_all_data_stores_present(dictionary_text: str) -> None:
    """Every data store across DFD Level 1 and 2 (D1, D2, D3, D4, D1.1, D1.2) has an entry."""
    for store in EXPECTED_STORES:
        assert f"**{store}**" in dictionary_text, f"Missing data store: {store}"


def test_all_level_0_flows_present(dictionary_text: str) -> None:
    """Every Level 0 boundary data flow has a documented entry in Table 5.3."""
    for flow in EXPECTED_LEVEL_0_FLOWS:
        assert f"`{flow}`" in dictionary_text, f"Missing Level 0 flow: {flow}"


def test_all_level_1_flows_present(dictionary_text: str) -> None:
    """Every Level 1 pipeline data flow has a documented entry in Table 5.4."""
    for flow in EXPECTED_LEVEL_1_FLOWS:
        assert f"`{flow}`" in dictionary_text, f"Missing Level 1 flow: {flow}"


def test_all_level_2_flows_present(dictionary_text: str) -> None:
    """Every Level 2 discovery data flow has a documented entry in Table 5.5."""
    for flow in EXPECTED_LEVEL_2_FLOWS:
        assert f"`{flow}`" in dictionary_text, f"Missing Level 2 flow: {flow}"


def test_all_core_models_defined(dictionary_text: str) -> None:
    """Every core domain model in src/writeskew/core/models.py has a definition table."""
    for model_name in EXPECTED_CORE_MODELS:
        # Each model must have a section or table definition
        pattern = rf"#### \d+\. {model_name}"
        match = re.search(pattern, dictionary_text)
        assert match is not None, f"Missing definition for core model: {model_name}"


def test_random_five_level_1_flows_check(dictionary_text: str) -> None:
    """Task check command: Pick 5 flows on the Level 1 DFD at random; each is in the dictionary."""
    rng = random.Random(42)
    sample_flows = rng.sample(EXPECTED_LEVEL_1_FLOWS, 5)
    for flow in sample_flows:
        assert f"`{flow}`" in dictionary_text, f"Sampled flow '{flow}' missing from dictionary"
