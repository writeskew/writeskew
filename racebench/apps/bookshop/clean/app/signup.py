from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .db import get_db

router = APIRouter()


class SignupIn(BaseModel):
    email: str
    name: str


@router.post("/signup", status_code=201)
def signup(
    body: SignupIn,
    db: Session = Depends(get_db),
):
    existing = db.execute(text("SELECT id FROM users WHERE email = :email"), {"email": body.email}).first()
    if existing is not None:
        raise HTTPException(409, "email already registered")

    try:
        user = db.execute(text("INSERT INTO users (name, email) VALUES (:name, :email) RETURNING id, email, name"), {"name": body.name, "email": body.email}).mappings().one()
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "email already registered") from None
    return {"id": user["id"], "email": user["email"], "name": user["name"]}
