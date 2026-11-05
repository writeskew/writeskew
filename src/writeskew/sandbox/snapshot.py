"""Database snapshot and restore for DockerSandbox (FR-9, S1-B-02).

Implements in-database table copy (Method C from ADR-0006):
- Fast: ~16 ms in-database restore time, well under the 300 ms SLA.
- Atomic: restore runs in a single transaction (BEGIN ... COMMIT).
- Safe: preserves active app connections and connection pools.
- Complete: preserves sequence state (last_value, is_called) and identity columns.
- Dependency-aware: topologically sorts tables to satisfy foreign key constraints.
- Partition-aware: discovers partitioned parent tables only and maps partition FKs.
- Public-schema scoped: restricts discovery and restore to the public schema.

Two ways to run it, with the same SQL:
- From the host: `snapshot_database()` / `restore_database()` pipe psql scripts through
  `docker compose exec db` (DockerSandbox).
- From inside the sandbox network, where there is no Docker CLI (the driver container,
  S1-D-01): `snapshot_over_connection()` / `restore_over_connection()` take a guarded
  psycopg connection (DriverSandbox, sandbox/driver.py).
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING
from urllib.parse import urlparse

import psycopg
from psycopg import sql

if TYPE_CHECKING:
    from .compose import DockerSandbox

SNAPSHOT_PREFIX = "ws_snap_"

USER_TABLES_SQL = """
SELECT c.relname
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'public'
  AND c.relkind IN ('r', 'p')
  AND NOT c.relispartition
  AND c.relpersistence != 't'
  AND c.relname NOT LIKE 'ws_snap_%'
ORDER BY c.relname;
"""

PARTITION_MAP_SQL = """
SELECT
    c_child.relname AS partition_name,
    c_parent.relname AS parent_name
FROM pg_inherits i
JOIN pg_class c_child ON c_child.oid = i.inhrelid
JOIN pg_class c_parent ON c_parent.oid = i.inhparent
JOIN pg_namespace n ON n.oid = c_child.relnamespace
WHERE n.nspname = 'public'
  AND c_child.relispartition
  AND c_child.relname NOT LIKE 'ws_snap_%';
"""

EXISTING_SNAPSHOTS_SQL = """
SELECT c.relname
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'public'
  AND c.relname LIKE 'ws_snap_%';
"""

TABLE_DEPENDENCIES_SQL = """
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
  AND ccu.table_schema = 'public'
  AND tc.table_name NOT LIKE 'ws_snap_%'
  AND ccu.table_name NOT LIKE 'ws_snap_%';
"""

USER_SEQUENCES_SQL = """
SELECT sequence_schema, sequence_name
FROM information_schema.sequences
WHERE sequence_schema = 'public'
ORDER BY sequence_schema, sequence_name;
"""


def is_snapshot_table(name: str) -> bool:
    """Return True if the table name belongs to writeskew snapshot storage."""
    return name.startswith(SNAPSHOT_PREFIX)


def filter_user_tables(tables: list[str]) -> list[str]:
    """Filter out snapshot tables, internal metadata, and system tables."""
    return [t for t in tables if not is_snapshot_table(t)]


def map_partition_edges(
    dependencies: list[tuple[str, str]],
    partition_map: dict[str, str],
) -> list[tuple[str, str]]:
    """Map foreign key dependency edges so partitions map to their parent tables.

    If a dependent or referenced table is a partition, it is mapped to its parent table.
    Multi-level sub-partitions are resolved recursively to the root parent.
    Self-dependencies (where dependent == referenced after mapping) are dropped.
    Duplicates are removed while preserving order.
    """
    mapped: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()

    for dep, ref in dependencies:
        dep_parent = dep
        visited_dep: set[str] = set()
        while dep_parent in partition_map and dep_parent not in visited_dep:
            visited_dep.add(dep_parent)
            dep_parent = partition_map[dep_parent]

        ref_parent = ref
        visited_ref: set[str] = set()
        while ref_parent in partition_map and ref_parent not in visited_ref:
            visited_ref.add(ref_parent)
            ref_parent = partition_map[ref_parent]

        if dep_parent != ref_parent:
            edge = (dep_parent, ref_parent)
            if edge not in seen:
                seen.add(edge)
                mapped.append(edge)

    return mapped


def topological_sort(
    tables: list[str],
    dependencies: list[tuple[str, str]],
    partition_map: dict[str, str] | None = None,
) -> list[str]:
    """Sort tables in topological order (referenced parents before dependents).

    Args:
        tables: List of table names to sort.
        dependencies: List of (dependent_table, referenced_table) tuples.
            For example, ('orders', 'users') means 'orders' depends on 'users',
            so 'users' must appear before 'orders'.
        partition_map: Optional mapping of partition names to their parent tables.
            If provided, dependency edges involving partitions are mapped to
            their parent tables.

    Returns:
        A list of table names ordered such that dependencies are satisfied first.
    """
    if partition_map:
        dependencies = map_partition_edges(dependencies, partition_map)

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
    """Discover user base and partitioned parent tables, excluding snapshots and partitions."""
    cmd = f"{psql_command(sandbox.db_dsn)} -A -t"
    proc = sandbox.exec_in_db(cmd, input_data=USER_TABLES_SQL)
    raw_tables = [line.strip() for line in proc.stdout.strip().splitlines() if line.strip()]
    return filter_user_tables(raw_tables)


def get_table_dependencies(sandbox: DockerSandbox) -> list[tuple[str, str]]:
    """Query foreign key relationships (dependent_table, referenced_table)."""
    cmd = f"{psql_command(sandbox.db_dsn)} -A -t -F '\t'"
    proc = sandbox.exec_in_db(cmd, input_data=TABLE_DEPENDENCIES_SQL)
    fks: list[tuple[str, str]] = []
    for line in proc.stdout.strip().splitlines():
        if line.strip():
            parts = line.strip().split("\t")
            if len(parts) == 2:
                fks.append((parts[0], parts[1]))
    return fks


def get_partition_parent_map(sandbox: DockerSandbox) -> dict[str, str]:
    """Query partition-to-parent table mapping from pg_inherits."""
    cmd = f"{psql_command(sandbox.db_dsn)} -A -t -F '\t'"
    proc = sandbox.exec_in_db(cmd, input_data=PARTITION_MAP_SQL)
    partition_map: dict[str, str] = {}
    for line in proc.stdout.strip().splitlines():
        if line.strip():
            parts = line.strip().split("\t")
            if len(parts) == 2:
                partition_map[parts[0]] = parts[1]
    return partition_map


def get_existing_snapshot_tables(sandbox: DockerSandbox) -> list[str]:
    """Discover all existing ws_snap_* tables in the database."""
    cmd = f"{psql_command(sandbox.db_dsn)} -A -t"
    proc = sandbox.exec_in_db(cmd, input_data=EXISTING_SNAPSHOTS_SQL)
    return [line.strip() for line in proc.stdout.strip().splitlines() if line.strip()]


def get_user_sequences(sandbox: DockerSandbox) -> list[SequenceState]:
    """Discover all user sequences and their current state (last_value, is_called)."""
    cmd = f"{psql_command(sandbox.db_dsn)} -A -t -F '\t'"
    proc = sandbox.exec_in_db(cmd, input_data=USER_SEQUENCES_SQL)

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
    existing_snapshots: list[str] | None = None,
) -> str:
    """Build the SQL script that creates table snapshots and metadata."""
    body = snapshot_statements(tables_in_order, sequences, existing_snapshots)
    return "\n".join(["BEGIN;", *body, "COMMIT;"])


def snapshot_statements(
    tables_in_order: list[str],
    sequences: list[SequenceState],
    existing_snapshots: list[str] | None = None,
) -> list[str]:
    """The snapshot's statements, without the transaction around them."""
    drops = set(existing_snapshots or [])
    drops.add(f"{SNAPSHOT_PREFIX}_metadata")
    drops.add(f"{SNAPSHOT_PREFIX}_sequences")
    for tbl in tables_in_order:
        drops.add(f"{SNAPSHOT_PREFIX}{tbl}")

    lines: list[str] = []
    for snap_tbl in sorted(drops):
        lines.append(f'DROP TABLE IF EXISTS "{snap_tbl}" CASCADE;')

    for tbl in tables_in_order:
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

    return lines


def build_restore_sql(
    tables_in_order: list[str],
    sequences: list[SequenceState],
) -> str:
    """Build the atomic SQL script that restores tables and sequences."""
    return "\n".join(
        [
            r"SELECT clock_timestamp() AS ws_start \gset",
            "BEGIN;",
            *restore_statements(tables_in_order, sequences),
            "COMMIT;",
            r"SELECT (EXTRACT(EPOCH FROM (clock_timestamp() - :'ws_start')) * 1000)"
            r"::numeric(10,2) AS ws_restore_ms;",
        ]
    )


def restore_statements(
    tables_in_order: list[str],
    sequences: list[SequenceState],
) -> list[str]:
    """The restore's statements, without the transaction around them or psql's timing."""
    lines: list[str] = [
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

    return lines


def snapshot_database(sandbox: DockerSandbox) -> SnapshotState:
    """Take a snapshot of the database state.

    Creates in-database copies of all user tables (prefixed with ws_snap_),
    records table dependency order, and captures sequence values.
    Drops all existing ws_snap_* tables so stale copies cannot linger.
    """
    user_tables = get_user_tables(sandbox)
    dependencies = get_table_dependencies(sandbox)
    partition_map = get_partition_parent_map(sandbox)
    ordered_tables = topological_sort(user_tables, dependencies, partition_map)
    sequences = get_user_sequences(sandbox)
    existing_snapshots = get_existing_snapshot_tables(sandbox)

    state = SnapshotState(tables=ordered_tables, sequences=sequences)

    sql = build_snapshot_sql(ordered_tables, sequences, existing_snapshots=existing_snapshots)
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


# --------------------------------------------------------------------------
# Over a database connection (from inside the sandbox network)
# --------------------------------------------------------------------------


def snapshot_over_connection(conn: psycopg.Connection) -> SnapshotState:
    """snapshot_database() over an open connection, in one transaction.

    The connection must be in autocommit mode; get it from the guarded connect() helper
    (DriverSandbox.connect(), or DockerSandbox.connect() on the host).
    """
    _require_autocommit(conn)
    tables = filter_user_tables([str(row[0]) for row in conn.execute(USER_TABLES_SQL)])
    dependencies = [(str(r[0]), str(r[1])) for r in conn.execute(TABLE_DEPENDENCIES_SQL)]
    partition_map = {str(r[0]): str(r[1]) for r in conn.execute(PARTITION_MAP_SQL)}
    ordered_tables = topological_sort(tables, dependencies, partition_map)
    sequences = _sequences_over_connection(conn)
    existing = [str(row[0]) for row in conn.execute(EXISTING_SNAPSHOTS_SQL)]

    script = "\n".join(snapshot_statements(ordered_tables, sequences, existing))
    with conn.transaction():
        conn.execute(script.encode())
    return SnapshotState(tables=ordered_tables, sequences=sequences)


def restore_over_connection(conn: psycopg.Connection, state: SnapshotState | None = None) -> float:
    """restore_database() over an open connection, in one transaction.

    Without `state`, reads the state that the snapshot saved in the database. On any
    error the whole restore rolls back. Returns how long the restore took, in ms.
    """
    _require_autocommit(conn)
    if state is None:
        state = load_snapshot_state(conn)
    script = "\n".join(restore_statements(state.tables, state.sequences))
    started = time.perf_counter()
    with conn.transaction():
        conn.execute(script.encode())
    return (time.perf_counter() - started) * 1000


def load_snapshot_state(conn: psycopg.Connection) -> SnapshotState:
    """The state the last snapshot saved in ws_snap__metadata and ws_snap__sequences."""
    tables_sql = sql.SQL("SELECT tbl_name FROM {} ORDER BY ordering").format(
        sql.Identifier(f"{SNAPSHOT_PREFIX}_metadata")
    )
    sequences_sql = sql.SQL(
        "SELECT seq_schema, seq_name, last_value, is_called FROM {} ORDER BY 1, 2"
    ).format(sql.Identifier(f"{SNAPSHOT_PREFIX}_sequences"))
    tables = [str(row[0]) for row in conn.execute(tables_sql)]
    sequences = [
        SequenceState(str(schema), str(name), int(last_value), bool(is_called))
        for schema, name, last_value, is_called in conn.execute(sequences_sql)
    ]
    return SnapshotState(tables=tables, sequences=sequences)


def _sequences_over_connection(conn: psycopg.Connection) -> list[SequenceState]:
    states: list[SequenceState] = []
    for schema, name in conn.execute(USER_SEQUENCES_SQL).fetchall():
        query = sql.SQL("SELECT last_value, is_called FROM {}").format(sql.Identifier(schema, name))
        row = conn.execute(query).fetchone()
        if row is not None:
            states.append(SequenceState(str(schema), str(name), int(row[0]), bool(row[1])))
    return states


def _require_autocommit(conn: psycopg.Connection) -> None:
    if not conn.autocommit:
        raise ValueError(
            "snapshot and restore need an autocommit connection: each runs in its own "
            "transaction, which must commit on its own (connect with autocommit=True)"
        )
