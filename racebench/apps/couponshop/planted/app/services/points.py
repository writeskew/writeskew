import asyncio

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Account


async def add_points(session: AsyncSession, points: int) -> int:
    res = await session.execute(select(Account.points).where(Account.id == 1))
    current = res.scalar_one()

    await asyncio.sleep(0.005)

    new_points = current + points
    await session.execute(update(Account).where(Account.id == 1).values(points=new_points))
    await session.commit()
    return new_points
