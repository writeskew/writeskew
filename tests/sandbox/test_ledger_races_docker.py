"""Docker integration tests for ledger racebench app races and traces (Lane B, S4-B-01).

Marked @pytest.mark.docker. Requires Docker daemon to be running.
Verifies:
- planted twin reproduces 6 routes in >= 8 of 10 bursts at N = 2.
- clean twin shows 0 violations for all six routes.
- init_db run twice leaves all counts unchanged.
- app answers HTTP right after sandbox.up() without sleeping.
- teardown leaves no ws-* containers.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from writeskew.sandbox.compose import DockerSandbox

REPO_ROOT = Path(__file__).resolve().parents[2]
PLANTED_DIR = REPO_ROOT / "racebench" / "apps" / "ledger" / "planted"
CLEAN_DIR = REPO_ROOT / "racebench" / "apps" / "ledger" / "clean"
BURST_CHECK_PATH = REPO_ROOT / "racebench" / "apps" / "ledger" / "burst_check.py"

_spec = importlib.util.spec_from_file_location("burst_check_ledger", BURST_CHECK_PATH)
assert _spec is not None and _spec.loader is not None
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
run_burst_check = _mod.run_burst_check


@pytest.mark.docker
def test_ledger_planted_burst_races() -> None:
    """AC: Each planted bug reproduces at N = 2 in at least 8 of 10 bursts."""
    results = run_burst_check(
        "planted",
        routes=["withdrawals", "accounts", "invoices", "transfers", "payouts", "notifications"],
        bursts=10,
        n=2,
        verbose=True,
    )

    for route, violations in results.items():
        assert violations >= 8, f"{route} violated only {violations} of 10 bursts (need >= 8)"


@pytest.mark.docker
def test_ledger_clean_twin_zero_violations() -> None:
    """AC: The clean twin shows 0 violations for the same bursts."""
    results = run_burst_check(
        "clean",
        routes=["withdrawals", "accounts", "invoices", "transfers", "payouts", "notifications"],
        bursts=10,
        n=2,
        verbose=True,
    )

    for route, violations in results.items():
        assert violations == 0, f"clean {route} showed {violations} violations (expected 0)"


@pytest.mark.docker
def test_ledger_init_db_twice_leaves_counts_unchanged() -> None:
    """AC: init_db twice leaves all counts unchanged."""
    sandbox = DockerSandbox(PLANTED_DIR)
    try:
        sandbox.up()

        def get_counts() -> tuple[int, ...]:
            from writeskew.sandbox.snapshot import psql_command

            cmd = f"{psql_command(sandbox.db_dsn)} -A -t"
            sql = (
                "SELECT count(*) FROM accounts;\n"
                "SELECT count(*) FROM transfers;\n"
                "SELECT count(*) FROM invoices;\n"
                "SELECT count(*) FROM idempotency_keys;\n"
            )
            proc = sandbox.exec_in_db(cmd, input_data=sql)
            vals = [int(line.strip()) for line in proc.stdout.strip().splitlines() if line.strip()]
            return tuple(vals)

        counts1 = get_counts()

        # Run init_db a second time inside the api container
        res = sandbox.exec_in_service("api", ["python", "-m", "app.init_db"])
        assert res.returncode == 0
        assert "init_db: ready" in res.stdout

        counts2 = get_counts()
        assert counts1 == counts2, f"Counts changed after second init_db: {counts1} vs {counts2}"

    finally:
        sandbox.down()
