import os
from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql+asyncpg://couponshop:couponshop@db:5432/couponshop",
)

try:
    engine = create_async_engine(DATABASE_URL)
except Exception:
    # Allows import without asyncpg (e.g. during static unit testing / OpenAPI inspection)
    engine = None  # type: ignore[assignment]

AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


class Base(DeclarativeBase):
    pass


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        yield session
