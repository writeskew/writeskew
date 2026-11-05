"""Turn any PostgreSQL database into a NormalizedState, with no app-specific code (FR-16).

For every table in the app's schema:

    <table>.count           row count
    <table>.<column>.sum    sum of each numeric column that is not a primary key, not a
                            foreign key, and not an identity or serial column

plus `response.codes`, the sorted set of HTTP statuses of the run.

Left out on purpose, because they differ between two correct runs: generated IDs (keys,
identity and serial columns), timestamps and every other non-numeric column, and row order.
Also skipped: writeskew's own snapshot copies (`ws_snap_*`, S1-B-02), views, and the
partitions of a partitioned table (the parent counts their rows).

Every sum is taken over `numeric`, so a float column gives the same total whatever order
the rows are stored in.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from decimal import Decimal
from typing import NamedTuple

import psycopg
from psycopg import sql

from writeskew.core.models import NormalizedState
from writeskew.sandbox.guard import connect as guarded_connect

SNAPSHOT_TABLE_PREFIX = "ws_snap_"
NUMERIC_TYPES = frozenset({"int2", "int4", "int8", "numeric", "float4", "float8"})


class Column(NamedTuple):
    table: str
    name: str
    type_name: str  # pg_type.typname, e.g. int4, numeric, timestamp
    is_key: bool  # part of a primary key or a foreign key
    is_identity: bool  # GENERATED ... AS IDENTITY
    default: str | None  # the default expression, e.g. nextval('orders_id_seq'::regclass)


# One row per column of every plain or partitioned table in the schema (partitions are
# left out). A table with no columns still appears once, with NULL column fields.
_CATALOG_SQL = """
SELECT c.relname,
       a.attname,
       t.typname,
       EXISTS (
           SELECT 1 FROM pg_constraint k
           WHERE k.conrelid = c.oid AND k.contype IN ('p', 'f') AND a.attnum = ANY (k.conkey)
       ),
       a.attidentity <> '',
       pg_get_expr(d.adbin, d.adrelid)
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
LEFT JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
LEFT JOIN pg_type t ON t.oid = a.atttypid
LEFT JOIN pg_attrdef d ON d.adrelid = c.oid AND d.adnum = a.attnum
WHERE n.nspname = %s AND c.relkind IN ('r', 'p') AND NOT c.relispartition
ORDER BY c.relname, a.attnum
"""


def summable(column: Column) -> bool:
    """True for a numeric column whose value a correct run decides (not a generated ID)."""
    serial = column.default is not None and column.default.startswith("nextval(")
    return (
        column.type_name in NUMERIC_TYPES
        and not column.is_key
        and not column.is_identity
        and not serial
    )


def response_codes(statuses: Sequence[int]) -> list[int]:
    return sorted(set(statuses))


def to_number(value: Decimal) -> int | float:
    """A whole sum as int (59900, not 59900.00), anything else as float."""
    if value.is_finite() and value == value.to_integral_value():
        return int(value)
    return float(value)


def read_state(
    conn: psycopg.Connection, statuses: Sequence[int], *, schema: str = "public"
) -> NormalizedState:
    """Count and sum every table of `schema` over an open connection."""
    tables: dict[str, list[str]] = {}
    for row in conn.execute(_CATALOG_SQL, (schema,)):
        table, name = row[0], row[1]
        if table.startswith(SNAPSHOT_TABLE_PREFIX):
            continue
        columns = tables.setdefault(table, [])
        if name is not None and summable(Column(*row)):
            columns.append(name)

    metrics: dict[str, int | float | list[int]] = {}
    for table in sorted(tables):
        columns = tables[table]
        count, *sums = _count_and_sums(conn, schema, table, columns)
        metrics[f"{table}.count"] = count
        for name, total in zip(columns, sums, strict=True):
            metrics[f"{table}.{name}.sum"] = to_number(total)
    metrics["response.codes"] = response_codes(statuses)
    return NormalizedState(metrics=metrics)


def normalize(
    dsn: str,
    statuses: Sequence[int],
    *,
    allowed_hosts: Iterable[str],
    schema: str = "public",
) -> NormalizedState:
    """Connect to the sandbox database through the guard (S1-B-03) and read its state in
    one read-only snapshot. `allowed_hosts`: the sandbox's database hosts (the guard's list)."""
    with guarded_connect(dsn, allowed_hosts=allowed_hosts) as conn:
        conn.read_only = True
        conn.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
        return read_state(conn, statuses, schema=schema)


def _count_and_sums(
    conn: psycopg.Connection, schema: str, table: str, columns: list[str]
) -> tuple[int, ...]:
    query = sql.SQL("SELECT {} FROM {}").format(
        sql.SQL(", ").join(
            [
                sql.SQL("count(*)"),
                *(
                    sql.SQL("coalesce(sum({}::numeric), 0)").format(sql.Identifier(c))
                    for c in columns
                ),
            ]
        ),
        sql.Identifier(schema, table),
    )
    row = conn.execute(query).fetchone()
    assert row is not None  # an aggregate without GROUP BY always returns one row
    return tuple(row)
