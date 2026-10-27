from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .auth import current_user
from .db import get_db
from .models import Book, Order

router = APIRouter()


class CheckoutIn(BaseModel):
    book_id: int
    qty: int = Field(1, ge=1)


@router.post("/checkout", status_code=201)
def checkout(
    body: CheckoutIn,
    user_id: int = Depends(current_user),
    db: Session = Depends(get_db),
):
    book = db.get(Book, body.book_id, with_for_update=True)  # SELECT ... FOR UPDATE
    if book is None:
        raise HTTPException(404, "book not found")
    if book.stock < body.qty:
        raise HTTPException(409, "out of stock")

    book.stock = book.stock - body.qty
    order = Order(
        user_id=user_id,
        book_id=book.id,
        qty=body.qty,
        total_paise=book.price_paise * body.qty,
    )
    db.add(order)
    db.commit()
    return {"order_id": order.id, "stock_left": book.stock}
