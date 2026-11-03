"""Unit tests for snapshot and restore SQL generation, filtering, and sequence logic.

These run without Docker (-m "not docker").
"""

from __future__ import annotations

from writeskew.sandbox.snapshot import (
    SequenceState,
    build_restore_sql,
    build_snapshot_sql,
    filter_user_tables,
    is_snapshot_table,
    psql_command,
    topological_sort,
)


def test_snapshot_table_filtering() -> None:
    """Verify table discovery filters out snapshot storage and internal tables."""
    assert is_snapshot_table("ws_snap_books") is True
    assert is_snapshot_table("ws_snap__metadata") is True
    assert is_snapshot_table("ws_snap__sequences") is True
    assert is_snapshot_table("books") is False
    assert is_snapshot_table("users") is False

    raw = ["books", "ws_snap_books", "orders", "ws_snap__metadata", "users", "ws_snap__sequences"]
    filtered = filter_user_tables(raw)
    assert filtered == ["books", "orders", "users"]


def test_snapshot_topological_sort_basic() -> None:
    """Verify tables are ordered such that referenced parents come before dependent children."""
    tables = ["orders", "books", "users"]
    # orders depends on users and books
    deps = [("orders", "users"), ("orders", "books")]
    ordered = topological_sort(tables, deps)

    assert ordered.index("users") < ordered.index("orders")
    assert ordered.index("books") < ordered.index("orders")
    # All tables preserved
    assert set(ordered) == set(tables)


def test_snapshot_topological_sort_multilevel() -> None:
    """Verify multi-level dependency chains (A -> B -> C)."""
    tables = ["items", "orders", "users"]
    # items depends on orders, orders depends on users
    deps = [("items", "orders"), ("orders", "users")]
    ordered = topological_sort(tables, deps)

    assert ordered.index("users") < ordered.index("orders")
    assert ordered.index("orders") < ordered.index("items")


def test_snapshot_topological_sort_cycles() -> None:
    """Verify circular dependencies do not hang or drop tables."""
    tables = ["t1", "t2", "t3"]
    deps = [("t1", "t2"), ("t2", "t1")]
    ordered = topological_sort(tables, deps)
    assert set(ordered) == set(tables)
    assert len(ordered) == 3


def test_snapshot_topological_sort_no_deps() -> None:
    """Verify independent tables are sorted deterministically."""
    tables = ["zebra", "apple", "mango"]
    ordered = topological_sort(tables, [])
    assert ordered == ["apple", "mango", "zebra"]


def test_build_snapshot_sql() -> None:
    """Verify generated snapshot SQL contains table creation and sequence saving."""
    tables = ["users", "books"]
    seqs = [
        SequenceState(schema="public", name="users_id_seq", last_value=10, is_called=True),
        SequenceState(schema="public", name="books_id_seq", last_value=1, is_called=False),
    ]

    sql = build_snapshot_sql(tables, seqs)
    assert "BEGIN;" in sql
    assert 'DROP TABLE IF EXISTS "ws_snap_users" CASCADE;' in sql
    assert 'CREATE TABLE "ws_snap_users" AS TABLE "users" WITH DATA;' in sql
    assert 'CREATE TABLE "ws_snap_books" AS TABLE "books" WITH DATA;' in sql
    assert 'CREATE TABLE "ws_snap__metadata"' in sql
    assert 'CREATE TABLE "ws_snap__sequences"' in sql
    assert "VALUES ('public', 'users_id_seq', 10, TRUE);" in sql
    assert "VALUES ('public', 'books_id_seq', 1, FALSE);" in sql
    assert "COMMIT;" in sql


def test_build_restore_sql() -> None:
    """Verify generated restore SQL is atomic, truncates with cascade, and restores sequences."""
    tables = ["users", "orders"]
    seqs = [
        SequenceState(schema="public", name="orders_id_seq", last_value=42, is_called=True),
    ]

    sql = build_restore_sql(tables, seqs)
    assert "BEGIN;" in sql
    assert "SET LOCAL session_replication_role = replica;" in sql
    assert 'TRUNCATE TABLE "users", "orders" RESTART IDENTITY CASCADE;' in sql
    assert 'INSERT INTO "users" OVERRIDING SYSTEM VALUE SELECT * FROM "ws_snap_users";' in sql
    assert 'INSERT INTO "orders" OVERRIDING SYSTEM VALUE SELECT * FROM "ws_snap_orders";' in sql
    assert 'SELECT setval(\'"public"."orders_id_seq"\', 42, true);' in sql
    assert "ws_start" in sql
    assert "ws_restore_ms" in sql


def test_build_restore_sql_empty() -> None:
    """Verify restore SQL handles empty table and sequence lists gracefully."""
    sql = build_restore_sql([], [])
    assert "BEGIN;" in sql
    assert "ws_start" in sql
    assert "ws_restore_ms" in sql
    assert "TRUNCATE" not in sql
    assert "SELECT setval" not in sql


def test_psql_command_generation() -> None:
    """Verify psql command formatting for various DSN styles."""
    cmd1 = psql_command("postgresql://bookshop:secret@db:5432/bookshop")
    assert "PGPASSWORD='secret'" in cmd1
    assert "-U bookshop" in cmd1
    assert "-d bookshop" in cmd1

    cmd2 = psql_command("postgresql://postgres@db/myapp")
    assert "PGPASSWORD" not in cmd2
    assert "-U postgres" in cmd2
    assert "-d myapp" in cmd2
