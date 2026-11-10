import random

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from .auth import current_user
from .db import get_db

router = APIRouter()


@router.post("/lottery", status_code=200)
def lottery(
    user_id: int = Depends(current_user),
    db: Session = Depends(get_db),
):
    prize = random.choice([0, 0, 10])
    db.execute(text("INSERT INTO draws (user_id, prize) VALUES (:uid, :prize)"), {"uid": user_id, "prize": prize})
    db.commit()
    return {"prize": prize}
