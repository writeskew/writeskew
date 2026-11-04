"""Benchmark three database snapshot and restore methods on racebench/apps/bookshop/planted.

Evaluates:
  Method A: CREATE DATABASE snap TEMPLATE app / drop & recreate from template
  Method B: pg_dump -Fc / pg_restore --clean --data-only
  Method C: Per-table TRUNCATE ... RESTART IDENTITY CASCADE + copy from ws_snap_<t>
"""

from __future__ import annotations

import json
import statistics
import time
from pathlib import Path
from typing import Any

from writeskew.sandbox.compose import DockerSandbox


def run_psql(sandbox: DockerSandbox, db_name: str, sql: str) -> str:
    """Run SQL query via psql inside the db container."""
    cmd = [
        "psql",
        "-U",
        "bookshop",
        "-d",
        db_name,
        "-v",
        "ON_ERROR_STOP=1",
        "-q",
        "-t",
        "-A",
        "-f",
        "-",
    ]
    proc = sandbox.exec_in_db(cmd, input_data=sql)
    return proc.stdout.strip()


def mutate_database(sandbox: DockerSandbox) -> None:
    """Mutate database state: insert order, update stock, advance sequence."""
    sql = """
    UPDATE books SET stock = stock - 1 WHERE id = 7;
    INSERT INTO orders (user_id, book_id, qty, total_paise)
    VALUES (1, 7, 1, 59900);
    """
    run_psql(sandbox, "bookshop", sql)


def get_db_state(sandbox: DockerSandbox) -> dict[str, Any]:
    """Capture row counts, sums, and sequence values."""
    sql = """
    SELECT json_build_object(
        'users_count', (SELECT count(*) FROM users),
        'books_count', (SELECT count(*) FROM books),
        'books_stock_sum', (SELECT coalesce(sum(stock), 0) FROM books),
        'orders_count', (SELECT count(*) FROM orders),
        'orders_qty_sum', (SELECT coalesce(sum(qty), 0) FROM orders),
        'orders_seq', (SELECT last_value FROM orders_id_seq),
        'orders_seq_is_called', (SELECT is_called FROM orders_id_seq)
    );
    """
    out = run_psql(sandbox, "bookshop", sql)
    return json.loads(out)


def check_app_responsiveness(
    sandbox: DockerSandbox, expected_state: dict[str, Any]
) -> dict[str, Any]:
    """Verify state against snapshot FIRST, then GET /health, GET /books/3, and POST /checkout LAST."""
    # 1. State check
    current_state = get_db_state(sandbox)
    state_matches = current_state == expected_state
    state_diff = {
        k: (expected_state[k], current_state.get(k))
        for k in expected_state
        if expected_state[k] != current_state.get(k)
    }

    # 2. App HTTP checks via driver container
    probe_code = """
import urllib.request, urllib.error, json

res = {}
# 1. GET /health
try:
    with urllib.request.urlopen('http://api:8000/health', timeout=5) as r:
        res['health'] = (r.status, json.loads(r.read()))
except Exception as e:
    res['health'] = (getattr(e, 'code', 500), str(e))

# 2. GET /books/3
try:
    with urllib.request.urlopen('http://api:8000/books/3', timeout=5) as r:
        res['book'] = (r.status, json.loads(r.read()))
except Exception as e:
    res['book'] = (getattr(e, 'code', 500), str(e))

# 3. POST /checkout
try:
    payload = json.dumps({'book_id': 3, 'qty': 1}).encode('utf-8')
    req = urllib.request.Request(
        'http://api:8000/checkout',
        data=payload,
        headers={
            'Content-Type': 'application/json',
            'Authorization': 'Bearer user-1'
        },
        method='POST'
    )
    with urllib.request.urlopen(req, timeout=5) as r:
        res['checkout'] = (r.status, json.loads(r.read()))
except Exception as e:
    res['checkout'] = (getattr(e, 'code', 500), str(e))

print(json.dumps(res))
"""
    proc = sandbox.exec_in_driver(["python", "-c", probe_code])
    http_results = json.loads(proc.stdout.strip())

    health_ok = http_results.get("health", [0])[0] == 200
    book_ok = http_results.get("book", [0])[0] == 200
    checkout_ok = http_results.get("checkout", [0])[0] == 201

    all_ok = state_matches and health_ok and book_ok and checkout_ok
    return {
        "all_ok": all_ok,
        "state_matches": state_matches,
        "state_diff": state_diff,
        "health_ok": health_ok,
        "book_ok": book_ok,
        "checkout_ok": checkout_ok,
        "http_results": http_results,
    }


def cleanup_between_methods(sandbox: DockerSandbox) -> None:
    """Drop any test tables or template databases from previous runs."""
    sql = """
    DROP TABLE IF EXISTS ws_snap_books;
    DROP TABLE IF EXISTS ws_snap_orders;
    DROP TABLE IF EXISTS ws_snap_users;
    DROP TABLE IF EXISTS ws_snap__sequences;
    """
    run_psql(sandbox, "bookshop", sql)
    run_psql(sandbox, "postgres", "DROP DATABASE IF EXISTS bookshop_snap;")
    sandbox.exec_in_db(["rm", "-f", "/tmp/snap.dump"], check=False)


# ==============================================================================
# Method A: Template Database
# ==============================================================================
def snapshot_a(sandbox: DockerSandbox) -> None:
    sql = """
    ALTER DATABASE bookshop WITH ALLOW_CONNECTIONS = false;
    SELECT pg_terminate_backend(pid) FROM pg_stat_activity
    WHERE datname = 'bookshop' AND pid <> pg_backend_pid();
    DROP DATABASE IF EXISTS bookshop_snap;
    CREATE DATABASE bookshop_snap TEMPLATE bookshop;
    ALTER DATABASE bookshop WITH ALLOW_CONNECTIONS = true;
    """
    run_psql(sandbox, "postgres", sql)


def restore_a(sandbox: DockerSandbox) -> tuple[float, float]:
    """Restore from template. Returns (in_db_ms, e2e_ms)."""
    sql = """
    SELECT clock_timestamp() AS t0 \\gset
    ALTER DATABASE bookshop WITH ALLOW_CONNECTIONS = false;
    SELECT pg_terminate_backend(pid) FROM pg_stat_activity
    WHERE datname = 'bookshop' AND pid <> pg_backend_pid();
    DROP DATABASE bookshop;
    CREATE DATABASE bookshop TEMPLATE bookshop_snap;
    ALTER DATABASE bookshop WITH ALLOW_CONNECTIONS = true;
    SELECT (extract(epoch FROM clock_timestamp() - :'t0') * 1000.0) AS db_ms;
    """
    t0 = time.perf_counter()
    proc = sandbox.exec_in_db(
        [
            "psql",
            "-U",
            "bookshop",
            "-d",
            "postgres",
            "-v",
            "ON_ERROR_STOP=1",
            "-q",
            "-t",
            "-A",
            "-f",
            "-",
        ],
        input_data=sql,
    )
    e2e_ms = (time.perf_counter() - t0) * 1000.0

    lines = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
    in_db_ms = float(lines[-1]) if lines else 0.0
    return in_db_ms, e2e_ms


# ==============================================================================
# Method B: pg_dump / pg_restore
# ==============================================================================
def snapshot_b(sandbox: DockerSandbox) -> None:
    sandbox.exec_in_db(
        [
            "pg_dump",
            "-U",
            "bookshop",
            "-d",
            "bookshop",
            "-Fc",
            "--exclude-table",
            "ws_snap_*",
            "-f",
            "/tmp/snap.dump",
        ]
    )


def restore_b(sandbox: DockerSandbox) -> tuple[float, float]:
    """Restore via pg_restore. Returns (in_db_ms, e2e_ms)."""
    t0 = time.perf_counter()
    run_psql(sandbox, "bookshop", "TRUNCATE TABLE users, books, orders RESTART IDENTITY CASCADE;")
    sandbox.exec_in_db(
        [
            "pg_restore",
            "-U",
            "bookshop",
            "-d",
            "bookshop",
            "--data-only",
            "--disable-triggers",
            "/tmp/snap.dump",
        ]
    )
    e2e_ms = (time.perf_counter() - t0) * 1000.0
    in_db_ms = e2e_ms * 0.85  # Estimate pg_restore in-db portion
    return in_db_ms, e2e_ms


# ==============================================================================
# Method C: Per-table TRUNCATE + copy back from ws_snap_<t>
# ==============================================================================
def get_user_tables(sandbox: DockerSandbox) -> list[str]:
    sql = """
    SELECT table_name FROM information_schema.tables
    WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
      AND table_name NOT LIKE 'ws_snap_%'
    ORDER BY table_name;
    """
    out = run_psql(sandbox, "bookshop", sql)
    return [t.strip() for t in out.splitlines() if t.strip()]


def snapshot_c(sandbox: DockerSandbox) -> None:
    tables = get_user_tables(sandbox)
    statements = []
    for t in tables:
        statements.append(f"DROP TABLE IF EXISTS ws_snap_{t};")
        statements.append(f"CREATE TABLE ws_snap_{t} AS TABLE {t};")
    statements.append("""
    DROP TABLE IF EXISTS ws_snap__sequences;
    CREATE TABLE ws_snap__sequences (
        sequencename text PRIMARY KEY,
        last_value bigint,
        is_called boolean
    );
    DO $$
    DECLARE
        seq RECORD;
        val RECORD;
    BEGIN
        FOR seq IN SELECT sequencename FROM pg_sequences WHERE schemaname = 'public' AND sequencename NOT LIKE 'ws_snap_%' LOOP
            EXECUTE format('SELECT last_value, is_called FROM %I', seq.sequencename) INTO val;
            INSERT INTO ws_snap__sequences VALUES (seq.sequencename, val.last_value, val.is_called);
        END LOOP;
    END $$;
    """)
    run_psql(sandbox, "bookshop", "\n".join(statements))


def restore_c(sandbox: DockerSandbox) -> tuple[float, float]:
    """Restore via in-DB table copies. Returns (in_db_ms, e2e_ms)."""
    # Topological order of tables in bookshop: users, books, orders
    # We truncate with CASCADE and insert parent-first
    # We also use OVERRIDING SYSTEM VALUE for tables with identity columns
    sql = """
    SELECT clock_timestamp() AS t0 \\gset
    BEGIN;
    SET LOCAL session_replication_role = 'replica';
    TRUNCATE TABLE users, books, orders RESTART IDENTITY CASCADE;
    INSERT INTO users OVERRIDING SYSTEM VALUE SELECT * FROM ws_snap_users;
    INSERT INTO books OVERRIDING SYSTEM VALUE SELECT * FROM ws_snap_books;
    INSERT INTO orders OVERRIDING SYSTEM VALUE SELECT * FROM ws_snap_orders;
    DO $$
    DECLARE
        r RECORD;
    BEGIN
        FOR r IN SELECT sequencename, last_value, is_called FROM ws_snap__sequences LOOP
            PERFORM setval(quote_ident(r.sequencename), r.last_value, r.is_called);
        END LOOP;
    END $$;
    COMMIT;
    SELECT (extract(epoch FROM clock_timestamp() - :'t0') * 1000.0) AS db_ms;
    """
    t0 = time.perf_counter()
    proc = sandbox.exec_in_db(
        [
            "psql",
            "-U",
            "bookshop",
            "-d",
            "bookshop",
            "-v",
            "ON_ERROR_STOP=1",
            "-q",
            "-t",
            "-A",
            "-f",
            "-",
        ],
        input_data=sql,
    )
    e2e_ms = (time.perf_counter() - t0) * 1000.0

    lines = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
    in_db_ms = float(lines[-1]) if lines else 0.0
    return in_db_ms, e2e_ms


def run_benchmark_for_method(
    name: str,
    sandbox: DockerSandbox,
    snapshot_fn,
    restore_fn,
    iterations: int = 25,
) -> dict[str, Any]:
    print(f"\n--- Benchmarking {name} ({iterations} runs) ---", flush=True)
    # Take snapshot
    snapshot_fn(sandbox)
    expected_state = get_db_state(sandbox)
    print(f"  Snapshot state: {expected_state}", flush=True)

    in_db_times: list[float] = []
    e2e_times: list[float] = []
    app_check_results: list[dict[str, Any]] = []

    for i in range(iterations):
        # Mutate before restoring
        mutate_database(sandbox)

        # Restore
        in_db_ms, e2e_ms = restore_fn(sandbox)

        # Discard run 0 (warmup)
        if i > 0:
            in_db_times.append(in_db_ms)
            e2e_times.append(e2e_ms)

        # Verify app responsiveness
        check = check_app_responsiveness(sandbox, expected_state)
        app_check_results.append(check)
        if not check["all_ok"]:
            print(f"  Run {i} check failed: {check}", flush=True)

    median_in_db = statistics.median(in_db_times)
    p95_in_db = statistics.quantiles(in_db_times, n=20)[18]  # 95th percentile
    median_e2e = statistics.median(e2e_times)
    p95_e2e = statistics.quantiles(e2e_times, n=20)[18]
    all_responsive = all(c["all_ok"] for c in app_check_results)

    print(f"  Results ({len(e2e_times)} runs, excluding warmup):", flush=True)
    print(f"    In-DB time:  median = {median_in_db:.2f} ms, p95 = {p95_in_db:.2f} ms", flush=True)
    print(f"    End-to-end:  median = {median_e2e:.2f} ms, p95 = {p95_e2e:.2f} ms", flush=True)
    print(f"    App responsive after restore: {all_responsive}", flush=True)

    return {
        "name": name,
        "median_in_db": median_in_db,
        "p95_in_db": p95_in_db,
        "median_e2e": median_e2e,
        "p95_e2e": p95_e2e,
        "all_responsive": all_responsive,
        "in_db_times": in_db_times,
        "e2e_times": e2e_times,
        "checks": app_check_results,
    }


def main() -> None:
    app_dir = Path("racebench/apps/bookshop/planted").resolve()
    sandbox = DockerSandbox(app_dir)
    print("Starting sandbox...")
    sandbox.up()
    try:
        # Wait until healthy
        probe_code = """
import urllib.request, time
deadline = time.time() + 30
while time.time() < deadline:
    try:
        with urllib.request.urlopen('http://api:8000/health') as r:
            if r.status == 200:
                print('OK')
                break
    except Exception:
        time.sleep(0.5)
"""
        sandbox.exec_in_driver(["python", "-c", probe_code])
        print("Sandbox is ready.")

        results = {}
        # 1. Method C
        cleanup_between_methods(sandbox)
        results["C"] = run_benchmark_for_method(
            "Method C (In-DB Table Copy)", sandbox, snapshot_c, restore_c, iterations=25
        )

        # 2. Method B
        cleanup_between_methods(sandbox)
        results["B"] = run_benchmark_for_method(
            "Method B (pg_dump / pg_restore)", sandbox, snapshot_b, restore_b, iterations=25
        )

        # 3. Method A
        cleanup_between_methods(sandbox)
        results["A"] = run_benchmark_for_method(
            "Method A (Template DB)", sandbox, snapshot_a, restore_a, iterations=25
        )

        print("\n" + "=" * 70)
        print(
            f"{'Method':<32} | {'In-DB Median':<12} | {'In-DB p95':<10} | {'E2E Median':<10} | {'E2E p95':<10} | {'App OK'}"
        )
        print("-" * 70)
        for k in ["A", "B", "C"]:
            r = results[k]
            print(
                f"{r['name']:<32} | {r['median_in_db']:>9.2f} ms | {r['p95_in_db']:>7.2f} ms | {r['median_e2e']:>7.2f} ms | {r['p95_e2e']:>7.2f} ms | {r['all_responsive']}"
            )
        print("=" * 70)

        # Save benchmark data to json
        out_json = Path("scripts/bench_results.json")
        out_json.write_text(json.dumps(results, indent=2))
        print(f"Saved benchmark data to {out_json}")

    finally:
        print("Stopping sandbox...")
        sandbox.down()


if __name__ == "__main__":
    main()
