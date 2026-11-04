"""Database snapshot and restore for DockerSandbox (FR-9, S1-B-02).

Implements in-database table copy (Method C from ADR-0006):
- Fast: ~16 ms in-database restore time, well under the 300 ms SLA.
- Atomic: restore runs in a single transaction (BEGIN ... COMMIT).
- Safe: preserves active app connections and connection pools.
- Complete: preserves sequence state (last_value, is_called) and identity columns.
- Dependency-aware: topologically sorts tables to satisfy foreign key constraints.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING
from urllib.parse import urlparse

if TYPE_CHECKING:
    from .compose import DockerSandbox

SNAPSHOT_PREFIX = "ws_snap_"


def is_snapshot_table(name: str) -> bool:
    """Return True if the table name belongs to writeskew snapshot storage."""
    return name.startswith(SNAPSHOT_PREFIX)


def filter_user_tables(tables: list[str]) -> list[str]:
    """Filter out snapshot tables, internal metadata, and system tables."""
    return [t for t in tables if not is_snapshot_table(t)]


def topological_sort(
    tables: list[str],
    dependencies: list[tuple[str, str]],
) -> list[str]:
    """Sort tables in topological order (referenced parents before dependents).

    Args:
        tables: List of table names to sort.
        dependencies: List of (dependent_table, referenced_table) tuples.
            For example, ('orders', 'users') means 'orders' depends on 'users',
            so 'users' must appear before 'orders'.

    Returns:
        A list of table names ordered such that dependencies are satisfied first.
    """
    table_set = set(tables)
    # in_degree: number of unsatisfied dependencies for each table
    # dependents_map: map of referenced -> list of dependent tables
    in_degree: dict[str, int] = {t: 0 for t in tables}
    dependents_map: dict[str, list[str]] = {t: [] for t in tables}

    for dep, ref in dependencies:
        if dep in table_set and ref in table_set and dep != ref:
            in_degree[dep] += 1
            dependents_map[ref].append(dep)

    # Deterministic start: sort alphabetically
    queue = sorted([t for t in tables if in_degree[t] == 0])
    ordered: list[str] = []

    while queue:
        node = queue.pop(0)
        ordered.append(node)
        for dep in sorted(dependents_map[node]):
            in_degree[dep] -= 1
            if in_degree[dep] == 0:
                queue.append(dep)
        queue.sort()

    # If any tables remain (e.g. circular FK dependencies), append them
    for t in sorted(tables):
        if t not in ordered:
            ordered.append(t)

    return ordered


@dataclass(frozen=True)
class SequenceState:
    schema: str
    name: str
    last_value: int
    is_called: bool


@dataclass(frozen=True)
class SnapshotState:
    tables: list[str]
    sequences: list[SequenceState]


def psql_command(dsn: str) -> str:
    """Construct a psql command string configured for the given DSN."""
    parsed = urlparse(dsn)
    user = parsed.username or "postgres"
    dbname = parsed.path.lstrip("/") or "postgres"
    prefix = f"PGPASSWORD='{parsed.password}' " if parsed.password else ""
    return f"{prefix}psql -U {user} -d {dbname} -v ON_ERROR_STOP=1"


def get_user_tables(sandbox: DockerSandbox) -> list[str]:
    """Discover all user base tables in the public schema, excluding snapshot tables."""
    sql = """
    SELECT table_name
    FROM information_schema.tables
    WHERE table_schema = 'public'
      AND table_type = 'BASE TABLE'
      AND table_name NOT LIKE 'ws_snap_%'
    ORDER BY table_name;
    """
    cmd = f"{psql_command(sandbox.db_dsn)} -A -t"
    proc = sandbox.exec_in_db(cmd, input_data=sql)
    raw_tables = [line.strip() for line in proc.stdout.strip().splitlines() if line.strip()]
    return filter_user_tables(raw_tables)


def get_table_dependencies(sandbox: DockerSandbox) -> list[tuple[str, str]]:
    """Query foreign key relationships (dependent_table, referenced_table)."""
    sql = """
    SELECT
        tc.table_name AS dependent_table,
        ccu.table_name AS referenced_table
    FROM information_schema.table_constraints AS tc
    JOIN information_schema.key_column_usage AS kcu
      ON tc.constraint_name = kcu.constraint_name
      AND tc.table_schema = kcu.table_schema
    JOIN information_schema.constraint_column_usage AS ccu
      ON ccu.constraint_name = tc.constraint_name
      AND ccu.table_schema = tc.table_schema
    WHERE tc.constraint_type = 'FOREIGN KEY'
      AND tc.table_schema = 'public'
      AND tc.table_name NOT LIKE 'ws_snap_%'
      AND ccu.table_name NOT LIKE 'ws_snap_%';
    """
    cmd = f"{psql_command(sandbox.db_dsn)} -A -t -F '\t'"
    proc = sandbox.exec_in_db(cmd, input_data=sql)
    fks: list[tuple[str, str]] = []
    for line in proc.stdout.strip().splitlines():
        if line.strip():
            parts = line.strip().split("\t")
            if len(parts) == 2:
                fks.append((parts[0], parts[1]))
    return fks


def get_user_sequences(sandbox: DockerSandbox) -> list[SequenceState]:
    """Discover all user sequences and their current state (last_value, is_called)."""
    sql_list = """
    SELECT sequence_schema, sequence_name
    FROM information_schema.sequences
    WHERE sequence_schema NOT IN ('pg_catalog', 'information_schema')
    ORDER BY sequence_schema, sequence_name;
    """
    cmd = f"{psql_command(sandbox.db_dsn)} -A -t -F '\t'"
    proc = sandbox.exec_in_db(cmd, input_data=sql_list)

    seq_names: list[tuple[str, str]] = []
    for line in proc.stdout.strip().splitlines():
        if line.strip():
            parts = line.strip().split("\t")
            if len(parts) == 2:
                seq_names.append((parts[0], parts[1]))

    states: list[SequenceState] = []
    for schema, name in seq_names:
        # Quote identifiers to preserve case and reserved words
        q = f'SELECT last_value, is_called FROM "{schema}"."{name}";'
        out = sandbox.exec_in_db(cmd, input_data=q).stdout.strip()
        if out:
            parts = out.split("\t")
            if len(parts) == 2:
                last_val = int(parts[0])
                is_called = parts[1].lower() in ("t", "true")
                states.append(SequenceState(schema, name, last_val, is_called))

    return states


def build_snapshot_sql(
    tables_in_order: list[str],
    sequences: list[SequenceState],
) -> str:
    """Build the SQL script that creates table snapshots and metadata."""
    lines: list[str] = [
        "BEGIN;",
        f'DROP TABLE IF EXISTS "{SNAPSHOT_PREFIX}_metadata" CASCADE;',
        f'DROP TABLE IF EXISTS "{SNAPSHOT_PREFIX}_sequences" CASCADE;',
    ]

    for tbl in tables_in_order:
        lines.append(f'DROP TABLE IF EXISTS "{SNAPSHOT_PREFIX}{tbl}" CASCADE;')
        lines.append(f'CREATE TABLE "{SNAPSHOT_PREFIX}{tbl}" AS TABLE "{tbl}" WITH DATA;')

    # Metadata table recording table ordering
    lines.append(f"""CREATE TABLE "{SNAPSHOT_PREFIX}_metadata" (
        ordering int,
        tbl_name text PRIMARY KEY
    );""")
    for idx, tbl in enumerate(tables_in_order):
        lines.append(
            f'INSERT INTO "{SNAPSHOT_PREFIX}_metadata" (ordering, tbl_name) '
            f"VALUES ({idx}, '{tbl}');"
        )

    # Sequences table recording sequence values
    lines.append(f"""CREATE TABLE "{SNAPSHOT_PREFIX}_sequences" (
        seq_schema text,
        seq_name text,
        last_value bigint,
        is_called boolean,
        PRIMARY KEY (seq_schema, seq_name)
    );""")
    for s in sequences:
        is_called_str = "TRUE" if s.is_called else "FALSE"
        lines.append(
            f'INSERT INTO "{SNAPSHOT_PREFIX}_sequences" '
            f"(seq_schema, seq_name, last_value, is_called) "
            f"VALUES ('{s.schema}', '{s.name}', {s.last_value}, {is_called_str});"
        )

    lines.append("COMMIT;")
    return "\n".join(lines)


def build_restore_sql(
    tables_in_order: list[str],
    sequences: list[SequenceState],
) -> str:
    """Build the atomic SQL script that restores tables and sequences."""
    lines: list[str] = [
        r"SELECT clock_timestamp() AS ws_start \gset",
        "BEGIN;",
        # Attempt to set session_replication_role = replica if allowed (superuser)
        "DO $$",
        "BEGIN",
        "    BEGIN",
        "        SET LOCAL session_replication_role = replica;",
        "    EXCEPTION WHEN insufficient_privilege THEN",
        "        NULL;",
        "    END;",
        "END $$;",
    ]

    if tables_in_order:
        # Truncate all tables at once with CASCADE
        quoted_tables = ", ".join(f'"{t}"' for t in tables_in_order)
        lines.append(f"TRUNCATE TABLE {quoted_tables} RESTART IDENTITY CASCADE;")

        # Insert back in topological order (parents before dependents)
        for tbl in tables_in_order:
            lines.append(
                f'INSERT INTO "{tbl}" OVERRIDING SYSTEM VALUE '
                f'SELECT * FROM "{SNAPSHOT_PREFIX}{tbl}";'
            )

    # Restore sequence values
    for s in sequences:
        is_called_str = "true" if s.is_called else "false"
        lines.append(
            f'SELECT setval(\'"{s.schema}"."{s.name}"\', {s.last_value}, {is_called_str});'
        )

    lines.append("COMMIT;")
    lines.append(
        r"SELECT (EXTRACT(EPOCH FROM (clock_timestamp() - :'ws_start')) * 1000)"
        r"::numeric(10,2) AS ws_restore_ms;"
    )
    return "\n".join(lines)


def snapshot_database(sandbox: DockerSandbox) -> SnapshotState:
    """Take a snapshot of the database state.

    Creates in-database copies of all user tables (prefixed with ws_snap_),
    records table dependency order, and captures sequence values.
    """
    user_tables = get_user_tables(sandbox)
    dependencies = get_table_dependencies(sandbox)
    ordered_tables = topological_sort(user_tables, dependencies)
    sequences = get_user_sequences(sandbox)

    state = SnapshotState(tables=ordered_tables, sequences=sequences)

    sql = build_snapshot_sql(ordered_tables, sequences)
    cmd = psql_command(sandbox.db_dsn)
    sandbox.exec_in_db(cmd, input_data=sql)

    return state


def restore_database(
    sandbox: DockerSandbox,
    state: SnapshotState | None = None,
) -> None:
    """Restore the database to the snapshot state.

    Executes atomically in a single transaction. If state is not provided,
    discovers the snapshot metadata from the database tables.
    """
    if state is None:
        state = load_snapshot_state_from_db(sandbox)

    sql = build_restore_sql(state.tables, state.sequences)
    cmd = psql_command(sandbox.db_dsn)
    proc = sandbox.exec_in_db(f"{cmd} -A -t", input_data=sql)

    # Parse and record in-database restore duration
    match = re.search(r"(\d+\.\d+)", proc.stdout)
    if match:
        sandbox._last_restore_in_db_ms = float(match.group(1))


def load_snapshot_state_from_db(sandbox: DockerSandbox) -> SnapshotState:
    """Load snapshot state previously saved in ws_snap__metadata and ws_snap__sequences."""
    cmd = f"{psql_command(sandbox.db_dsn)} -A -t -F '\t'"

    # Load tables in saved order
    sql_tables = f"""
    SELECT tbl_name
    FROM "{SNAPSHOT_PREFIX}_metadata"
    ORDER BY ordering;
    """
    proc_tbls = sandbox.exec_in_db(cmd, input_data=sql_tables)
    tables = [line.strip() for line in proc_tbls.stdout.strip().splitlines() if line.strip()]

    # Load sequences
    sql_seqs = f"""
    SELECT seq_schema, seq_name, last_value, is_called
    FROM "{SNAPSHOT_PREFIX}_sequences"
    ORDER BY seq_schema, seq_name;
    """
    proc_seqs = sandbox.exec_in_db(cmd, input_data=sql_seqs)
    sequences: list[SequenceState] = []
    for line in proc_seqs.stdout.strip().splitlines():
        if line.strip():
            parts = line.strip().split("\t")
            if len(parts) == 4:
                schema, name, val_str, called_str = parts
                last_val = int(val_str)
                is_called = called_str.lower() in ("t", "true")
                sequences.append(SequenceState(schema, name, last_val, is_called))

    return SnapshotState(tables=tables, sequences=sequences)
