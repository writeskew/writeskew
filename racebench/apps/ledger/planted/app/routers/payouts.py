from typing import Any

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from ..db import get_db

router = APIRouter()


class PayoutIn(BaseModel):
    amount: int = Field(..., gt=0)
    currency: str = Field(default="usd", min_length=1)


@router.post("/payouts", status_code=200)
def create_payout(
    body: PayoutIn,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    session: Session = Depends(get_db),
) -> dict[str, Any]:
    check_sql = text("SELECT key, detail FROM idempotency_keys WHERE key = :k")
    row = session.execute(check_sql, {"k": idempotency_key}).first()
    if row is not None:
        raise HTTPException(status_code=409, detail="duplicate request")

    resp = httpx.post(
        "https://api.stripe.com/v1/charges",
        data={"amount": str(body.amount), "currency": body.currency, "source": "tok_visa"},
        headers={"Authorization": "Bearer sk_test_ws_ledger"},
        timeout=5.0,
    )
    charge_data = resp.json()
    charge_id = charge_data.get("id", "ch_mock")

    insert_sql = text("INSERT INTO idempotency_keys (key, detail) VALUES (:k, :cid)")
    session.execute(insert_sql, {"k": idempotency_key, "cid": charge_id})
    session.commit()
    return {"charge_id": charge_id}
