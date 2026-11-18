from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from .db import get_db

router = APIRouter()


class RedeemIn(BaseModel):
    code: str = Field(..., min_length=1)


@router.post("/coupons/redeem", status_code=200)
async def redeem_coupon(
    body: RedeemIn,
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    res = await session.execute(text("UPDATE coupons SET used = true WHERE code = :c AND used = false RETURNING id"), {"c": body.code})
    row = res.first()
    if row is None:
        chk = await session.execute(text("SELECT id FROM coupons WHERE code = :c"), {"c": body.code})
        if chk.first() is None:
            raise HTTPException(status_code=404, detail="coupon not found")
        raise HTTPException(status_code=409, detail="coupon already redeemed")

    coupon_id = row[0]
    red_res = (await session.execute(text("INSERT INTO redemptions (coupon_id) VALUES (:cid) RETURNING id"), {"cid": coupon_id})).first()
    redemption_id = red_res[0] if red_res else 0
    await session.commit()
    return {"redeemed": True, "redemption_id": redemption_id}
