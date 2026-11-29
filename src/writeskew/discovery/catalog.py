"""Database catalog inspection for PostgreSQL (Lane A, FR-2).

Reads tables, columns with types, primary keys, unique constraints, unique
indexes (including partial unique indexes with predicates), check constraints,
and foreign keys directly from pg_catalog.
"""

from __future__ import annotations

from collections.abc import ItemsView, Iterable, Iterator, ValuesView
from dataclasses import dataclass, field
from typing import Any

import psycopg

from writeskew.sandbox.guard import connect as guarded_connect

NUMERIC_TYPES = frozenset(
    {
        "int2",
        "int4",
        "int8",
        "numeric",
        "float4",
        "float8",
        "money",
        "smallint",
        "integer",
        "bigint",
        "decimal",
        "real",
        "double precision",
    }
)


@dataclass(frozen=True)
class ColumnInfo:
    """Metadata for one table column."""

    name: str
    type_name: str
    nullable: bool = True
    default: str | None = None

    @property
    def is_numeric(self) -> bool:
        """True if the column is a numeric type."""
        return self.type_name.lower() in NUMERIC_TYPES


@dataclass(frozen=True)
class UniqueIndex:
    """A unique constraint or unique index on a table."""

    name: str
    columns: tuple[str, ...]
    predicate: str | None = None
    is_constraint: bool = False

    @property
    def is_partial(self) -> bool:
        """True if this is a partial unique index with a WHERE clause."""
        return self.predicate is not None


@dataclass(frozen=True)
class CheckConstraint:
    """A CHECK constraint on a table."""

    name: str
    clause: str


@dataclass(frozen=True)
class ForeignKey:
    """A foreign key constraint linking source columns to a target table."""

    name: str
    columns: tuple[str, ...]
    target_table: str
    target_columns: tuple[str, ...]


@dataclass
class TableCatalog:
    """Catalog metadata for a single database table."""

    name: str
    columns: list[ColumnInfo] = field(default_factory=list)
    primary_key: list[str] = field(default_factory=list)
    unique_indexes: list[UniqueIndex] = field(default_factory=list)
    check_constraints: list[CheckConstraint] = field(default_factory=list)
    foreign_keys: list[ForeignKey] = field(default_factory=list)

    @property
    def column_names(self) -> set[str]:
        """All column names in this table."""
        return {c.name for c in self.columns}

    @property
    def numeric_columns(self) -> set[str]:
        """Names of numeric columns in this table."""
        return {c.name for c in self.columns if c.is_numeric}

    def is_unique(
        self,
        columns: tuple[str, ...] | list[str] | set[str] | Iterable[str],
        *,
        allow_superkey: bool = False,
    ) -> bool:
        """Check if the given columns form a guaranteed unique key.

        Returns True if covered by a primary key or a non-partial unique constraint/index.
        Partial unique indexes are not considered unconditionally unique.
        If allow_superkey is True, returns True if the columns contain any unique key.
        """
        col_set = {c.lower() for c in columns}
        if not col_set:
            return False
        if self.primary_key:
            pk_set = {c.lower() for c in self.primary_key}
            if pk_set and ((pk_set == col_set) or (allow_superkey and pk_set.issubset(col_set))):
                return True
        for u in self.unique_indexes:
            if u.is_partial:
                continue
            u_set = {c.lower() for c in u.columns}
            if not u_set:
                continue
            if (u_set == col_set) or (allow_superkey and u_set.issubset(col_set)):
                return True
        return False


@dataclass
class Catalog:
    """Full database catalog metadata across all inspected tables."""

    tables: dict[str, TableCatalog] = field(default_factory=dict)

    def table(self, name: str) -> TableCatalog | None:
        """Get table metadata by name (case-insensitive)."""
        return self.tables.get(name.lower())

    def __getitem__(self, name: str) -> TableCatalog:
        t = self.table(name)
        if t is None:
            raise KeyError(f"Table '{name}' not found in catalog")
        return t

    def __contains__(self, name: str) -> bool:
        return self.table(name) is not None

    def __len__(self) -> int:
        return len(self.tables)

    def __iter__(self) -> Iterator[str]:
        return iter(self.tables)

    def values(self) -> ValuesView[TableCatalog]:
        return self.tables.values()

    def items(self) -> ItemsView[str, TableCatalog]:
        return self.tables.items()


_COLUMNS_SQL = """
SELECT
    c.relname AS table_name,
    a.attname AS column_name,
    t.typname AS type_name,
    COALESCE(NOT a.attnotnull, true) AS nullable,
    pg_get_expr(d.adbin, d.adrelid) AS default_val
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
LEFT JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
LEFT JOIN pg_type t ON t.oid = a.atttypid
LEFT JOIN pg_attrdef d ON d.adrelid = c.oid AND d.adnum = a.attnum
WHERE n.nspname = %s
  AND c.relkind IN ('r', 'p')
  AND NOT c.relispartition
ORDER BY c.relname, a.attnum;
"""

_INDEXES_SQL = """
SELECT
    c.relname AS table_name,
    idx_c.relname AS index_name,
    con.conname AS constraint_name,
    i.indisprimary,
    i.indisunique,
    i.indpred IS NOT NULL AS is_partial,
    pg_get_expr(i.indpred, i.indrelid) AS predicate,
    ARRAY(
        SELECT a.attname
        FROM unnest(string_to_array(i.indkey::text, ' ')::int[]) WITH ORDINALITY AS k(attnum, ord)
        JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = k.attnum
        WHERE k.ord <= i.indnkeyatts
        ORDER BY k.ord
    ) AS columns
FROM pg_index i
JOIN pg_class c ON c.oid = i.indrelid
JOIN pg_class idx_c ON idx_c.oid = i.indexrelid
JOIN pg_namespace n ON n.oid = c.relnamespace
LEFT JOIN pg_constraint con ON con.conindid = i.indexrelid AND con.contype IN ('p', 'u')
WHERE n.nspname = %s
  AND (i.indisprimary OR i.indisunique)
  AND c.relkind IN ('r', 'p')
  AND NOT c.relispartition
  AND NOT (0 = ANY((string_to_array(i.indkey::text, ' ')::int[])[1:i.indnkeyatts]))
ORDER BY c.relname, idx_c.relname;
"""

_CHECKS_SQL = """
SELECT
    c.relname AS table_name,
    con.conname AS constraint_name,
    pg_get_expr(con.conbin, con.conrelid) AS clause
FROM pg_constraint con
JOIN pg_class c ON c.oid = con.conrelid
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = %s
  AND con.contype = 'c'
  AND c.relkind IN ('r', 'p')
ORDER BY c.relname, con.conname;
"""

_FKS_SQL = """
SELECT
    c.relname AS source_table,
    con.conname AS constraint_name,
    ARRAY(
        SELECT a.attname
        FROM unnest(con.conkey) WITH ORDINALITY AS k(attnum, ord)
        JOIN pg_attribute a ON a.attrelid = con.conrelid AND a.attnum = k.attnum
        ORDER BY k.ord
    ) AS source_columns,
    ref_c.relname AS target_table,
    ARRAY(
        SELECT ref_a.attname
        FROM unnest(con.confkey) WITH ORDINALITY AS k(attnum, ord)
        JOIN pg_attribute ref_a ON ref_a.attrelid = con.confrelid AND ref_a.attnum = k.attnum
        ORDER BY k.ord
    ) AS target_columns
FROM pg_constraint con
JOIN pg_class c ON c.oid = con.conrelid
JOIN pg_class ref_c ON ref_c.oid = con.confrelid
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = %s
  AND con.contype = 'f'
  AND c.relkind IN ('r', 'p')
ORDER BY c.relname, con.conname;
"""


def _read_catalog_from_connection(conn: psycopg.Connection, schema: str) -> Catalog:
    """Execute catalog queries over an active database connection."""
    tables: dict[str, TableCatalog] = {}

    with conn.cursor() as cur:
        # 1. Tables and columns
        cur.execute(_COLUMNS_SQL, (schema,))
        for table_name, col_name, type_name, nullable, default_val in cur.fetchall():
            key = table_name.lower()
            if key not in tables:
                tables[key] = TableCatalog(name=table_name)
            if col_name is not None:
                tables[key].columns.append(
                    ColumnInfo(
                        name=col_name,
                        type_name=type_name or "unknown",
                        nullable=nullable,
                        default=default_val,
                    )
                )

        # 2. Primary keys and Unique constraints/indexes
        cur.execute(_INDEXES_SQL, (schema,))
        for (
            table_name,
            idx_name,
            con_name,
            is_pk,
            is_unique,
            _is_partial,
            predicate,
            col_names,
        ) in cur.fetchall():
            key = table_name.lower()
            tbl = tables.get(key)
            if not tbl:
                continue
            cols_tuple = tuple(col_names or [])
            if not cols_tuple:
                continue
            if is_pk:
                tbl.primary_key = list(col_names or [])
            elif is_unique:
                tbl.unique_indexes.append(
                    UniqueIndex(
                        name=con_name or idx_name,
                        columns=cols_tuple,
                        predicate=predicate,
                        is_constraint=con_name is not None,
                    )
                )

        # 3. Check constraints
        cur.execute(_CHECKS_SQL, (schema,))
        for table_name, con_name, clause in cur.fetchall():
            key = table_name.lower()
            tbl = tables.get(key)
            if not tbl:
                continue
            tbl.check_constraints.append(
                CheckConstraint(
                    name=con_name,
                    clause=clause or "",
                )
            )

        # 4. Foreign keys
        cur.execute(_FKS_SQL, (schema,))
        for src_table, con_name, src_cols, tgt_table, tgt_cols in cur.fetchall():
            key = src_table.lower()
            tbl = tables.get(key)
            if not tbl:
                continue
            tbl.foreign_keys.append(
                ForeignKey(
                    name=con_name,
                    columns=tuple(src_cols or []),
                    target_table=tgt_table,
                    target_columns=tuple(tgt_cols or []),
                )
            )

    return Catalog(tables=tables)


_CATALOG_CACHE: dict[tuple[str, str], Catalog] = {}


def clear_catalog_cache() -> None:
    """Clear in-memory catalog cache (S4-A-03)."""
    _CATALOG_CACHE.clear()


def read_catalog(
    target: str | psycopg.Connection | Any,
    *,
    schema: str = "public",
    allowed_hosts: Iterable[str] | frozenset[str] | None = None,
    use_cache: bool = True,
) -> Catalog:
    """Read catalog constraints, indexes, keys, and columns for a given schema.

    Target can be:
      - An open psycopg.Connection
      - A Sandbox instance providing connect()
      - A DSN string (always validated via guarded_connect against allowed_hosts)

    When use_cache=True, results are cached per connection string/target to avoid
    re-querying pg_catalog repeatedly during discovery passes (S4-A-03).
    """
    cache_key: tuple[str, str] | None = None
    if use_cache:
        target_id = ""
        if isinstance(target, str):
            target_id = target
        elif hasattr(target, "dsn") and getattr(target, "dsn", None):
            target_id = str(target.dsn)
        elif hasattr(target, "_cached_dsn") and getattr(target, "_cached_dsn", None):
            target_id = str(target._cached_dsn)
        elif hasattr(target, "base_url") and getattr(target, "base_url", None):
            target_id = str(target.base_url)
        elif hasattr(target, "project_name") and getattr(target, "project_name", None):
            target_id = str(target.project_name)

        if target_id:
            cache_key = (target_id, schema)
            if cache_key in _CATALOG_CACHE:
                return _CATALOG_CACHE[cache_key]

    catalog: Catalog
    if isinstance(target, psycopg.Connection):
        catalog = _read_catalog_from_connection(target, schema=schema)
    elif hasattr(target, "connect") and callable(target.connect):
        with target.connect() as conn:
            catalog = _read_catalog_from_connection(conn, schema=schema)
    elif isinstance(target, str):
        with guarded_connect(target, allowed_hosts=allowed_hosts or ()) as conn:
            catalog = _read_catalog_from_connection(conn, schema=schema)
    else:
        raise TypeError(f"Unsupported target for read_catalog: {type(target).__name__}")

    if cache_key is not None:
        _CATALOG_CACHE[cache_key] = catalog

    return catalog
