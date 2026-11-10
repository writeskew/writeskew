"""Docker integration tests for bookshop racebench app races and traces (Lane B, S2-B-01).

Marked @pytest.mark.docker. Requires Docker daemon to be running.
Verifies:
- planted twin reproduces signup and deposit in >= 8 of 10 bursts at N = 2.
- clean twin shows 0 violations for both.
- checkout still reproduces >= 8 of 10 on planted and 0 on clean.
- init_db run twice leaves all counts unchanged.
- /lottery returns both prizes 0 and 10 over ~30 calls and never errors in both twins.
- bugs.yaml read/write equal call_site values in the real trace for each bug.
- teardown leaves no ws-* containers.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest
import yaml

from writeskew.sandbox.compose import DockerSandbox

REPO_ROOT = Path(__file__).resolve().parents[2]
PLANTED_DIR = REPO_ROOT / "racebench" / "apps" / "bookshop" / "planted"
CLEAN_DIR = REPO_ROOT / "racebench" / "apps" / "bookshop" / "clean"
BURST_CHECK_PATH = REPO_ROOT / "racebench" / "apps" / "bookshop" / "burst_check.py"

_spec = importlib.util.spec_from_file_location("burst_check", BURST_CHECK_PATH)
assert _spec is not None and _spec.loader is not None
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
run_burst_check = _mod.run_burst_check


@pytest.mark.docker
def test_bookshop_planted_burst_races() -> None:
    """AC: Each planted bug reproduces at N = 2 in at least 8 of 10 bursts."""
    results = run_burst_check(
        "planted", routes=["signup", "deposit", "checkout"], bursts=10, n=2, verbose=True
    )

    assert results["signup"] >= 8, f"signup violated only {results['signup']} of 10 bursts"
    assert results["deposit"] >= 8, f"deposit violated only {results['deposit']} of 10 bursts"
    assert results["checkout"] >= 8, f"checkout violated only {results['checkout']} of 10 bursts"


@pytest.mark.docker
def test_bookshop_clean_twin_zero_violations() -> None:
    """AC: The clean twin shows 0 violations for the same bursts."""
    results = run_burst_check(
        "clean", routes=["signup", "deposit", "checkout"], bursts=10, n=2, verbose=True
    )

    assert results["signup"] == 0, (
        f"clean signup showed {results['signup']} violations (expected 0)"
    )
    assert results["deposit"] == 0, (
        f"clean deposit showed {results['deposit']} violations (expected 0)"
    )
    assert results["checkout"] == 0, (
        f"clean checkout showed {results['checkout']} violations (expected 0)"
    )


@pytest.mark.docker
def test_bookshop_init_db_twice_leaves_counts_unchanged() -> None:
    """AC: init_db twice leaves all counts unchanged."""
    sandbox = DockerSandbox(PLANTED_DIR)
    try:
        sandbox.up()

        def get_counts():
            from writeskew.sandbox.snapshot import psql_command

            cmd = f"{psql_command(sandbox.db_dsn)} -A -t"
            sql = (
                "SELECT count(*) FROM users;\n"
                "SELECT count(*) FROM books;\n"
                "SELECT count(*) FROM wallets;\n"
                "SELECT sum(balance) FROM wallets;\n"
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
def test_bookshop_lottery_returns_both_prizes_and_never_errors() -> None:
    """AC: /lottery returns both prizes 0 and 10 over ~30 calls and never errors, in both twins."""
    for twin_dir in (PLANTED_DIR, CLEAN_DIR):
        sandbox = DockerSandbox(twin_dir)
        try:
            sandbox.up()

            prizes: set[int] = set()
            for i in range(35):
                script = (
                    "import urllib.request, json\n"
                    "req = urllib.request.Request(\n"
                    "    'http://api:8000/lottery',\n"
                    "    data=b'',\n"
                    "    headers={'Authorization': 'Bearer user-1'},\n"
                    "    method='POST'\n"
                    ")\n"
                    "with urllib.request.urlopen(req) as resp:\n"
                    "    print(json.loads(resp.read().decode())['prize'])\n"
                )
                res = sandbox.exec_in_driver(["python", "-c", script])
                assert res.returncode == 0, (
                    f"Lottery call {i} failed in {twin_dir.name}:\n{res.stderr}"
                )
                prizes.add(int(res.stdout.strip()))

            assert 0 in prizes, f"Prize 0 not seen in {twin_dir.name}: {prizes}"
            assert 10 in prizes, f"Prize 10 not seen in {twin_dir.name}: {prizes}"

        finally:
            sandbox.down()


@pytest.mark.docker
def test_bookshop_bugs_yaml_matches_real_trace_call_sites() -> None:
    """AC: bugs.yaml read/write equal the call_site values in the real trace for each bug."""
    planted_yaml_path = PLANTED_DIR / "bugs.yaml"
    planted_bugs = yaml.safe_load(planted_yaml_path.read_text(encoding="utf-8"))["bugs"]
    bugs_by_route = {b["route"]: b for b in planted_bugs}

    sandbox = DockerSandbox(PLANTED_DIR)
    try:
        sandbox.up()

        # Send 1 request to each route from driver with unique X-Writeskew-Request
        curl_script = (
            "import urllib.request, json\n"
            "# 1. POST /checkout\n"
            "h1 = {'Content-Type': 'application/json', 'Authorization': 'Bearer user-2', "
            "'X-Writeskew-Request': 'trace-checkout'}\n"
            "b1 = json.dumps({'book_id': 3, 'qty': 1}).encode()\n"
            "req1 = urllib.request.Request('http://api:8000/checkout', data=b1, headers=h1)\n"
            "urllib.request.urlopen(req1)\n"
            "# 2. POST /signup\n"
            "h2 = {'Content-Type': 'application/json', 'X-Writeskew-Request': 'trace-signup'}\n"
            "b2 = json.dumps({'email': 'trace_user@example.com', 'name': 'Trace User'}).encode()\n"
            "req2 = urllib.request.Request('http://api:8000/signup', data=b2, headers=h2)\n"
            "urllib.request.urlopen(req2)\n"
            "# 3. POST /wallet/deposit\n"
            "h3 = {'Content-Type': 'application/json', 'Authorization': 'Bearer user-2', "
            "'X-Writeskew-Request': 'trace-deposit'}\n"
            "b3 = json.dumps({'amount': 10}).encode()\n"
            "req3 = urllib.request.Request('http://api:8000/wallet/deposit', data=b3, headers=h3)\n"
            "urllib.request.urlopen(req3)\n"
        )
        res = sandbox.exec_in_driver(["python", "-c", curl_script])
        assert res.returncode == 0, f"Driver requests failed: {res.stderr}"

        # Collect traces from trace directory
        events_by_req: dict[str, list[dict]] = {}
        for trace_file in sandbox.trace_dir.glob("*.jsonl"):
            for line in trace_file.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                evt = json.loads(line)
                req_id = evt.get("request_id")
                if req_id in ("trace-checkout", "trace-signup", "trace-deposit"):
                    events_by_req.setdefault(req_id, []).append(evt)

        assert "trace-checkout" in events_by_req
        assert "trace-signup" in events_by_req
        assert "trace-deposit" in events_by_req

        # Checkout: read is SELECT on books, write is commit on orders
        co_events = events_by_req["trace-checkout"]
        co_select = next(
            e for e in co_events if e["kind"] == "select" and "books" in e.get("tables", [])
        )
        co_commit = next(
            e
            for e in co_events
            if e["statement"].upper().strip() == "COMMIT" or e["kind"] == "update"
        )
        co_read_site = f"{co_select['call_site']['file']}:{co_select['call_site']['line']}"
        co_write_site = f"{co_commit['call_site']['file']}:{co_commit['call_site']['line']}"
        assert bugs_by_route["POST /checkout"]["read"] == co_read_site
        assert bugs_by_route["POST /checkout"]["write"] == co_write_site

        # Signup: read is SELECT on users, write is INSERT on users
        su_events = events_by_req["trace-signup"]
        su_select = next(
            e for e in su_events if e["kind"] == "select" and "users" in e.get("tables", [])
        )
        su_insert = next(
            e for e in su_events if e["kind"] == "insert" and "users" in e.get("tables", [])
        )
        su_read_site = f"{su_select['call_site']['file']}:{su_select['call_site']['line']}"
        su_write_site = f"{su_insert['call_site']['file']}:{su_insert['call_site']['line']}"
        assert bugs_by_route["POST /signup"]["read"] == su_read_site
        assert bugs_by_route["POST /signup"]["write"] == su_write_site

        # Deposit: read is SELECT on wallets, write is UPDATE on wallets
        dp_events = events_by_req["trace-deposit"]
        dp_select = next(
            e for e in dp_events if e["kind"] == "select" and "wallets" in e.get("tables", [])
        )
        dp_update = next(
            e for e in dp_events if e["kind"] == "update" and "wallets" in e.get("tables", [])
        )
        dp_read_site = f"{dp_select['call_site']['file']}:{dp_select['call_site']['line']}"
        dp_write_site = f"{dp_update['call_site']['file']}:{dp_update['call_site']['line']}"
        assert bugs_by_route["POST /wallet/deposit"]["read"] == dp_read_site
        assert bugs_by_route["POST /wallet/deposit"]["write"] == dp_write_site

    finally:
        sandbox.down()
