"""Normalization against a real PostgreSQL (skips when WRITESKEW_TEST_PG is not set)."""

from __future__ import annotations

from writeskew.core.models import Difference, NormalizedState
from writeskew.oracle.compare import compare
from writeskew.oracle.normalize import read_state

# What SQLAlchemy 2 emits for racebench/apps/bookshop/planted/app/models.py (printed with
# CreateTable on the PostgreSQL dialect). A literal, so importing the app is not needed.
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

# The bookshop seed (app/init_db.py, 3 users instead of 50) after one serial checkout of
# "The Last Copy": its stock went from 1 to 0 and one order was written.
BOOKSHOP_AFTER_ONE_SALE = """
INSERT INTO users (id, name) VALUES (1, 'user 1'), (2, 'user 2'), (3, 'user 3');
INSERT INTO books (id, title, price_paise, stock) VALUES
    (3, 'Notes on Distributed Ledgers', 49900, 12),
    (7, 'The Last Copy', 59900, 0),
    (11, 'Field Guide to Postgres Locks', 39900, 5);
INSERT INTO orders (user_id, book_id, qty, total_paise) VALUES (1, 7, 1, 59900);
"""


def test_bookshop_metrics_are_counts_and_sums_without_keys_or_timestamps(make_schema, pg) -> None:
    schema = make_schema(BOOKSHOP_DDL + BOOKSHOP_AFTER_ONE_SALE)
    state = read_state(pg, [201, 409], schema=schema)
    assert state == NormalizedState(
        metrics={
            "books.count": 3,
            "books.price_paise.sum": 149700,
            "books.stock.sum": 17,
            "books.title.dupes": 0,
            "orders.count": 1,
            "orders.qty.sum": 1,
            "orders.total_paise.sum": 59900,
            "users.count": 3,
            "users.name.dupes": 0,
            "response.codes": [201, 409],
        }
    )
    for skipped in ("orders.id.sum", "orders.book_id.sum", "orders.user_id.sum", "books.id.sum"):
        assert skipped not in state.metrics
    assert not [m for m in state.metrics if "created_at" in m]


def test_row_order_and_generated_ids_do_not_change_the_state(make_schema, pg) -> None:
    """Same rows, written in a different order with different generated IDs. The float
    column sums to 0 or 1 under plain float addition, depending on row order."""
    ddl = "CREATE TABLE parcels (id SERIAL PRIMARY KEY, weight DOUBLE PRECISION NOT NULL);"
    one_order = make_schema(ddl + "INSERT INTO parcels (weight) VALUES (1e16), (1.0), (-1e16);")
    other_order = make_schema(
        ddl + "INSERT INTO parcels (id, weight) VALUES (30, -1e16), (10, 1e16), (20, 1.0);"
    )
    first = read_state(pg, [201, 409, 409], schema=one_order)
    second = read_state(pg, [409, 201, 409], schema=other_order)
    assert first == second
    assert first.metrics == {
        "parcels.count": 3,
        "parcels.weight.sum": 1,
        "response.codes": [201, 409],
    }


def test_identity_serial_and_composite_keys_are_not_summed(make_schema, pg) -> None:
    schema = make_schema(
        """
        CREATE TABLE order_lines (
            order_id INTEGER NOT NULL,
            line_no INTEGER NOT NULL,
            ticket BIGINT GENERATED ALWAYS AS IDENTITY,
            batch SERIAL,
            qty SMALLINT NOT NULL,
            price NUMERIC(10, 2) NOT NULL,
            weight REAL,
            PRIMARY KEY (order_id, line_no)
        );
        INSERT INTO order_lines (order_id, line_no, qty, price, weight) VALUES
            (1, 1, 2, 10.25, 0.5),
            (1, 2, 1, 5.25, NULL);
        """
    )
    assert read_state(pg, [201], schema=schema).metrics == {
        "order_lines.count": 2,
        "order_lines.qty.sum": 3,
        "order_lines.price.sum": 15.5,
        "order_lines.weight.sum": 0.5,
        "response.codes": [201],
    }


def test_only_the_apps_own_tables_count(make_schema, pg) -> None:
    """Skipped: writeskew's snapshot copies (ws_snap_*), views, and partitions (the
    partitioned parent already counts their rows)."""
    schema = make_schema(
        """
        CREATE TABLE books (id SERIAL PRIMARY KEY, stock INTEGER NOT NULL);
        INSERT INTO books (stock) VALUES (1), (4);
        CREATE TABLE ws_snap_books AS TABLE books;
        CREATE VIEW low_stock AS SELECT * FROM books WHERE stock < 2;
        CREATE TABLE events (kind TEXT NOT NULL, amount INTEGER NOT NULL) PARTITION BY LIST (kind);
        CREATE TABLE events_a PARTITION OF events FOR VALUES IN ('a');
        CREATE TABLE events_b PARTITION OF events FOR VALUES IN ('b');
        INSERT INTO events VALUES ('a', 5), ('b', 7);
        """
    )
    assert read_state(pg, [201], schema=schema).metrics == {
        "books.count": 2,
        "books.stock.sum": 5,
        "events.count": 2,
        "events.amount.sum": 12,
        "events.kind.dupes": 0,
        "response.codes": [201],
    }


def test_an_empty_table_counts_zero_and_sums_zero(make_schema, pg) -> None:
    schema = make_schema("CREATE TABLE coupons (id SERIAL PRIMARY KEY, uses INTEGER NOT NULL);")
    assert read_state(pg, [], schema=schema).metrics == {
        "coupons.count": 0,
        "coupons.uses.sum": 0,
        "response.codes": [],
    }


# The planted bookshop's users table after S2-B-01: no unique constraint on email.
USERS_DDL = """
CREATE TABLE users (
    id SERIAL PRIMARY KEY,
    email VARCHAR(200) NOT NULL,
    name VARCHAR(80) NOT NULL
);
"""


def test_duplicate_emails_show_in_the_difference(make_schema, pg) -> None:
    """Two sign-ups with the same email: one at a time the second gets 409, at once both
    insert. The count says 1 more user; `dupes` says it is the same email twice."""
    serial = make_schema(USERS_DDL + "INSERT INTO users (email, name) VALUES ('a@x.in', 'A');")
    burst = make_schema(
        USERS_DDL + "INSERT INTO users (email, name) VALUES ('a@x.in', 'A'), ('a@x.in', 'B');"
    )
    differences = compare(
        read_state(pg, [201, 409], schema=serial), read_state(pg, [201], schema=burst)
    )
    assert Difference(metric="users.email.dupes", serial=0, burst=1) in differences
    assert Difference(metric="users.name.dupes", serial=0, burst=0) not in differences


def test_unique_columns_are_not_counted_and_nulls_are_not_duplicates(make_schema, pg) -> None:
    schema = make_schema(
        """
        CREATE TABLE accounts (
            id SERIAL PRIMARY KEY,
            email TEXT NOT NULL UNIQUE,
            handle TEXT,
            nickname TEXT,
            code CHAR(3),
            team TEXT,
            role TEXT,
            UNIQUE (team, role)
        );
        CREATE UNIQUE INDEX accounts_handle ON accounts (handle);
        CREATE UNIQUE INDEX accounts_code_live ON accounts (code) WHERE team = 'live';
        INSERT INTO accounts (email, handle, nickname, code, team, role) VALUES
            ('a@x.in', 'a', NULL, 'abc', 'red', 'lead'),
            ('b@x.in', 'b', NULL, 'abc', 'red', 'dev'),
            ('c@x.in', NULL, 'cee', 'abc', 'blue', 'dev');
        """
    )
    metrics = read_state(pg, [201], schema=schema).metrics
    assert "accounts.email.dupes" not in metrics  # UNIQUE constraint
    assert "accounts.handle.dupes" not in metrics  # unique index
    assert metrics["accounts.nickname.dupes"] == 0  # two NULLs are not the same value
    assert metrics["accounts.code.dupes"] == 2  # a partial unique index allows repeats
    assert metrics["accounts.team.dupes"] == 1  # unique only together with role
    assert metrics["accounts.role.dupes"] == 1
