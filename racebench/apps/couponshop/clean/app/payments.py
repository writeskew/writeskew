from typing import Any

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from .db import get_db

router = APIRouter()


class PaymentIn(BaseModel):
    amount: int = Field(..., gt=0)
    currency: str = Field(..., min_length=1)


@router.post("/payments", status_code=200)
async def create_payment(
    body: PaymentIn,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    res = await session.execute(text("INSERT INTO idempotency_keys (key) VALUES (:k) ON CONFLICT (key) DO NOTHING"), {"k": idempotency_key})
    if res.rowcount != 1:
        row = (await session.execute(text("SELECT charge_id FROM idempotency_keys WHERE key = :k"), {"k": idempotency_key})).first()
        stored_cid = row[0] if row else None
        raise HTTPException(
            status_code=409,
            detail={"error": "duplicate request", "charge_id": stored_cid},
        )

    async with httpx.AsyncClient(timeout=5.0) as client:
        resp = await client.post(
            "https://api.stripe.com/v1/charges",
            data={"amount": str(body.amount), "currency": body.currency, "source": "tok_visa"},
            headers={"Authorization": "Bearer sk_test_ws_not_a_real_key"},
        )
    charge_data = resp.json()
    charge_id = charge_data.get("id", "ch_mock")

    await session.execute(text("UPDATE idempotency_keys SET charge_id = :cid WHERE key = :k"), {"cid": charge_id, "k": idempotency_key})
    await session.commit()
    return {"charge_id": charge_id}
