from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import get_db
from .models import Account
from .repository import AccountRepository


class WithdrawalIn(BaseModel):
    account_id: int = Field(..., gt=0)
    amount: int = Field(..., gt=0)


def get_account_repo(session: Session = Depends(get_db)) -> AccountRepository:
    return AccountRepository(session)


def get_account_for_withdrawal(
    body: WithdrawalIn,
    session: Session = Depends(get_db),
) -> Account:
    """Dependency that loads the account row for withdrawal verification."""
    stmt = select(Account).where(Account.id == body.account_id)
    account = session.execute(stmt).scalar_one_or_none()  # select Account
    if account is None:
        raise HTTPException(status_code=404, detail="Account not found")
    return account
