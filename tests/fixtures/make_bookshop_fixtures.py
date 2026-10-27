"""Regenerate the bookshop fixtures from the real planted app.

    DATABASE_URL=postgresql+psycopg://bookshop:bookshop@127.0.0.1:5432/bookshop \
      uv run python tests/fixtures/make_bookshop_fixtures.py planted
    DATABASE_URL=postgresql+psycopg://bookshop:bookshop@127.0.0.1:5432/bookshop_clean \
      uv run python tests/fixtures/make_bookshop_fixtures.py clean

Writes:
  openapi_bookshop.json                 the app's real OpenAPI schema (planted run only)
  trace_bookshop_checkout.jsonl         planted: SqlEvent lines for one dry-run POST /checkout
  trace_bookshop_checkout_clean.jsonl   clean twin: same request, the read has FOR UPDATE

The SQL capture here is a throwaway: a minimal before_cursor_execute listener. It is NOT
the product hook. Lane A builds the real one in src/writeskew/agent/ (task S1-A-02) and
must produce lines that validate against core.models.SqlEvent, exactly like these.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
VARIANT = sys.argv[1] if len(sys.argv) > 1 else "planted"
assert VARIANT in {"planted", "clean"}, VARIANT
APP_ROOT = ROOT / "racebench/apps/bookshop" / VARIANT
sys.path.insert(0, str(APP_ROOT))
sys.path.insert(0, str(ROOT / "src"))

from app import init_db  # noqa: E402
from app.db import engine  # noqa: E402
from app.main import app  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import event, text  # noqa: E402

from writeskew.core.models import CallSite, SqlEvent, SqlKind  # noqa: E402

events: list[SqlEvent] = []
txn: dict[int, int] = {}
REQUEST_ID = "dry-0001"


def _kind(sql: str) -> SqlKind:
    word = sql.lstrip().split(None, 1)[0].lower()
    return SqlKind(word) if word in {k.value for k in SqlKind} else SqlKind.OTHER


def _tables(sql: str) -> list[str]:
    found = re.findall(r"\b(?:FROM|INTO|UPDATE|JOIN)\s+([a-zA-Z_][\w.]*)", sql, re.I)
    return sorted(set(found))


def _site() -> CallSite | None:
    for frame in reversed(traceback.extract_stack()):
        p = Path(frame.filename)
        if APP_ROOT in p.parents:
            return CallSite(
                file=str(p.relative_to(APP_ROOT)), line=frame.lineno, function=frame.name
            )
    return None


@event.listens_for(engine, "begin")
def _begin(conn):
    cid = id(conn.connection.dbapi_connection)
    txn[cid] = txn.get(cid, 0) + 1


@event.listens_for(engine, "before_cursor_execute")
def _capture(conn, cursor, statement, parameters, context, executemany):
    cid = id(conn.connection.dbapi_connection)
    params = parameters if isinstance(parameters, (dict, list)) else None
    events.append(
        SqlEvent(
            ts_ns=time.monotonic_ns(),
            pid=os.getpid(),
            request_id=REQUEST_ID,
            connection_id=cid,
            txn_seq=txn.get(cid, 1),
            kind=_kind(statement),
            statement=" ".join(statement.split()),
            parameters=json.loads(json.dumps(params, default=str)),
            tables=_tables(statement),
            for_update=" FOR UPDATE" in statement.upper(),
            call_site=_site(),
        )
    )


def main() -> None:
    init_db.main()
    with engine.begin() as c:
        c.execute(text("TRUNCATE orders RESTART IDENTITY"))
        c.execute(text("UPDATE books SET stock = 12 WHERE id = 3"))
    client = TestClient(app)
    if VARIANT == "planted":
        spec = client.get("/openapi.json").json()
        (HERE / "openapi_bookshop.json").write_text(json.dumps(spec, indent=2) + "\n")
    events.clear()
    r = client.post(
        "/checkout",
        json={"book_id": 3, "qty": 1},
        headers={"Authorization": "Bearer user-1", "X-Writeskew-Request": REQUEST_ID},
    )
    assert r.status_code == 201, r.text
    base = events[0].ts_ns
    first_txn = events[0].txn_seq
    lines = []
    for e in events:
        e.ts_ns -= base  # stable, small numbers in the fixture
        e.pid = 1
        e.connection_id = 1
        e.txn_seq = e.txn_seq - first_txn + 1
        lines.append(e.model_dump_json(exclude_none=False))
    name = (
        "trace_bookshop_checkout.jsonl"
        if VARIANT == "planted"
        else "trace_bookshop_checkout_clean.jsonl"
    )
    (HERE / name).write_text("\n".join(lines) + "\n")
    print(f"wrote {len(lines)} SQL events; response {r.json()}")


if __name__ == "__main__":
    main()
