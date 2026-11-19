"""Create tables and synthetic seed data. Runs once, before the server workers start."""

from sqlalchemy import text

from .db import Base, engine
from .models import Account, IdempotencyKey, Invoice, Transfer  # noqa: F401


def main() -> None:
    if engine is None:
        return
    with engine.begin() as conn:
        Base.metadata.create_all(conn)

        # Enforce unique indexes in the clean twin
        conn.execute(
            text(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_idempotency_keys_key "
                "ON idempotency_keys (key)"
            )
        )
        conn.execute(
            text(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_accounts_account_number "
                "ON accounts (account_number)"
            )
        )
        conn.execute(
            text("CREATE UNIQUE INDEX IF NOT EXISTS uq_invoices_reference ON invoices (reference)")
        )

        # Seed initial accounts idempotently
        conn.execute(
            text(
                "INSERT INTO accounts (id, account_number, name, balance) "
                "SELECT 1, 'ACC-001', 'Alice Corp', 1000 "
                "WHERE NOT EXISTS (SELECT 1 FROM accounts WHERE id = 1)"
            )
        )
        conn.execute(
            text(
                "INSERT INTO accounts (id, account_number, name, balance) "
                "SELECT 2, 'ACC-002', 'Bob Ltd', 1000 "
                "WHERE NOT EXISTS (SELECT 1 FROM accounts WHERE id = 2)"
            )
        )
        conn.execute(
            text(
                "INSERT INTO accounts (id, account_number, name, balance) "
                "SELECT 3, 'ACC-WITHDRAW-01', 'Withdrawal Test', 100 "
                "WHERE NOT EXISTS (SELECT 1 FROM accounts WHERE id = 3)"
            )
        )
        conn.execute(
            text("SELECT setval('accounts_id_seq', (SELECT COALESCE(MAX(id), 1) FROM accounts))")
        )

    engine.dispose()
    print("init_db: ready")


if __name__ == "__main__":
    main()
