"""Regenerate the bookshop fixtures from the real planted app.

    DATABASE_URL=postgresql+psycopg://bookshop:bookshop@127.0.0.1:5432/bookshop \
      uv run python tests/fixtures/make_bookshop_fixtures.py planted
    DATABASE_URL=postgresql+psycopg://bookshop:bookshop@127.0.0.1:5432/bookshop_clean \
      uv run python tests/fixtures/make_bookshop_fixtures.py clean
    uv run python tests/fixtures/make_bookshop_fixtures.py all

Writes:
  openapi_bookshop.json                 the app's real OpenAPI schema (planted run only)
  trace_bookshop_checkout.jsonl         planted: SqlEvent lines for one dry-run POST /checkout
  trace_bookshop_checkout_clean.jsonl   clean twin: same request, the read has FOR UPDATE
  trace_bookshop_signup.jsonl           planted: SqlEvent lines for one dry-run POST /signup
  trace_bookshop_signup_clean.jsonl     clean twin: same request, unique index on email
  trace_bookshop_wallet_deposit.jsonl   planted: SqlEvent lines for one dry-run POST /wallet/deposit
  trace_bookshop_wallet_deposit_clean.jsonl clean twin: atomic update, no read-then-write
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]

ROUTES_CONFIG = [
    {
        "name": "checkout",
        "path": "/checkout",
        "method": "POST",
        "json": {"book_id": 3, "qty": 1},
        "headers": {"Authorization": "Bearer user-1"},
        "prepare": lambda c: [
            c.execute(__import__("sqlalchemy").text("TRUNCATE orders RESTART IDENTITY")),
            c.execute(__import__("sqlalchemy").text("UPDATE books SET stock = 12 WHERE id = 3")),
        ],
    },
    {
        "name": "signup",
        "path": "/signup",
        "method": "POST",
        "json": {"email": "newuser@example.com", "name": "New User"},
        "headers": {},
        "prepare": lambda c: [
            c.execute(
                __import__("sqlalchemy").text(
                    "DELETE FROM draws WHERE user_id IN (SELECT id FROM users WHERE email = 'newuser@example.com')"
                )
            ),
            c.execute(
                __import__("sqlalchemy").text(
                    "DELETE FROM orders WHERE user_id IN (SELECT id FROM users WHERE email = 'newuser@example.com')"
                )
            ),
            c.execute(
                __import__("sqlalchemy").text(
                    "DELETE FROM wallets WHERE user_id IN (SELECT id FROM users WHERE email = 'newuser@example.com')"
                )
            ),
            c.execute(
                __import__("sqlalchemy").text(
                    "DELETE FROM users WHERE email = 'newuser@example.com'"
                )
            ),
        ],
    },
    {
        "name": "wallet_deposit",
        "path": "/wallet/deposit",
        "method": "POST",
        "json": {"amount": 1000},
        "headers": {"Authorization": "Bearer user-1"},
        "prepare": lambda c: [
            c.execute(
                __import__("sqlalchemy").text(
                    "INSERT INTO wallets (user_id, balance) VALUES (1, 100) ON CONFLICT (user_id) DO UPDATE SET balance = 100"
                )
            )
        ],
    },
]


def _run_variant(variant: str, route_filter: str | None = None) -> None:
    APP_ROOT = ROOT / "racebench/apps/bookshop" / variant
    sys.path.insert(0, str(APP_ROOT))
    sys.path.insert(0, str(ROOT / "src"))

    db_name = "bookshop" if variant == "planted" else "bookshop_clean"
    if "DATABASE_URL" not in os.environ:
        os.environ["DATABASE_URL"] = (
            f"postgresql+psycopg://bookshop:bookshop@127.0.0.1:5432/{db_name}"
        )

    from app import init_db
    from app.db import engine
    from app.main import app
    from fastapi.testclient import TestClient
    from sqlalchemy import event

    from writeskew.core.models import (
        CallSite,
        SqlEvent,
        SqlKind,
    )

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
                    file=str(p.relative_to(APP_ROOT)).replace("\\", "/"),
                    line=frame.lineno,
                    function=frame.name,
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

    init_db.main()
    client = TestClient(app)

    if variant == "planted" and route_filter == "openapi":
        spec = client.get("/openapi.json").json()
        (HERE / "openapi_bookshop.json").write_text(json.dumps(spec, indent=2) + "\n")

    for cfg in ROUTES_CONFIG:
        route_name = cfg["name"]
        route_path = cfg["path"]
        if route_filter:
            clean_filter = route_filter.lstrip("/").replace("/", "_").lower()
            if clean_filter not in {route_name.lower(), route_path.lstrip("/").lower()}:
                continue

        with engine.begin() as conn:
            cfg["prepare"](conn)

        events.clear()
        req_headers = {"X-Writeskew-Request": REQUEST_ID, **cfg["headers"]}
        r = client.request(cfg["method"], route_path, json=cfg["json"], headers=req_headers)
        assert r.status_code in {200, 201}, (r.status_code, r.text)

        base = events[0].ts_ns
        first_txn = events[0].txn_seq
        lines = []
        for e in events:
            e.ts_ns -= base
            e.pid = 1
            e.connection_id = 1
            e.txn_seq = e.txn_seq - first_txn + 1
            lines.append(e.model_dump_json(exclude_none=False))

        if route_name == "checkout":
            out_file = (
                "trace_bookshop_checkout.jsonl"
                if variant == "planted"
                else "trace_bookshop_checkout_clean.jsonl"
            )
        else:
            out_file = (
                f"trace_bookshop_{route_name}.jsonl"
                if variant == "planted"
                else f"trace_bookshop_{route_name}_clean.jsonl"
            )

        (HERE / out_file).write_text("\n".join(lines) + "\n")
        print(f"wrote {len(lines)} SQL events for {route_path} ({variant}) -> {out_file}")


def main() -> None:
    variant_arg = sys.argv[1].lower() if len(sys.argv) > 1 else "all"
    route_arg = sys.argv[2] if len(sys.argv) > 2 else None

    if variant_arg == "all":
        for v in ("planted", "clean"):
            cmd = [sys.executable, str(Path(__file__).resolve()), v]
            if route_arg:
                cmd.append(route_arg)
            subprocess.run(cmd, check=True)
        return

    assert variant_arg in {"planted", "clean"}, variant_arg
    _run_variant(variant_arg, route_arg)


if __name__ == "__main__":
    main()
