from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session

from .db import get_db
from .models import User


def current_user(
    authorization: str = Header(...),
    db: Session = Depends(get_db),
) -> int:
    """Toy auth: 'Bearer user-<id>'. Enough to give each request an identity."""
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token.startswith("user-"):
        raise HTTPException(401, "bad token")
    try:
        user_id = int(token.removeprefix("user-"))
    except ValueError:
        raise HTTPException(401, "bad token") from None
    if db.get(User, user_id) is None:
        raise HTTPException(401, "unknown user")
    return user_id
