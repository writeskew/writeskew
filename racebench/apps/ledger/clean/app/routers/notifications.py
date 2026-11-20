from typing import Any

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from ..db import get_db

router = APIRouter()


class NotificationIn(BaseModel):
    account_id: int = Field(..., gt=0)
    recipient: str = Field(..., min_length=1)
    message: str = Field(..., min_length=1)


@router.post("/notifications", status_code=202)
def create_notification(
    body: NotificationIn,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    session: Session = Depends(get_db),
) -> dict[str, Any]:
    insert_sql = text(
        "INSERT INTO idempotency_keys (key, detail) VALUES (:k, 'pending') "
        "ON CONFLICT (key) DO NOTHING RETURNING id"
    )
    res = session.execute(insert_sql, {"k": idempotency_key}).first()
    if res is None:
        raise HTTPException(status_code=409, detail="duplicate request")
    session.commit()

    resp = httpx.post(
        "https://api.sendgrid.com/v3/mail/send",
        json={
            "personalizations": [{"to": [{"email": body.recipient}]}],
            "from": {"email": "ledger@writeskew.internal"},
            "subject": "Statement Notification",
            "content": [{"type": "text/plain", "value": body.message}],
        },
        headers={"Authorization": "Bearer SG.test_ws_ledger"},
        timeout=5.0,
    )
    msg_id = resp.headers.get("X-Message-Id", "msg_mock")

    update_sql = text("UPDATE idempotency_keys SET detail = :detail WHERE key = :k")
    session.execute(update_sql, {"k": idempotency_key, "detail": msg_id})
    session.commit()
    return {"status": "sent", "message_id": msg_id}
