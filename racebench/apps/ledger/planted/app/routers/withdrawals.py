from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import update
from sqlalchemy.orm import Session

from ..db import get_db
from ..dependencies import WithdrawalIn, get_account_for_withdrawal
from ..models import Account

router = APIRouter()


@router.post("/withdrawals", status_code=201)
def create_withdrawal(
    body: WithdrawalIn,
    account: Account = Depends(get_account_for_withdrawal),
    session: Session = Depends(get_db),
) -> dict[str, Any]:
    if account.balance < body.amount:
        raise HTTPException(status_code=409, detail="Insufficient balance")

    new_balance = account.balance - body.amount
    update_stmt = update(Account).where(Account.id == account.id).values(balance=new_balance)
    session.execute(update_stmt)
    session.commit()
    return {"status": "withdrawn", "account_id": account.id, "balance": new_balance}
