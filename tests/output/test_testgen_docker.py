"""Docker integration tests for generated pytest regression tests (FR-24, S3-D-01)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from writeskew.core.models import (
    Boundary,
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

GENERATED_MATRIX: tuple[tuple[str, Finding], ...] = (
    (
        "bookshop",
        WS001.model_copy(update={"n": 2}),
    ),
    (
        "bookshop",
        Finding(
            id="WS-002",
            route="POST /signup",
            bug_class=BugClass.DUPLICATE_CREATION,
            level=EvidenceLevel.REPRODUCED,
            rate=Rate(violations=2, bursts=2),
            n=2,
            identity=IdentityMode.SAME_USER,
            boundary=[],
            serial=NormalizedState(metrics={"users.count": 51, "users.email.dupes": 0}),
            worst_burst=NormalizedState(metrics={"users.count": 52, "users.email.dupes": 1}),
            differences=[
                Difference(metric="users.count", serial=51, burst=52),
                Difference(metric="users.email.dupes", serial=0, burst=1),
            ],
            headline="2 requests at once. One at a time: 51 rows. At once: 52 rows.",
        ),
    ),
    (
        "bookshop",
        Finding(
            id="WS-003",
            route="POST /wallet/deposit",
            bug_class=BugClass.LOST_UPDATE,
            level=EvidenceLevel.REPRODUCED,
            rate=Rate(violations=2, bursts=2),
            n=2,
            identity=IdentityMode.SAME_USER,
            boundary=[Boundary(table="wallets", where={"user_id": 1}, set={"balance": 100})],
            serial=NormalizedState(metrics={"wallets.balance.sum": 200}),
            worst_burst=NormalizedState(metrics={"wallets.balance.sum": 150}),
            differences=[Difference(metric="wallets.balance.sum", serial=200, burst=150)],
            headline="2 deposits at once. One at a time: +100. At once: +50.",
        ),
    ),
    (
        "couponshop",
        Finding(
            id="WS-001",
            route="POST /coupons/redeem",
            bug_class=BugClass.LIMIT_OVERRUN,
            level=EvidenceLevel.REPRODUCED,
            rate=Rate(violations=2, bursts=2),
            n=2,
            identity=IdentityMode.SAME_USER,
            boundary=[
                Boundary(table="coupons", where={"code": "WS-COUPON-01"}, set={"used": False})
            ],
            serial=NormalizedState(metrics={"redemptions.count": 1}),
            worst_burst=NormalizedState(metrics={"redemptions.count": 2}),
            differences=[Difference(metric="redemptions.count", serial=1, burst=2)],
            headline="1 coupon, 2 buyers at once. One at a time: 1 redemption. At once: 2.",
        ),
    ),
    (
        "couponshop",
        Finding(
            id="WS-002",
            route="POST /payments",
            bug_class=BugClass.RETRY_DUPLICATION,
            level=EvidenceLevel.REPRODUCED,
            rate=Rate(violations=2, bursts=2),
            n=2,
            identity=IdentityMode.SAME_USER,
            boundary=[],
            serial=NormalizedState(metrics={"stub.payments.calls": 1}),
            worst_burst=NormalizedState(metrics={"stub.payments.calls": 2}),
            differences=[Difference(metric="stub.payments.calls", serial=1, burst=2)],
            headline="2 retries at once. One at a time: 1 call. At once: 2 calls.",
        ),
    ),
    (
        "couponshop",
        Finding(
            id="WS-003",
            route="POST /points/add",
            bug_class=BugClass.LOST_UPDATE,
            level=EvidenceLevel.REPRODUCED,
            rate=Rate(violations=2, bursts=2),
            n=2,
            identity=IdentityMode.SAME_USER,
            boundary=[Boundary(table="accounts", where={"id": 1}, set={"points": 100})],
            serial=NormalizedState(metrics={"accounts.points.sum": 150}),
            worst_burst=NormalizedState(metrics={"accounts.points.sum": 125}),
            differences=[Difference(metric="accounts.points.sum", serial=150, burst=125)],
            headline="2 updates at once. One at a time: 150 points. At once: 125 points.",
        ),
    ),
)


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


def test_generated_matrix_planted_fails_and_clean_passes(tmp_path: Path) -> None:
    """Every generated test for bookshop & couponshop fails on planted and passes on clean (3x)."""
    for app_name in ("bookshop", "couponshop"):
        app_findings = [f for name, f in GENERATED_MATRIX if name == app_name]
        gen_dir = tmp_path / app_name
        test_files = [write_test(finding, gen_dir, attempts=10, n=2) for finding in app_findings]

        for twin, expected_rc in (("planted", 1), ("clean", 0)):
            app_dir = REPO_ROOT / "racebench" / "apps" / app_name / twin
            env = {**os.environ, "WRITESKEW_APP_DIR": str(app_dir)}
            for run_idx in range(1, 4):
                proc = subprocess.run(
                    [sys.executable, "-m", "pytest", *[str(p) for p in test_files], "-v"],
                    cwd=gen_dir,
                    env=env,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                output = proc.stdout + proc.stderr
                assert proc.returncode == expected_rc, (
                    f"{app_name}/{twin} run {run_idx} exited {proc.returncode} "
                    f"(expected {expected_rc}):\n{output}"
                )
                expected_outcome = "FAILED" if twin == "planted" else "PASSED"
                for path in test_files:
                    assert f"{path.name}::" in output
                    assert f"{expected_outcome}" in output
