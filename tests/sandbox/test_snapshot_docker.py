"""Integration tests for database snapshot and restore under DockerSandbox (FR-9).

Requires Docker daemon (@pytest.mark.docker).
Selected with: uv run pytest tests/sandbox -q -m docker -k snapshot
"""

from __future__ import annotations

import statistics
import time
from pathlib import Path

import pytest

from writeskew.sandbox.compose import DockerSandbox
from writeskew.sandbox.snapshot import psql_command


def _query_db_state(sandbox: DockerSandbox) -> dict[str, int | bool]:
    """Query counts, sums, and sequence states from the bookshop database."""
    cmd = f"{psql_command(sandbox.db_dsn)} -A -t -F '\t'"
    sql = """
    SELECT
        (SELECT count(*) FROM users),
        (SELECT count(*) FROM books),
        (SELECT coalesce(sum(stock), 0) FROM books),
        (SELECT count(*) FROM orders),
        (SELECT coalesce(sum(qty), 0) FROM orders);
    """
    proc = sandbox.exec_in_db(cmd, input_data=sql)
    u_cnt, b_cnt, b_stock, o_cnt, o_qty = [int(x) for x in proc.stdout.strip().split("\t")]

    sql_seq = 'SELECT last_value, is_called FROM "public"."orders_id_seq";'
    proc_seq = sandbox.exec_in_db(cmd, input_data=sql_seq)
    parts = proc_seq.stdout.strip().split("\t")
    seq_val = int(parts[0])
    seq_called = parts[1].lower() in ("t", "true")

    return {
        "users_count": u_cnt,
        "books_count": b_cnt,
        "books_stock_sum": b_stock,
        "orders_count": o_cnt,
        "orders_qty_sum": o_qty,
        "orders_seq": seq_val,
        "orders_seq_is_called": seq_called,
    }


def _mutate_db(sandbox: DockerSandbox) -> None:
    """Mutate database state by inserting an order, modifying stock, and advancing sequence."""
    cmd = psql_command(sandbox.db_dsn)
    sql = """
    BEGIN;
    UPDATE books SET stock = stock - 1 WHERE id = 3;
    INSERT INTO orders (user_id, book_id, qty, total_paise) VALUES (1, 3, 1, 49900);
    COMMIT;
    """
    sandbox.exec_in_db(cmd, input_data=sql)


def _check_app_endpoints(sandbox: DockerSandbox) -> None:
    """Verify app endpoints via the driver container inside the network.

    Order:
      1) GET /health
      2) GET /books/3
      3) POST /checkout (LAST)
    """
    driver_script = """
import urllib.request, json, sys

base = "http://api:8000"

# 1. GET /health
req = urllib.request.Request(f"{base}/health")
with urllib.request.urlopen(req, timeout=5) as resp:
    assert resp.status == 200, f"Health check status: {resp.status}"
    body = json.loads(resp.read().decode())
    assert body.get("ok") is True, f"Health check body: {body}"

# 2. GET /books/3
req = urllib.request.Request(f"{base}/books/3")
with urllib.request.urlopen(req, timeout=5) as resp:
    assert resp.status == 200, f"Get book status: {resp.status}"
    body = json.loads(resp.read().decode())
    assert body.get("id") == 3, f"Unexpected book id: {body}"

# 3. POST /checkout (LAST)
payload = json.dumps({"book_id": 3, "qty": 1}).encode("utf-8")
headers = {
    "Content-Type": "application/json",
    "Authorization": "Bearer user-1",
}
req = urllib.request.Request(f"{base}/checkout", data=payload, headers=headers, method="POST")
with urllib.request.urlopen(req, timeout=5) as resp:
    assert resp.status == 201, f"Checkout status: {resp.status}"
    body = json.loads(resp.read().decode())
    assert "order_id" in body, f"Checkout body missing order_id: {body}"

print("APP_ENDPOINTS_OK")
"""
    proc = sandbox.exec_in_driver(["python", "-c", driver_script])
    assert "APP_ENDPOINTS_OK" in proc.stdout, f"App endpoint verification failed:\n{proc.stderr}"


@pytest.mark.docker
def test_docker_snapshot_restore_lifecycle() -> None:
    """Test full snapshot/restore cycle on the bookshop app:

    1. sandbox.up()
    2. sandbox.snapshot()
    3. For 5 iterations:
       - Mutate DB data and sequence
       - sandbox.restore() and measure time
       - Check state matches snapshot FIRST
       - Check app endpoints: GET /health, GET /books/3, and POST /checkout LAST
    4. Assert median restore time < 300 ms and log exact timings
    5. sandbox.snapshot() repeatability check
    6. sandbox.down()
    """
    app_dir = Path("racebench/apps/bookshop/planted").resolve()
    sandbox = DockerSandbox(app_dir)

    # Clean previous run
    sandbox.down()

    try:
        sandbox.up()

        # Capture snapshot baseline state
        baseline = _query_db_state(sandbox)
        assert baseline["users_count"] > 0
        assert baseline["books_count"] > 0

        # Create initial snapshot
        sandbox.snapshot()

        in_db_times: list[float] = []
        e2e_times: list[float] = []
        num_runs = 5

        for i in range(num_runs):
            # Mutate DB
            _mutate_db(sandbox)
            mutated = _query_db_state(sandbox)
            assert mutated != baseline, f"Database state did not change in run {i + 1}"

            # Restore and measure timing
            t0 = time.perf_counter()
            sandbox.restore()
            t1 = time.perf_counter()

            e2e_ms = (t1 - t0) * 1000
            in_db_ms = sandbox.last_restore_in_db_ms
            assert in_db_ms is not None, "In-database restore time was not recorded"

            in_db_times.append(in_db_ms)
            e2e_times.append(e2e_ms)

            print(
                f"[Run {i + 1}/{num_runs}] restore in-db: {in_db_ms:.2f} ms | e2e: {e2e_ms:.2f} ms"
            )

            # 1. Verify counts, sums, and sequences match snapshot state FIRST
            restored = _query_db_state(sandbox)
            assert restored == baseline, (
                f"Restored state does not match baseline in run {i + 1}:\n"
                f"Expected: {baseline}\n"
                f"Actual:   {restored}"
            )

            # 2. Check app responsiveness: /health, /books/3, then /checkout LAST
            _check_app_endpoints(sandbox)

        # Log exact numbers
        median_in_db = statistics.median(in_db_times)
        median_e2e = statistics.median(e2e_times)
        print(f"\n--- Snapshot Restore Timings ({num_runs} runs) ---")
        print(f"In-DB times (ms): {[round(t, 2) for t in in_db_times]}")
        print(f"E2E times (ms):   {[round(t, 2) for t in e2e_times]}")
        print(f"Median in-db:     {median_in_db:.2f} ms")
        print(f"Median e2e:       {median_e2e:.2f} ms")

        # Assert restore takes under 300 ms on the bookshop (FR-9)
        assert median_in_db < 300.0, (
            f"Median restore time ({median_in_db:.2f} ms) exceeds 300 ms limit"
        )

        # Test snapshot() repeatability: re-snapshot after app checkout mutation
        new_baseline = _query_db_state(sandbox)
        sandbox.snapshot()
        _mutate_db(sandbox)
        sandbox.restore()
        assert _query_db_state(sandbox) == new_baseline

    finally:
        sandbox.down()
