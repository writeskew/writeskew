"""Tests for database catalog inspection (Lane A, S2-A-01).

Verifies reading table columns, primary keys, unique constraints, unique indexes
(including partial unique indexes with predicates), check constraints, and foreign keys
from pg_catalog.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable, Iterator

import psycopg
import pytest
from psycopg import sql

from writeskew.discovery.catalog import (
    Catalog,
    ColumnInfo,
    TableCatalog,
    UniqueIndex,
    read_catalog,
)
from writeskew.sandbox.guard import OutsideSandboxError

BOOKSHOP_DDL = """
CREATE TABLE books (
    id SERIAL NOT NULL,
    title VARCHAR(200) NOT NULL,
    price_paise INTEGER NOT NULL,
    stock INTEGER NOT NULL,
    PRIMARY KEY (id)
);
CREATE TABLE users (
    id SERIAL NOT NULL,
    name VARCHAR(80) NOT NULL,
    PRIMARY KEY (id)
);
CREATE TABLE orders (
    id SERIAL NOT NULL,
    user_id INTEGER NOT NULL,
    book_id INTEGER NOT NULL,
    qty INTEGER NOT NULL,
    total_paise INTEGER NOT NULL,
    created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(user_id) REFERENCES users (id),
    FOREIGN KEY(book_id) REFERENCES books (id)
);
"""


# ---------------------------------------------------------------------------
# Unit tests without database
# ---------------------------------------------------------------------------


def test_column_info_numeric_types() -> None:
    """Verify is_numeric identifies integer, float, and numeric columns."""
    assert ColumnInfo(name="price", type_name="int4").is_numeric
    assert ColumnInfo(name="count", type_name="int8").is_numeric
    assert ColumnInfo(name="amount", type_name="numeric").is_numeric
    assert ColumnInfo(name="rate", type_name="float8").is_numeric

    assert not ColumnInfo(name="title", type_name="varchar").is_numeric
    assert not ColumnInfo(name="bio", type_name="text").is_numeric
    assert not ColumnInfo(name="active", type_name="bool").is_numeric
    assert not ColumnInfo(name="created", type_name="timestamp").is_numeric


def test_unique_index_properties() -> None:
    """Verify is_partial distinguishes partial and standard unique indexes."""
    standard = UniqueIndex(name="uq_email", columns=("email",), predicate=None)
    assert not standard.is_partial

    partial = UniqueIndex(
        name="idx_active_email",
        columns=("email",),
        predicate="(deleted_at IS NULL)",
    )
    assert partial.is_partial


def test_table_catalog_is_unique() -> None:
    """Verify is_unique identifies guaranteed unique keys, excluding partial indexes."""
    table = TableCatalog(
        name="users",
        primary_key=["id"],
        unique_indexes=[
            UniqueIndex(name="users_email_key", columns=("email",), predicate=None),
            UniqueIndex(
                name="idx_active_username",
                columns=("username",),
                predicate="(deleted_at IS NULL)",
            ),
        ],
    )

    # Primary key is unique (case-insensitive)
    assert table.is_unique(["id"])
    assert table.is_unique(("id",))
    assert table.is_unique(["ID"])

    # Plain unique constraint is unique
    assert table.is_unique(["email"])
    assert table.is_unique(["EMAIL"])

    # Partial unique index is NOT guaranteed globally unique
    assert not table.is_unique(["username"])

    # Superkey support
    assert not table.is_unique(["id", "created_at"])
    assert table.is_unique(["id", "created_at"], allow_superkey=True)
    assert not table.is_unique(["username", "created_at"], allow_superkey=True)

    # Non-unique column or arbitrary column is not unique
    assert not table.is_unique(["created_at"])
    assert not table.is_unique([])


def test_catalog_lookup_and_table_access() -> None:
    """Verify case-insensitive table lookup and mapping interface in Catalog."""
    catalog = Catalog(tables={"users": TableCatalog(name="users")})

    assert len(catalog) == 1
    assert list(catalog) == ["users"]
    assert len(list(catalog.values())) == 1
    assert len(list(catalog.items())) == 1

    assert "users" in catalog
    assert "Users" in catalog
    assert "USERS" in catalog
    assert "books" not in catalog

    assert catalog.table("users") is not None
    assert catalog.table("USERS") is not None
    assert catalog.table("books") is None

    assert catalog["users"].name == "users"
    assert catalog["USERS"].name == "users"

    with pytest.raises(KeyError, match="not found in catalog"):
        _ = catalog["unknown"]


def test_unsupported_target_raises_type_error() -> None:
    """read_catalog raises TypeError for unsupported object types."""
    with pytest.raises(TypeError, match="Unsupported target"):
        read_catalog(12345)  # type: ignore[arg-type]


def test_empty_unique_index_does_not_corrupt_is_unique() -> None:
    """Empty unique indexes or primary keys do not grant uniqueness under allow_superkey."""
    table = TableCatalog(
        name="items",
        primary_key=[],
        unique_indexes=[
            UniqueIndex(name="idx_empty", columns=(), predicate=None),
        ],
    )
    assert not table.is_unique(["id"])
    assert not table.is_unique(["id"], allow_superkey=True)
    assert not table.is_unique([])


def test_dsn_target_enforces_sandbox_guard() -> None:
    """read_catalog with a DSN string always validates through the sandbox guard."""
    with pytest.raises(OutsideSandboxError, match="outside the sandbox"):
        read_catalog(
            "postgresql://postgres:postgres@localhost:5432/postgres",
            allowed_hosts={"db"},
        )

    with pytest.raises(OutsideSandboxError, match="No internal sandbox services"):
        read_catalog("postgresql://postgres:postgres@db:5432/postgres")


# ---------------------------------------------------------------------------
# PostgreSQL integration tests (requires WRITESKEW_TEST_PG)
# ---------------------------------------------------------------------------


@pytest.fixture
def pg(pg_dsn: str) -> Iterator[psycopg.Connection]:
    with psycopg.connect(pg_dsn, autocommit=True) as conn:
        yield conn


@pytest.fixture
def make_schema(pg: psycopg.Connection) -> Iterator[Callable[[str], str]]:
    """Create a temporary schema, execute DDL, and drop after test."""
    made: list[str] = []

    def make(ddl: str) -> str:
        name = f"ws_cat_test_{uuid.uuid4().hex[:10]}"
        made.append(name)
        pg.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(name)))
        pg.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(name)))
        pg.execute(ddl.encode())
        pg.execute("RESET search_path")
        return name

    yield make
    for name in made:
        pg.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(name)))


def test_unique_constraints_and_unique_indexes_are_both_found(make_schema, pg) -> None:
    """AC: Unique constraints and unique indexes are both found."""
    ddl = """
    CREATE TABLE users (
        id SERIAL PRIMARY KEY,
        email VARCHAR(100) UNIQUE,
        username VARCHAR(50) NOT NULL,
        phone VARCHAR(20)
    );
    CREATE UNIQUE INDEX idx_user_username ON users (username);
    """
    schema = make_schema(ddl)
    catalog = read_catalog(pg, schema=schema)

    assert "users" in catalog
    tbl = catalog["users"]

    # Both unique constraint (email) and unique index (username) are captured
    unique_names = {u.name for u in tbl.unique_indexes}
    assert any("email" in name for name in unique_names)
    assert "idx_user_username" in unique_names

    # Check is_unique functionality on columns
    assert tbl.is_unique(["id"])
    assert tbl.is_unique(["email"])
    assert tbl.is_unique(["username"])
    assert not tbl.is_unique(["phone"])


def test_partial_unique_index_keeps_predicate(make_schema, pg) -> None:
    """AC: Partial unique indexes keep their predicate."""
    ddl = """
    CREATE TABLE accounts (
        id SERIAL PRIMARY KEY,
        email VARCHAR(100) NOT NULL,
        deleted_at TIMESTAMP
    );
    CREATE UNIQUE INDEX idx_active_email ON accounts (email) WHERE deleted_at IS NULL;
    """
    schema = make_schema(ddl)
    catalog = read_catalog(pg, schema=schema)

    tbl = catalog["accounts"]
    partial_indexes = [u for u in tbl.unique_indexes if u.is_partial]

    assert len(partial_indexes) == 1
    p_idx = partial_indexes[0]
    assert p_idx.name == "idx_active_email"
    assert p_idx.columns == ("email",)
    assert p_idx.predicate is not None
    assert "deleted_at IS NULL" in p_idx.predicate

    # Partial unique index does not grant global is_unique
    assert not tbl.is_unique(["email"])


def test_check_constraints_and_foreign_keys(make_schema, pg) -> None:
    """Verify check constraint text and foreign key relationships."""
    ddl = """
    CREATE TABLE warehouses (
        id SERIAL PRIMARY KEY,
        name VARCHAR(50) NOT NULL
    );
    CREATE TABLE inventory (
        id SERIAL PRIMARY KEY,
        warehouse_id INTEGER NOT NULL REFERENCES warehouses(id),
        sku VARCHAR(20) NOT NULL,
        stock INTEGER NOT NULL CHECK (stock >= 0)
    );
    """
    schema = make_schema(ddl)
    catalog = read_catalog(pg, schema=schema)

    inv = catalog["inventory"]

    # Check constraints
    assert len(inv.check_constraints) >= 1
    stock_check = next(c for c in inv.check_constraints if "stock" in c.clause)
    assert "stock >= 0" in stock_check.clause

    # Foreign keys
    assert len(inv.foreign_keys) == 1
    fk = inv.foreign_keys[0]
    assert fk.target_table == "warehouses"
    assert fk.columns == ("warehouse_id",)
    assert fk.target_columns == ("id",)


def test_runs_in_under_200_ms_on_bookshop(make_schema, pg) -> None:
    """AC: Runs in under 200 ms on the bookshop."""
    schema = make_schema(BOOKSHOP_DDL)

    t0 = time.perf_counter()
    catalog = read_catalog(pg, schema=schema)
    duration_ms = (time.perf_counter() - t0) * 1000

    assert duration_ms < 200.0, f"read_catalog took {duration_ms:.2f} ms (limit: 200 ms)"

    assert "books" in catalog
    assert "users" in catalog
    assert "orders" in catalog

    books = catalog["books"]
    assert books.primary_key == ["id"]
    assert books.is_unique(["id"])
    assert "price_paise" in books.numeric_columns
    assert "stock" in books.numeric_columns

    orders = catalog["orders"]
    assert len(orders.foreign_keys) == 2
    fk_targets = {fk.target_table for fk in orders.foreign_keys}
    assert fk_targets == {"books", "users"}


def test_composite_unique_and_foreign_keys(make_schema, pg) -> None:
    """Verify composite unique constraints and composite foreign keys."""
    ddl = """
    CREATE TABLE orgs (
        id SERIAL PRIMARY KEY,
        code VARCHAR(10) NOT NULL UNIQUE
    );
    CREATE TABLE memberships (
        org_id INTEGER NOT NULL REFERENCES orgs(id),
        user_id INTEGER NOT NULL,
        role VARCHAR(20) NOT NULL,
        PRIMARY KEY (org_id, user_id),
        UNIQUE (org_id, role)
    );
    CREATE TABLE audit_logs (
        id SERIAL PRIMARY KEY,
        org_id INTEGER NOT NULL,
        user_id INTEGER NOT NULL,
        action VARCHAR(50) NOT NULL,
        FOREIGN KEY (org_id, user_id) REFERENCES memberships (org_id, user_id)
    );
    """
    schema = make_schema(ddl)
    catalog = read_catalog(pg, schema=schema)

    assert "memberships" in catalog
    assert "audit_logs" in catalog

    m = catalog["memberships"]
    assert set(m.primary_key) == {"org_id", "user_id"}
    assert m.is_unique(["org_id", "user_id"])
    assert m.is_unique(["org_id", "role"])
    assert not m.is_unique(["org_id"])

    audit = catalog["audit_logs"]
    assert len(audit.foreign_keys) == 1
    fk = audit.foreign_keys[0]
    assert fk.target_table == "memberships"
    assert fk.columns == ("org_id", "user_id")
    assert fk.target_columns == ("org_id", "user_id")


def test_expression_and_include_unique_indexes(make_schema, pg) -> None:
    """Verify expression indexes are excluded and INCLUDE indexes only keep key columns."""
    ddl = """
    CREATE TABLE accounts (
        id SERIAL PRIMARY KEY,
        email VARCHAR(100) NOT NULL,
        tenant_id INTEGER NOT NULL,
        display_name VARCHAR(100) NOT NULL
    );
    -- Expression indexes (must NOT be treated as table-column unique indexes)
    CREATE UNIQUE INDEX idx_exp_single ON accounts (lower(email));
    CREATE UNIQUE INDEX idx_exp_comp ON accounts (tenant_id, lower(email));

    -- INCLUDE index: key is email only; display_name is non-key payload
    CREATE UNIQUE INDEX idx_inc_email ON accounts (email) INCLUDE (display_name);
    """
    schema = make_schema(ddl)
    catalog = read_catalog(pg, schema=schema)

    tbl = catalog["accounts"]
    unique_names = {u.name for u in tbl.unique_indexes}

    # Expression indexes are safely excluded
    assert "idx_exp_single" not in unique_names
    assert "idx_exp_comp" not in unique_names

    # tenant_id is NOT falsely identified as unique
    assert not tbl.is_unique(["tenant_id"])
    assert not tbl.is_unique(["tenant_id"], allow_superkey=True)

    # INCLUDE index is found and keeps ONLY key columns
    assert "idx_inc_email" in unique_names
    inc_idx = next(u for u in tbl.unique_indexes if u.name == "idx_inc_email")
    assert inc_idx.columns == ("email",)

    # email is uniquely identified; payload column display_name is not required
    assert tbl.is_unique(["email"])
    assert not tbl.is_unique(["display_name"])
