from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..db import get_db

router = APIRouter()


class CreateInvoiceIn(BaseModel):
    reference: str = Field(..., min_length=1)
    amount: int = Field(..., gt=0)


@router.post("/invoices", status_code=201)
def create_invoice(
    body: CreateInvoiceIn,
    session: Session = Depends(get_db),
) -> dict[str, Any]:
    check_sql = text("SELECT id FROM invoices WHERE reference = :ref")
    existing = session.execute(check_sql, {"ref": body.reference}).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status_code=409, detail="Invoice already exists")

    insert_sql = text(
        "INSERT INTO invoices (reference, amount, status) "
        "VALUES (:ref, :amt, 'unpaid') RETURNING id"
    )
    try:
        res = session.execute(insert_sql, {"ref": body.reference, "amt": body.amount})
        session.commit()
        inv_id = res.scalar_one()
        return {"id": inv_id, "reference": body.reference, "amount": body.amount}
    except IntegrityError:
        session.rollback()
        raise HTTPException(status_code=409, detail="Invoice already exists") from None
