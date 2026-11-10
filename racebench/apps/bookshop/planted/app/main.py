from fastapi import Depends, FastAPI, HTTPException
from sqlalchemy.orm import Session

from . import checkout, lottery, signup, wallet
from .db import get_db
from .models import Book

app = FastAPI(title="bookshop", version="0.1.0")
app.include_router(checkout.router)
app.include_router(signup.router)
app.include_router(wallet.router)
app.include_router(lottery.router)


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/books/{book_id}")
def get_book(book_id: int, db: Session = Depends(get_db)):
    book = db.get(Book, book_id)
    if book is None:
        raise HTTPException(404, "book not found")
    return {"id": book.id, "title": book.title, "price_paise": book.price_paise, "stock": book.stock}
