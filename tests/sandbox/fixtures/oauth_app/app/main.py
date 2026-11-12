import base64
import hashlib
import hmac
import os
from urllib.parse import parse_qs

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .db import get_db
from .models import User

TOKEN_SECRET = b"oauth-test-fixture-signing-key"
PBKDF2_ITERATIONS = 10_000

app = FastAPI(title="oauth_app", version="0.1.0")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token")


class SignupBody(BaseModel):
    email: str
    password: str
    name: str = "User"


def _hash_password(password: str) -> str:
    salt = os.urandom(16).hex()
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), PBKDF2_ITERATIONS).hex()
    return f"pbkdf2:{PBKDF2_ITERATIONS}:{salt}:{dk}"


def _verify_password(password: str, stored: str) -> bool:
    parts = stored.split(":", 3)
    if len(parts) != 4 or parts[0] != "pbkdf2":
        return False
    iters = int(parts[1])
    salt = parts[2]
    expected_hex = parts[3]
    actual_hex = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), iters).hex()
    return hmac.compare_digest(actual_hex, expected_hex)


def _issue_token(user: User) -> str:
    payload_raw = f"{user.id}:{user.email}".encode()
    payload_b64 = base64.urlsafe_b64encode(payload_raw).decode("ascii").rstrip("=")
    sig = hmac.new(TOKEN_SECRET, payload_b64.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{payload_b64}.{sig}"


def _verify_token(token: str) -> int | None:
    if "." not in token:
        return None
    payload_b64, sig = token.split(".", 1)
    expected = hmac.new(TOKEN_SECRET, payload_b64.encode("ascii"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return None
    padded = payload_b64 + "=" * (-len(payload_b64) % 4)
    try:
        decoded = base64.urlsafe_b64decode(padded.encode("ascii")).decode()
    except (ValueError, UnicodeDecodeError):
        return None
    user_id_str, _ = decoded.split(":", 1)
    try:
        return int(user_id_str)
    except ValueError:
        return None


@app.get("/health")
def health() -> dict[str, bool]:
    return {"ok": True}


@app.post("/signup", status_code=status.HTTP_201_CREATED)
def signup(body: SignupBody, db: Session = Depends(get_db)) -> dict[str, object]:
    user = User(
        email=body.email,
        name=body.name,
        hashed_password=_hash_password(body.password),
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email already registered",
        ) from None
    db.refresh(user)
    return {"id": user.id, "email": user.email, "name": user.name}


@app.post("/token")
async def login(request: Request, db: Session = Depends(get_db)) -> dict[str, str]:
    raw_body = (await request.body()).decode("utf-8", errors="replace")
    form = parse_qs(raw_body, keep_blank_values=True)
    username = (form.get("username") or [""])[0]
    password = (form.get("password") or [""])[0]
    if not username or not password:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing username or password",
        )
    user = db.scalar(select(User).where(User.email == username))
    if user is None or not _verify_password(password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
        )
    return {"access_token": _issue_token(user), "token_type": "bearer"}


@app.get("/me")
def me(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> dict[str, object]:
    user_id = _verify_token(token)
    if user_id is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token",
        )
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found",
        )
    return {"id": user.id, "email": user.email, "name": user.name}
