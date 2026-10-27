"""Create tables and synthetic seed data. Runs once, before the server workers start."""

from sqlalchemy import select

from .db import Base, SessionLocal, engine
from .models import Book, User

USERS = 50
BOOKS = [
    (3, "Notes on Distributed Ledgers", 49900, 12),
    (7, "The Last Copy", 59900, 1),
    (11, "Field Guide to Postgres Locks", 39900, 5),
]


def main() -> None:
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        if db.scalar(select(User.id).limit(1)) is None:
            db.add_all(User(id=i, name=f"user {i}") for i in range(1, USERS + 1))
            db.add_all(Book(id=i, title=t, price_paise=p, stock=s) for i, t, p, s in BOOKS)
            db.commit()
    print("init_db: ready")


if __name__ == "__main__":
    main()
