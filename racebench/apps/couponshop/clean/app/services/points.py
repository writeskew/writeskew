from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def add_points(session: AsyncSession, points: int) -> int:
    res = await session.execute(text("UPDATE accounts SET points = points + :p WHERE id = 1 RETURNING points"), {"p": points})
    await session.commit()
    return res.scalar_one()
