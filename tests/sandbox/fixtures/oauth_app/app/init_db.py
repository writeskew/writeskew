from .db import Base, engine


def init_db() -> None:
    from . import models  # noqa: F401 - register ORM models before create_all

    Base.metadata.create_all(bind=engine)


if __name__ == "__main__":
    init_db()
