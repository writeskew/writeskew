"""Snapshot and restore over a database connection, as the driver container does it.

Against a real PostgreSQL (skips when WRITESKEW_TEST_PG is not set). No Docker.
"""

from __future__ import annotations

import psycopg
import pytest

from writeskew.sandbox.snapshot import restore_over_connection, snapshot_over_connection

# What SQLAlchemy 2 emits for the bookshop (racebench/apps/bookshop/planted/app/models.py),
# with its seed (3 users instead of 50) and no orders yet.
BOOKSHOP = """
CREATE TABLE books (id SERIAL NOT NULL, title VARCHAR(200) NOT NULL,
    price_paise INTEGER NOT NULL, stock INTEGER NOT NULL, PRIMARY KEY (id));
CREATE TABLE users (id SERIAL NOT NULL, name VARCHAR(80) NOT NULL, PRIMARY KEY (id));
CREATE TABLE orders (id SERIAL NOT NULL, user_id INTEGER NOT NULL, book_id INTEGER NOT NULL,
    qty INTEGER NOT NULL, total_paise INTEGER NOT NULL,
    created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, PRIMARY KEY (id),
    FOREIGN KEY(user_id) REFERENCES users (id), FOREIGN KEY(book_id) REFERENCES books (id));
INSERT INTO users (id, name) VALUES (1, 'user 1'), (2, 'user 2'), (3, 'user 3');
INSERT INTO books (id, title, price_paise, stock) VALUES
    (3, 'Notes on Distributed Ledgers', 49900, 12),
    (7, 'The Last Copy', 59900, 1),
    (11, 'Field Guide to Postgres Locks', 39900, 5);
"""

# What an oversell burst leaves behind: 2 orders for the last copy, and stock at 0.
OVERSELL = """
INSERT INTO orders (user_id, book_id, qty, total_paise) VALUES (1, 7, 1, 59900), (2, 7, 1, 59900);
UPDATE books SET stock = 0 WHERE id = 7;
"""


def bookshop_facts(conn: psycopg.Connection) -> tuple[int, int, int, int]:
    """(orders, total stock, users, next order id). Takes the next order id, so call once."""
    row = conn.execute(
        "SELECT (SELECT count(*) FROM orders), (SELECT sum(stock) FROM books),"
        " (SELECT count(*) FROM users), nextval('orders_id_seq')"
    ).fetchone()
    assert row is not None
    return tuple(int(v) for v in row)  # type: ignore[return-value]


def test_restore_brings_back_rows_sums_and_sequences(db: psycopg.Connection) -> None:
    db.execute(BOOKSHOP)
    state = snapshot_over_connection(db)
    db.execute(OVERSELL)
    restore_ms = restore_over_connection(db, state)
    assert bookshop_facts(db) == (0, 18, 3, 1)
    assert restore_ms > 0


def test_after_a_restore_the_next_id_follows_the_restored_rows(db: psycopg.Connection) -> None:
    """With orders already there at snapshot time, resetting the sequence to its start
    would hand out an id that exists, and the next checkout would fail on the key."""
    db.execute(
        BOOKSHOP + "INSERT INTO orders (user_id, book_id, qty, total_paise) VALUES "
        "(3, 3, 1, 49900), (3, 11, 1, 39900);"
    )
    state = snapshot_over_connection(db)
    db.execute(OVERSELL)
    restore_over_connection(db, state)
    db.execute("INSERT INTO orders (user_id, book_id, qty, total_paise) VALUES (1, 3, 1, 49900)")
    assert db.execute("SELECT max(id), count(*) FROM orders").fetchone() == (3, 3)


def test_restore_can_run_again_and_again(db: psycopg.Connection) -> None:
    db.execute(BOOKSHOP)
    state = snapshot_over_connection(db)
    for _ in range(3):
        db.execute(OVERSELL)
        restore_over_connection(db, state)
    assert db.execute("SELECT count(*), sum(stock) FROM books").fetchone() == (3, 18)
    assert db.execute("SELECT count(*) FROM orders").fetchone() == (0,)


def test_a_new_connection_restores_from_the_state_saved_in_the_database(
    db: psycopg.Connection, fresh_db_dsn: str
) -> None:
    """The driver may restart between runs: the snapshot state is read back from the db."""
    db.execute(BOOKSHOP)
    snapshot_over_connection(db)
    db.execute(OVERSELL)
    with psycopg.connect(fresh_db_dsn, autocommit=True) as later:
        restore_over_connection(later)
    assert bookshop_facts(db) == (0, 18, 3, 1)


def test_partitioned_tables_and_foreign_keys_restore_once(db: psycopg.Connection) -> None:
    db.execute(
        """
        CREATE TABLE books (id SERIAL PRIMARY KEY, stock INTEGER NOT NULL);
        CREATE TABLE orders (id SERIAL PRIMARY KEY, book_id INTEGER NOT NULL REFERENCES books);
        CREATE TABLE events (id INTEGER NOT NULL, kind TEXT NOT NULL, amount INTEGER NOT NULL,
            PRIMARY KEY (id, kind)) PARTITION BY LIST (kind);
        CREATE TABLE events_a PARTITION OF events FOR VALUES IN ('a');
        CREATE TABLE events_b PARTITION OF events FOR VALUES IN ('b');
        INSERT INTO books (stock) VALUES (1), (4);
        INSERT INTO orders (book_id) VALUES (1);
        INSERT INTO events VALUES (1, 'a', 5), (2, 'b', 7);
        """
    )
    state = snapshot_over_connection(db)
    db.execute(
        "INSERT INTO books (stock) VALUES (9); INSERT INTO orders (book_id) VALUES (2), (3);"
        "INSERT INTO events VALUES (3, 'a', 100);"
    )
    restore_over_connection(db, state)
    assert db.execute("SELECT count(*), sum(stock) FROM books").fetchone() == (2, 5)
    assert db.execute("SELECT count(*) FROM orders").fetchone() == (1,)
    assert db.execute("SELECT count(*), sum(amount) FROM events").fetchone() == (2, 12)


def test_the_apps_open_connections_survive_a_restore(
    db: psycopg.Connection, fresh_db_dsn: str
) -> None:
    """ADR-0006 method C: restore never closes the app's pooled connections, so the
    warm-up (ADR-0003) is not undone by the restore before every run."""
    db.execute(BOOKSHOP)
    state = snapshot_over_connection(db)
    with psycopg.connect(fresh_db_dsn, autocommit=True) as app_pool_connection:
        app_pool_connection.execute("SELECT 1")
        db.execute(OVERSELL)
        restore_over_connection(db, state)
        assert app_pool_connection.execute("SELECT count(*) FROM orders").fetchone() == (0,)


def test_a_failed_restore_changes_nothing_and_leaves_the_connection_usable(
    db: psycopg.Connection,
) -> None:
    db.execute(BOOKSHOP)
    state = snapshot_over_connection(db)
    db.execute(OVERSELL)
    db.execute("DROP TABLE ws_snap_orders")  # the copy it restores orders from is gone
    with pytest.raises(psycopg.errors.UndefinedTable):
        restore_over_connection(db, state)
    assert bookshop_facts(db) == (2, 17, 3, 3)  # the oversell is still there, untouched


def test_snapshot_and_restore_need_an_autocommit_connection(fresh_db_dsn: str) -> None:
    """In a transaction the caller owns, the restore would only commit when they do."""
    with psycopg.connect(fresh_db_dsn) as conn, pytest.raises(ValueError, match="autocommit"):
        snapshot_over_connection(conn)
