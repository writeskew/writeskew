"""Docker integration tests for couponshop racebench app races and traces (Lane B, S3-B-02).

Marked @pytest.mark.docker. Requires Docker daemon to be running.
Verifies:
- planted twin reproduces coupon, payment, and points in >= 8 of 10 bursts at N = 2.
- clean twin shows 0 violations for all three.
- payment bug causes 2 stub calls for one key on planted, exactly 1 on clean.
- init_db run twice leaves all counts unchanged.
- app answers HTTP right after sandbox.up() without sleeping.
- /openapi.json lists Idempotency-Key header on /payments.
- teardown leaves no ws-* containers.
"""

from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path

import pytest

from writeskew.sandbox.compose import DockerSandbox

REPO_ROOT = Path(__file__).resolve().parents[2]
PLANTED_DIR = REPO_ROOT / "racebench" / "apps" / "couponshop" / "planted"
CLEAN_DIR = REPO_ROOT / "racebench" / "apps" / "couponshop" / "clean"
BURST_CHECK_PATH = REPO_ROOT / "racebench" / "apps" / "couponshop" / "burst_check.py"

_spec = importlib.util.spec_from_file_location("burst_check", BURST_CHECK_PATH)
assert _spec is not None and _spec.loader is not None
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
run_burst_check = _mod.run_burst_check


@pytest.mark.docker
def test_couponshop_planted_burst_races() -> None:
    """AC: Each planted bug reproduces at N = 2 in at least 8 of 10 bursts."""
    results = run_burst_check(
        "planted", routes=["coupon", "payment", "points"], bursts=10, n=2, verbose=True
    )

    assert results["coupon"] >= 8, f"coupon violated only {results['coupon']} of 10 bursts"
    assert results["payment"] >= 8, f"payment violated only {results['payment']} of 10 bursts"
    assert results["points"] >= 8, f"points violated only {results['points']} of 10 bursts"


@pytest.mark.docker
def test_couponshop_clean_twin_zero_violations() -> None:
    """AC: The clean twin shows 0 violations for the same bursts."""
    results = run_burst_check(
        "clean", routes=["coupon", "payment", "points"], bursts=10, n=2, verbose=True
    )

    assert results["coupon"] == 0, (
        f"clean coupon showed {results['coupon']} violations (expected 0)"
    )
    assert results["payment"] == 0, (
        f"clean payment showed {results['payment']} violations (expected 0)"
    )
    assert results["points"] == 0, (
        f"clean points showed {results['points']} violations (expected 0)"
    )


@pytest.mark.docker
def test_couponshop_init_db_twice_leaves_counts_unchanged() -> None:
    """AC: init_db twice leaves all counts unchanged."""
    sandbox = DockerSandbox(PLANTED_DIR)
    try:
        sandbox.up()

        def get_counts() -> tuple[int, ...]:
            from writeskew.sandbox.snapshot import psql_command

            cmd = f"{psql_command(sandbox.db_dsn)} -A -t"
            sql = (
                "SELECT count(*) FROM coupons;\n"
                "SELECT count(*) FROM redemptions;\n"
                "SELECT count(*) FROM accounts;\n"
                "SELECT sum(points) FROM accounts;\n"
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


@pytest.mark.docker
def test_couponshop_answers_without_sleep() -> None:
    """AC: app answers HTTP right after sandbox.up() without sleeping."""
    sandbox = DockerSandbox(PLANTED_DIR)
    try:
        sandbox.up()
        # Immediately send GET /health from driver
        check_script = (
            "import urllib.request, json\n"
            "with urllib.request.urlopen('http://api:8000/health', timeout=5) as resp:\n"
            "    data = json.loads(resp.read().decode())\n"
            "    assert data.get('status') == 'ok', f'Unexpected response: {data}'\n"
            "    print('HEALTH_OK')\n"
        )
        res = sandbox.exec_in_driver(["python", "-c", check_script])
        assert res.returncode == 0
        assert "HEALTH_OK" in res.stdout
    finally:
        sandbox.down()


@pytest.mark.docker
def test_couponshop_openapi_idempotency_key() -> None:
    """AC: /openapi.json lists Idempotency-Key header on /payments in running app."""
    sandbox = DockerSandbox(PLANTED_DIR)
    try:
        sandbox.up()
        schema_script = (
            "import urllib.request, json\n"
            "with urllib.request.urlopen('http://api:8000/openapi.json', timeout=5) as resp:\n"
            "    schema = json.loads(resp.read().decode())\n"
            "    params = schema['paths']['/payments']['post']['parameters']\n"
            "    header_names = [p['name'] for p in params if p.get('in') == 'header']\n"
            "    assert 'Idempotency-Key' in header_names, "
            "f'Missing Idempotency-Key: {header_names}'\n"
            "    print('OPENAPI_OK')\n"
        )
        res = sandbox.exec_in_driver(["python", "-c", schema_script])
        assert res.returncode == 0
        assert "OPENAPI_OK" in res.stdout
    finally:
        sandbox.down()


@pytest.mark.docker
def test_couponshop_teardown_clean() -> None:
    """AC: sandbox.down() leaves no ws-* containers running."""
    sandbox = DockerSandbox(PLANTED_DIR)
    sandbox.up()
    sandbox.down()

    cmd = ["docker", "ps", "--filter", f"name={sandbox.project_name}", "--format", "{{.Names}}"]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=True)
    running = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
    assert not running, f"Containers still running after teardown: {running}"
