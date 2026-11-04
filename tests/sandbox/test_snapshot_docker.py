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


@pytest.mark.docker
def test_docker_snapshot_partitioned_tables() -> None:
    """Test snapshot/restore with partitioned tables:

    1. Without primary key (2 partitions, rows summing to 12):
       - restore does not duplicate rows (remains 2 rows, sum 12)
    2. With primary key (2 partitions, rows summing to 12):
       - restore does not fail on unique constraint violation
    3. Sub-partitioned table (partition that is itself partitioned):
       - restore preserves hierarchy without duplicate rows
    Clean up all test tables and their ws_snap_* copies.
    """
    app_dir = Path("racebench/apps/bookshop/planted").resolve()
    sandbox = DockerSandbox(app_dir)
    cmd = psql_command(sandbox.db_dsn)

    t_nopk = "ws_test_part_nopk"
    t_pk = "ws_test_part_pk"
    t_sub = "ws_test_part_sub"

    cleanup_sql = f"""
    DROP TABLE IF EXISTS "{t_nopk}" CASCADE;
    DROP TABLE IF EXISTS "{t_pk}" CASCADE;
    DROP TABLE IF EXISTS "{t_sub}" CASCADE;
    DROP TABLE IF EXISTS "ws_snap_{t_nopk}" CASCADE;
    DROP TABLE IF EXISTS "ws_snap_{t_pk}" CASCADE;
    DROP TABLE IF EXISTS "ws_snap_{t_sub}" CASCADE;
    """

    sandbox.up()
    # Clean any leftovers
    sandbox.exec_in_db(cmd, input_data=cleanup_sql)

    try:
        # Case 1: Partitioned table WITHOUT primary key (2 partitions, rows sum to 12)
        sql_nopk_create = f"""
        CREATE TABLE "{t_nopk}" (
            id int,
            val int,
            category text
        ) PARTITION BY LIST (category);

        CREATE TABLE "{t_nopk}_a" PARTITION OF "{t_nopk}" FOR VALUES IN ('A');
        CREATE TABLE "{t_nopk}_b" PARTITION OF "{t_nopk}" FOR VALUES IN ('B');

        INSERT INTO "{t_nopk}" (id, val, category) VALUES (1, 5, 'A'), (2, 7, 'B');
        """
        sandbox.exec_in_db(cmd, input_data=sql_nopk_create)

        # Case 2: Partitioned table WITH primary key (2 partitions, rows sum to 12)
        sql_pk_create = f"""
        CREATE TABLE "{t_pk}" (
            id int,
            val int,
            category text,
            PRIMARY KEY (id, category)
        ) PARTITION BY LIST (category);

        CREATE TABLE "{t_pk}_a" PARTITION OF "{t_pk}" FOR VALUES IN ('A');
        CREATE TABLE "{t_pk}_b" PARTITION OF "{t_pk}" FOR VALUES IN ('B');

        INSERT INTO "{t_pk}" (id, val, category) VALUES (1, 5, 'A'), (2, 7, 'B');
        """
        sandbox.exec_in_db(cmd, input_data=sql_pk_create)

        # Case 3: Sub-partitioned table (partition of parent that is itself partitioned)
        sql_sub_create = f"""
        CREATE TABLE "{t_sub}" (
            yr int,
            region text,
            val int
        ) PARTITION BY RANGE (yr);

        CREATE TABLE "{t_sub}_2026" PARTITION OF "{t_sub}"
            FOR VALUES FROM (2026) TO (2027)
            PARTITION BY LIST (region);

        CREATE TABLE "{t_sub}_2026_us" PARTITION OF "{t_sub}_2026"
            FOR VALUES IN ('US');
        CREATE TABLE "{t_sub}_2026_eu" PARTITION OF "{t_sub}_2026"
            FOR VALUES IN ('EU');

        INSERT INTO "{t_sub}" (yr, region, val) VALUES (2026, 'US', 5), (2026, 'EU', 7);
        """
        sandbox.exec_in_db(cmd, input_data=sql_sub_create)

        # Snapshot the database (including these partitioned tables)
        sandbox.snapshot()

        # Mutate all three tables
        mutate_sql = f"""
        INSERT INTO "{t_nopk}" (id, val, category) VALUES (3, 10, 'A');
        UPDATE "{t_pk}" SET val = val + 10 WHERE id = 1;
        INSERT INTO "{t_sub}" (yr, region, val) VALUES (2026, 'US', 20);
        """
        sandbox.exec_in_db(cmd, input_data=mutate_sql)

        # Restore from snapshot
        sandbox.restore()

        # Query restored state
        q_cmd = f"{psql_command(sandbox.db_dsn)} -A -t -F '\t'"
        verify_sql = f"""
        SELECT
            (SELECT count(*) FROM "{t_nopk}"),
            (SELECT coalesce(sum(val), 0) FROM "{t_nopk}"),
            (SELECT count(*) FROM "{t_pk}"),
            (SELECT coalesce(sum(val), 0) FROM "{t_pk}"),
            (SELECT count(*) FROM "{t_sub}"),
            (SELECT coalesce(sum(val), 0) FROM "{t_sub}");
        """
        proc = sandbox.exec_in_db(q_cmd, input_data=verify_sql)
        parts = [int(x) for x in proc.stdout.strip().split("\t")]
        nopk_cnt, nopk_sum, pk_cnt, pk_sum, sub_cnt, sub_sum = parts

        # Verify no duplicate rows (would be count=4, sum=24 if duplicated)
        assert nopk_cnt == 2, f"Expected 2 rows in {t_nopk}, got {nopk_cnt}"
        assert nopk_sum == 12, f"Expected sum 12 in {t_nopk}, got {nopk_sum}"

        # Verify PK table restored without UniqueViolation and with correct data
        assert pk_cnt == 2, f"Expected 2 rows in {t_pk}, got {pk_cnt}"
        assert pk_sum == 12, f"Expected sum 12 in {t_pk}, got {pk_sum}"

        # Verify sub-partitioned table
        assert sub_cnt == 2, f"Expected 2 rows in {t_sub}, got {sub_cnt}"
        assert sub_sum == 12, f"Expected sum 12 in {t_sub}, got {sub_sum}"

    finally:
        # Clean up test tables and their ws_snap_ copies
        sandbox.exec_in_db(cmd, input_data=cleanup_sql)
        # Re-snapshot to return sandbox to clean bookshop state
        sandbox.snapshot()
        sandbox.down()


@pytest.mark.docker
def test_docker_snapshot_schema_isolation() -> None:
    """Verify snapshot/restore only operates on the public schema:

    1. Create a second schema (ws_other_test) with a table and sequence, and insert rows.
    2. Snapshot the database.
    3. Mutate BOTH the public schema (books/orders) and the other schema (ws_other_test.items).
    4. Restore the database.
    5. Assert:
       - Public tables are restored to their snapshot state.
       - The other schema is untouched by restore (still holds mutated rows).
       - No ws_snap_* copy exists for the other schema.
    6. Drop ws_other_test in finally block.
    """
    app_dir = Path("racebench/apps/bookshop/planted").resolve()
    sandbox = DockerSandbox(app_dir)
    cmd = psql_command(sandbox.db_dsn)

    sandbox.up()

    schema_name = "ws_other_test"
    cleanup_sql = f'DROP SCHEMA IF EXISTS "{schema_name}" CASCADE;'

    sandbox.exec_in_db(cmd, input_data=cleanup_sql)

    try:
        # Create second schema with table and sequence
        setup_sql = f"""
        CREATE SCHEMA "{schema_name}";
        CREATE TABLE "{schema_name}"."items" (
            id serial primary key,
            name text,
            qty int
        );
        INSERT INTO "{schema_name}"."items" (name, qty) VALUES ('widget', 10);
        """
        sandbox.exec_in_db(cmd, input_data=setup_sql)

        # Record public baseline
        baseline_public = _query_db_state(sandbox)

        # Snapshot
        sandbox.snapshot()

        # Mutate both schemas
        mutate_sql = f"""
        BEGIN;
        UPDATE books SET stock = stock - 1 WHERE id = 3;
        UPDATE "{schema_name}"."items" SET qty = 999 WHERE id = 1;
        COMMIT;
        """
        sandbox.exec_in_db(cmd, input_data=mutate_sql)

        # Restore
        sandbox.restore()

        # 1. Assert public tables are restored
        restored_public = _query_db_state(sandbox)
        assert restored_public == baseline_public, "Public schema was not restored"

        # 2. Assert other schema is untouched by restore (still holds mutated value 999)
        q_other = f"{psql_command(sandbox.db_dsn)} -A -t"
        check_other = sandbox.exec_in_db(
            q_other, input_data=f'SELECT qty FROM "{schema_name}"."items" WHERE id = 1;'
        ).stdout.strip()
        assert check_other == "999", (
            f"Other schema was affected by restore: expected 999, got {check_other}"
        )

        # 3. Assert no ws_snap_* copy exists for the other schema
        check_snaps_sql = f"""
        SELECT count(*)
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = '{schema_name}' AND c.relname LIKE 'ws_snap_%';
        """
        snap_count = int(sandbox.exec_in_db(q_other, input_data=check_snaps_sql).stdout.strip())
        assert snap_count == 0, f"Found {snap_count} ws_snap_* tables in {schema_name}"

        # Also assert items was not snapshotted into public ws_snap_items
        check_pub_snap_sql = """
        SELECT count(*)
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' AND c.relname = 'ws_snap_items';
        """
        pub_snap_cnt = int(
            sandbox.exec_in_db(q_other, input_data=check_pub_snap_sql).stdout.strip()
        )
        assert pub_snap_cnt == 0, "Found ws_snap_items in public schema"

    finally:
        sandbox.exec_in_db(cmd, input_data=cleanup_sql)
        sandbox.snapshot()
        sandbox.down()
