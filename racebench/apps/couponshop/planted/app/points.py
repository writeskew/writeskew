from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from .db import get_db
from .services.points import add_points

router = APIRouter()


class PointsIn(BaseModel):
    points: int = Field(..., gt=0)


@router.post("/points/add", status_code=200)
async def points_add(
    body: PointsIn,
    session: AsyncSession = Depends(get_db),
) -> dict[str, int]:
    new_points = await add_points(session, body.points)
    return {"points": new_points}
