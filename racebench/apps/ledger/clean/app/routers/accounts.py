from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..db import get_db
from ..dependencies import get_account_repo
from ..repository import AccountRepository

router = APIRouter()


class CreateAccountIn(BaseModel):
    account_number: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    balance: int = Field(default=1000, ge=0)


@router.post("/accounts", status_code=201)
def create_account(
    body: CreateAccountIn,
    repo: AccountRepository = Depends(get_account_repo),
    session: Session = Depends(get_db),
) -> dict[str, Any]:
    existing = repo.find_by_account_number(body.account_number)
    if existing is not None:
        raise HTTPException(status_code=409, detail="Account already exists")

    account = repo.create(body.account_number, body.name, body.balance)
    if account is None:
        raise HTTPException(status_code=409, detail="Account already exists")
    session.commit()
    return {"id": account.id, "account_number": account.account_number, "name": account.name}
