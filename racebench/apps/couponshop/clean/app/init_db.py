"""Create tables and synthetic seed data. Runs once, before the server workers start."""

import asyncio

from sqlalchemy import text

from .db import Base, engine
from .models import Account, Coupon, IdempotencyKey, Redemption  # noqa: F401

COUPONS = 20


async def async_main() -> None:
    if engine is None:
        return
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

        # Clean twin enforces unique index on idempotency_keys
        await conn.execute(
            text(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_idempotency_keys_key ON idempotency_keys (key)"
            )
        )

        # Seed 20 coupons (codes WS-COUPON-01..20, unused) idempotently
        for i in range(1, COUPONS + 1):
            code = f"WS-COUPON-{i:02d}"
            await conn.execute(
                text(
                    "INSERT INTO coupons (id, code, used) "
                    "SELECT :id, CAST(:code AS VARCHAR), false "
                    "WHERE NOT EXISTS (SELECT 1 FROM coupons WHERE code = CAST(:code AS VARCHAR))"
                ),
                {"id": i, "code": code},
            )
        await conn.execute(
            text("SELECT setval('coupons_id_seq', (SELECT COALESCE(MAX(id), 1) FROM coupons))")
        )

        # Seed account id 1 with points = 100, only when missing
        await conn.execute(
            text(
                "INSERT INTO accounts (id, points) "
                "SELECT 1, 100 "
                "WHERE NOT EXISTS (SELECT 1 FROM accounts WHERE id = 1)"
            )
        )
        await conn.execute(
            text("SELECT setval('accounts_id_seq', (SELECT COALESCE(MAX(id), 1) FROM accounts))")
        )

    await engine.dispose()
    print("init_db: ready")


def main() -> None:
    asyncio.run(async_main())


if __name__ == "__main__":
    main()
