from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import insert, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Account, Transfer

router = APIRouter()


class TransferIn(BaseModel):
    from_account_id: int = Field(..., gt=0)
    to_account_id: int = Field(..., gt=0)
    amount: int = Field(..., gt=0)


@router.post("/transfers", status_code=201)
def create_transfer(
    body: TransferIn,
    session: Session = Depends(get_db),
) -> dict[str, Any]:
    if body.from_account_id == body.to_account_id:
        raise HTTPException(status_code=400, detail="Cannot transfer to same account")

    ids = sorted([body.from_account_id, body.to_account_id])
    stmt = select(Account).where(Account.id.in_(ids)).with_for_update().order_by(Account.id)
    accounts = session.execute(stmt).scalars().all()
    acc_map = {a.id: a for a in accounts}

    from_acc = acc_map.get(body.from_account_id)
    to_acc = acc_map.get(body.to_account_id)
    if from_acc is None or to_acc is None:
        raise HTTPException(status_code=404, detail="Account not found")

    if from_acc.balance < body.amount:
        raise HTTPException(status_code=409, detail="Insufficient balance")

    from_acc.balance -= body.amount
    to_acc.balance += body.amount

    ins_stmt = insert(Transfer).values(
        from_account_id=body.from_account_id,
        to_account_id=body.to_account_id,
        amount=body.amount,
    )
    session.execute(ins_stmt)
    session.commit()

    return {
        "status": "transferred",
        "from_account_id": body.from_account_id,
        "to_account_id": body.to_account_id,
        "from_balance": from_acc.balance,
        "to_balance": to_acc.balance,
    }
