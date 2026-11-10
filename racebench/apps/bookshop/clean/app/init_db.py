"""Create tables and synthetic seed data. Runs once, before the server workers start."""

from sqlalchemy import text

from .db import Base, SessionLocal, engine
from .models import Book, Draw, Order, User, Wallet  # noqa: F401

USERS = 50
BOOKS = [
    (3, "Notes on Distributed Ledgers", 49900, 12),
    (7, "The Last Copy", 59900, 1),
    (11, "Field Guide to Postgres Locks", 39900, 5),
]


def main() -> None:
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        # Ensure users.email column exists on pre-existing database volumes
        db.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS email VARCHAR(120)"))
        # Clean twin enforces unique constraint on users.email
        db.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS uq_users_email ON users (email)"))
        db.execute(
            text("UPDATE users SET email = 'user' || id || '@example.com' WHERE email IS NULL")
        )

        # Seed synthetic users 1..USERS idempotently using NOT EXISTS
        for i in range(1, USERS + 1):
            db.execute(
                text(
                    "INSERT INTO users (id, name, email) "
                    "SELECT :id, :name, :email "
                    "WHERE NOT EXISTS (SELECT 1 FROM users WHERE id = :id)"
                ),
                {"id": i, "name": f"user {i}", "email": f"user{i}@example.com"},
            )
        db.execute(text("SELECT setval('users_id_seq', (SELECT COALESCE(MAX(id), 1) FROM users))"))

        # Seed books idempotently using NOT EXISTS
        for i, t, p, s in BOOKS:
            db.execute(
                text(
                    "INSERT INTO books (id, title, price_paise, stock) "
                    "SELECT :id, :title, :price, :stock "
                    "WHERE NOT EXISTS (SELECT 1 FROM books WHERE id = :id)"
                ),
                {"id": i, "title": t, "price": p, "stock": s},
            )
        db.execute(text("SELECT setval('books_id_seq', (SELECT COALESCE(MAX(id), 1) FROM books))"))

        # Seed wallets with starting balance 100 for every user lacking one
        db.execute(
            text(
                "INSERT INTO wallets (user_id, balance) "
                "SELECT id, 100 FROM users "
                "WHERE NOT EXISTS (SELECT 1 FROM wallets WHERE wallets.user_id = users.id)"
            )
        )
        db.commit()
    print("init_db: ready")


if __name__ == "__main__":
    main()
