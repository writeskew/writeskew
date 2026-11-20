from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import insert, select, update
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

    from_stmt = select(Account).where(Account.id == body.from_account_id)
    from_acc = session.execute(from_stmt).scalar_one_or_none()
    to_stmt = select(Account).where(Account.id == body.to_account_id)
    to_acc = session.execute(to_stmt).scalar_one_or_none()

    if from_acc is None or to_acc is None:
        raise HTTPException(status_code=404, detail="Account not found")

    if from_acc.balance < body.amount:
        raise HTTPException(status_code=409, detail="Insufficient balance")

    new_from_balance = from_acc.balance - body.amount
    new_to_balance = to_acc.balance + body.amount

    update_from = (
        update(Account).where(Account.id == body.from_account_id).values(balance=new_from_balance)
    )
    update_to = (
        update(Account).where(Account.id == body.to_account_id).values(balance=new_to_balance)
    )

    session.execute(update_from)
    session.execute(update_to)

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
        "from_balance": new_from_balance,
        "to_balance": new_to_balance,
    }
