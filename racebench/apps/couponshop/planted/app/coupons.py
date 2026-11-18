import asyncio
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from .db import get_db
from .models import Coupon

router = APIRouter()


class RedeemIn(BaseModel):
    code: str = Field(..., min_length=1)


@router.post("/coupons/redeem", status_code=200)
async def redeem_coupon(
    body: RedeemIn,
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    row = (await session.execute(select(Coupon.id, Coupon.used).where(Coupon.code == body.code))).first()
    if row is None:
        raise HTTPException(status_code=404, detail="coupon not found")
    coupon_id, used = row[0], row[1]
    if used:
        raise HTTPException(status_code=409, detail="coupon already redeemed")

    await asyncio.sleep(0.005)

    red_res = (await session.execute(text("INSERT INTO redemptions (coupon_id) VALUES (:cid) RETURNING id"), {"cid": coupon_id})).first()
    redemption_id = red_res[0] if red_res else 0

    await session.execute(update(Coupon).where(Coupon.id == coupon_id).values(used=True))
    await session.commit()
    return {"redeemed": True, "redemption_id": redemption_id}
