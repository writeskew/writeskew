"""Turn any PostgreSQL database into a NormalizedState, with no app-specific code (FR-16).

For every table in the app's schema:

    <table>.count           row count
    <table>.<column>.sum    sum of each numeric column that is not a primary key, not a
                            foreign key, and not an identity or serial column
    <table>.<column>.dupes  number of non-NULL values minus number of distinct values, for
                            each text column that is not a key and has no single-column
                            unique constraint or index (S2-C-01). Two sign-ups with the
                            same email make `users.email.dupes` 1.
    stub.<name>.calls       calls recorded by each third-party stub since the last restore
                            (from `sandbox.stub_calls()`, S3-C-01; 0 when none were made)

plus `response.codes`, the sorted set of HTTP statuses of the run.

Left out on purpose, because they differ between two correct runs: generated IDs (keys,
identity and serial columns), timestamps and every other column that is not numeric or
text, and row order. Also skipped: writeskew's own snapshot copies (`ws_snap_*`, S1-B-02),
views, and the partitions of a partitioned table (the parent counts their rows).

Every sum is taken over `numeric`, so a float column gives the same total whatever order
the rows are stored in.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from decimal import Decimal
from typing import NamedTuple

import psycopg
from psycopg import sql

from writeskew.core.interfaces import Sandbox
from writeskew.core.models import NormalizedState
from writeskew.sandbox.guard import connect as guarded_connect

SNAPSHOT_TABLE_PREFIX = "ws_snap_"
NUMERIC_TYPES = frozenset({"int2", "int4", "int8", "numeric", "float4", "float8"})
TEXT_TYPES = frozenset({"text", "varchar", "bpchar", "citext"})


class Column(NamedTuple):
    table: str
    name: str
    type_name: str  # pg_type.typname, e.g. int4, numeric, timestamp
    is_key: bool  # part of a primary key or a foreign key
    is_identity: bool  # GENERATED ... AS IDENTITY
    default: str | None  # the default expression, e.g. nextval('orders_id_seq'::regclass)
    is_unique: bool = False  # alone in a unique constraint or a full (not partial) unique index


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
       pg_get_expr(d.adbin, d.adrelid),
       EXISTS (
           SELECT 1 FROM pg_index i
           WHERE i.indrelid = c.oid AND i.indisunique AND i.indpred IS NULL
             AND i.indnkeyatts = 1 AND i.indkey[0] = a.attnum
       )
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


def dupe_counted(column: Column) -> bool:
    """True for a text column that may hold the same value twice (no key, no unique rule).

    Integer columns follow once lane A's catalog (S2-A-01) tells which ones hold values a
    user chose; until then only text columns are counted.
    """
    return column.type_name in TEXT_TYPES and not column.is_key and not column.is_unique


def response_codes(statuses: Sequence[int]) -> list[int]:
    return sorted(set(statuses))


_STUB_SERVICE = {
    "stripe": "payments",
    "razorpay": "payments",
    "sendgrid": "email",
    "twilio": "sms",
}


def stub_metrics(calls: Mapping[str, int] | Sandbox | None = None) -> dict[str, int]:
    """Turn `sandbox.stub_calls()` (or a service-to-count map) into `stub.<name>.calls`."""
    if calls is None:
        return {}
    if isinstance(calls, Mapping):
        raw: Mapping[str, int] = calls
    else:
        try:
            raw = calls.stub_calls()
        except NotImplementedError:
            return {}
    by_service: dict[str, int] = {}
    for name, count in raw.items():
        service = _STUB_SERVICE.get(name, name)
        by_service[service] = by_service.get(service, 0) + int(count)
    return {f"stub.{service}.calls": by_service[service] for service in sorted(by_service)}


def to_number(value: Decimal) -> int | float:
    """A whole sum as int (59900, not 59900.00), anything else as float."""
    if value.is_finite() and value == value.to_integral_value():
        return int(value)
    return float(value)


def read_state(
    conn: psycopg.Connection,
    statuses: Sequence[int],
    *,
    schema: str = "public",
    stub_calls: Mapping[str, int] | Sandbox | None = None,
) -> NormalizedState:
    """Count, sum and count duplicates in every table of `schema` over an open connection."""
    tables: dict[str, _Measured] = {}
    for row in conn.execute(_CATALOG_SQL, (schema,)):
        table, name = row[0], row[1]
        if table.startswith(SNAPSHOT_TABLE_PREFIX):
            continue
        measured = tables.setdefault(table, _Measured([], []))
        if name is None:
            continue
        column = Column(*row)
        if summable(column):
            measured.sums.append(name)
        if dupe_counted(column):
            measured.dupes.append(name)

    metrics: dict[str, int | float | list[int]] = {}
    for table in sorted(tables):
        measured = tables[table]
        count, *values = _aggregates(conn, schema, table, measured)
        sums, dupes = values[: len(measured.sums)], values[len(measured.sums) :]
        metrics[f"{table}.count"] = count
        for name, total in zip(measured.sums, sums, strict=True):
            metrics[f"{table}.{name}.sum"] = to_number(total)
        for name, extra in zip(measured.dupes, dupes, strict=True):
            metrics[f"{table}.{name}.dupes"] = extra
    metrics["response.codes"] = response_codes(statuses)
    metrics.update(stub_metrics(stub_calls))
    return NormalizedState(metrics=metrics)


def normalize(
    dsn: str,
    statuses: Sequence[int],
    *,
    allowed_hosts: Iterable[str],
    schema: str = "public",
    stub_calls: Mapping[str, int] | Sandbox | None = None,
) -> NormalizedState:
    """Connect to the sandbox database through the guard (S1-B-03) and read its state in
    one read-only snapshot. `allowed_hosts`: the sandbox's database hosts (the guard's list)."""
    with guarded_connect(dsn, allowed_hosts=allowed_hosts) as conn:
        conn.read_only = True
        conn.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
        return read_state(conn, statuses, schema=schema, stub_calls=stub_calls)


class _Measured(NamedTuple):
    sums: list[str]  # columns to sum
    dupes: list[str]  # columns to count duplicates in


def _aggregates(
    conn: psycopg.Connection, schema: str, table: str, measured: _Measured
) -> tuple[int, ...]:
    """count(*), then one sum per `measured.sums`, then one duplicate count per `.dupes`."""
    query = sql.SQL("SELECT {} FROM {}").format(
        sql.SQL(", ").join(
            [
                sql.SQL("count(*)"),
                *(
                    sql.SQL("coalesce(sum({}::numeric), 0)").format(sql.Identifier(c))
                    for c in measured.sums
                ),
                *(
                    sql.SQL("count({0}) - count(DISTINCT {0})").format(sql.Identifier(c))
                    for c in measured.dupes
                ),
            ]
        ),
        sql.Identifier(schema, table),
    )
    row = conn.execute(query).fetchone()
    assert row is not None  # an aggregate without GROUP BY always returns one row
    return tuple(row)
