from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from .auth import current_user
from .db import get_db

router = APIRouter()


class DepositIn(BaseModel):
    amount: int = Field(..., gt=0)


@router.post("/wallet/deposit", status_code=200)
def deposit(
    body: DepositIn,
    user_id: int = Depends(current_user),
    db: Session = Depends(get_db),
):
    row = db.execute(text("SELECT balance FROM wallets WHERE user_id = :uid"), {"uid": user_id}).mappings().first()
    if row is None:
        raise HTTPException(404, "wallet not found")

    new_balance = row["balance"] + body.amount
    db.execute(text("UPDATE wallets SET balance = :bal WHERE user_id = :uid"), {"bal": new_balance, "uid": user_id})
    db.commit()
    return {"balance": new_balance}
