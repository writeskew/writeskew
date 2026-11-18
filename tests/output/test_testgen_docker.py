"""Docker integration tests for generated pytest regression tests (FR-24, S3-D-01)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from writeskew.core.models import (
    BugClass,
    Difference,
    EvidenceLevel,
    Finding,
    IdentityMode,
    NormalizedState,
    Rate,
)
from writeskew.output.testgen import write_test

pytestmark = pytest.mark.docker

REPO_ROOT = Path(__file__).resolve().parents[2]
BOOKSHOP_PLANTED_DIR = REPO_ROOT / "racebench" / "apps" / "bookshop" / "planted"
FIXTURES = REPO_ROOT / "tests" / "fixtures"
WS001 = Finding.model_validate_json((FIXTURES / "finding_ws001.json").read_text(encoding="utf-8"))


def test_generated_ws001_fails_on_planted_and_starts_sandbox_once(tmp_path: Path) -> None:
    """Generate WS-001 (and a second test) and run both against planted bookshop in one session."""
    ws001 = WS001.model_copy(update={"n": 2})
    ws002 = Finding(
        id="WS-002",
        route="POST /signup",
        bug_class=BugClass.DUPLICATE_CREATION,
        level=EvidenceLevel.REPRODUCED,
        rate=Rate(violations=2, bursts=2),
        n=2,
        identity=IdentityMode.SAME_USER,
        boundary=[],
        serial=NormalizedState(metrics={"users.count": 51}),
        worst_burst=NormalizedState(metrics={"users.count": 52}),
        differences=[Difference(metric="users.count", serial=51, burst=52)],
        headline="2 requests at once. One at a time: 51 rows in users. At once: 52 rows.",
    )

    test1 = write_test(
        ws001,
        tmp_path,
        request=("POST", "/checkout", {"book_id": 7, "qty": 1}),
        attempts=10,
        n=2,
    )
    test2 = write_test(
        ws002,
        tmp_path,
        request=("POST", "/signup", {"email": "ws-generated@example.com", "name": "gen"}),
        attempts=3,
        n=2,
    )

    lifecycle_file = tmp_path / "lifecycle.json"
    conftest = tmp_path / "tests" / "writeskew" / "conftest.py"
    conftest.write_text(
        f"""
import json
from pathlib import Path
from writeskew.sandbox.compose import DockerSandbox

COUNTS = {{"up": 0, "down": 0}}
LIFECYCLE = Path({str(lifecycle_file)!r})
_orig_up = DockerSandbox.up
_orig_down = DockerSandbox.down

def _tracked_up(self):
    COUNTS["up"] += 1
    LIFECYCLE.write_text(json.dumps(COUNTS))
    return _orig_up(self)

def _tracked_down(self):
    COUNTS["down"] += 1
    LIFECYCLE.write_text(json.dumps(COUNTS))
    return _orig_down(self)

DockerSandbox.up = _tracked_up
DockerSandbox.down = _tracked_down
""",
        encoding="utf-8",
    )

    env = {**os.environ, "WRITESKEW_APP_DIR": str(BOOKSHOP_PLANTED_DIR)}
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", str(test1), str(test2), "-v"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    output = proc.stdout + proc.stderr
    assert proc.returncode == 1, output
    assert "test_ws_001_checkout.py::test_ws_001_checkout FAILED" in output
    assert "of 10 bursts" in output
    assert "test_ws_002_signup.py::test_ws_002_signup" in output

    counts = json.loads(lifecycle_file.read_text(encoding="utf-8"))
    assert counts == {"up": 1, "down": 1}
