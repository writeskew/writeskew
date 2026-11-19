#!/usr/bin/env python3
"""writeskew week 1 spike: a hand-written burst against POST /checkout.

Week 1 gate (PRD v0.1): the planted oversell reproduces in at least 8 of 10
bursts against FastAPI + PostgreSQL with 4 server workers.

Method (FR-12, FR-13, FR-14, FR-16 in miniature):
  1. One at a time: reset the boundary state, send N copies in sequence. Twice.
     If the two baselines differ, the route is nondeterministic: stop.
  2. All at once: reset, open N connections, send every request except its
     last byte, wait, then send the N last bytes in one tight loop.
  3. Compare normalized state (row counts, numeric sums, response-code set).
     Any difference from the one-at-a-time result is a violation.

Only the standard library plus psycopg. No writeskew internals yet: this
script exists to prove the timing works before anything else is built.
"""

from __future__ import annotations

import argparse
import json
import os
import selectors
import socket
import sys
import time
from collections import Counter
from dataclasses import dataclass, field

import psycopg

# --------------------------------------------------------------------------
# HTTP/1.1 on raw sockets. A client library would hide the byte we hold back.
# --------------------------------------------------------------------------


def build_request(host: str, body: dict, user_id: int) -> bytes:
    payload = json.dumps(body, separators=(",", ":")).encode()
    head = (
        "POST /checkout HTTP/1.1\r\n"
        f"Host: {host}\r\n"
        "Content-Type: application/json\r\n"
        f"Authorization: Bearer user-{user_id}\r\n"
        f"Content-Length: {len(payload)}\r\n"
        "Connection: close\r\n"
        "\r\n"
    ).encode()
    return head + payload


def connect(addr: tuple[str, int]) -> socket.socket:
    s = socket.create_connection(addr, timeout=10)
    s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    return s


def read_status(chunks: bytes) -> int:
    line = chunks.split(b"\r\n", 1)[0]
    parts = line.split(b" ")
    if len(parts) < 2 or not parts[0].startswith(b"HTTP/"):
        return 0  # no valid response
    return int(parts[1])


def read_all(socks: list[socket.socket], timeout: float) -> list[int]:
    sel = selectors.DefaultSelector()
    bufs: dict[int, bytearray] = {}
    for i, s in enumerate(socks):
        s.setblocking(False)
        sel.register(s, selectors.EVENT_READ, i)
        bufs[i] = bytearray()
    open_count = len(socks)
    deadline = time.monotonic() + timeout
    while open_count and time.monotonic() < deadline:
        for key, _ in sel.select(timeout=max(0.0, deadline - time.monotonic())):
            s, i = key.fileobj, key.data
            try:
                data = s.recv(65536)
            except BlockingIOError:
                continue
            except OSError:
                data = b""
            if data:
                bufs[i] += data
            else:
                sel.unregister(s)
                s.close()
                open_count -= 1
    for key in list(sel.get_map().values()):
        key.fileobj.close()
    sel.close()
    return [read_status(bytes(bufs[i])) for i in range(len(socks))]


def send_one(addr: tuple[str, int], req: bytes) -> int:
    s = connect(addr)
    s.sendall(req)
    return read_all([s], timeout=15)[0]


@dataclass
class BurstResult:
    statuses: list[int]
    spread_us: float  # time between the first and the last released byte


def read_one_response(s: socket.socket) -> int:
    """Read exactly one keep-alive response (headers + Content-Length body)."""
    buf = bytearray()
    while b"\r\n\r\n" not in buf:
        chunk = s.recv(65536)
        if not chunk:
            raise ConnectionError("closed during warm-up")
        buf += chunk
    head, _, rest = bytes(buf).partition(b"\r\n\r\n")
    length = 0
    for line in head.split(b"\r\n")[1:]:
        k, _, v = line.partition(b":")
        if k.strip().lower() == b"content-length":
            length = int(v.strip())
    while len(rest) < length:
        chunk = s.recv(65536)
        if not chunk:
            raise ConnectionError("closed during warm-up")
        rest += chunk
    return read_status(head)


def burst(addr: tuple[str, int], reqs: list[bytes], settle_ms: int, warmup: bytes | None = None) -> BurstResult:
    socks = [connect(addr) for _ in reqs]  # pre-opened connections
    if warmup:
        # One cheap keep-alive request per connection first, so every worker has
        # accepted its connection and run the request path once before the race.
        for s in socks:
            s.sendall(warmup)
        for s in socks:
            read_one_response(s)
    for s, r in zip(socks, reqs):
        s.sendall(r[:-1])  # everything except the last byte
    time.sleep(settle_ms / 1000)  # let every worker parse the headers and wait
    last = [r[-1:] for r in reqs]
    t0 = time.perf_counter_ns()
    for s, b in zip(socks, last):  # the release: N single-byte sends, no work between
        s.send(b)
    t1 = time.perf_counter_ns()
    return BurstResult(read_all(socks, timeout=15), (t1 - t0) / 1000)


# --------------------------------------------------------------------------
# Database: boundary reset and normalized state. The spike resets with SQL;
# real snapshot/restore (FR-9) comes later.
# --------------------------------------------------------------------------


def reset(db: psycopg.Connection, book_id: int, stock: int) -> None:
    with db.cursor() as cur:
        cur.execute("TRUNCATE orders RESTART IDENTITY")
        cur.execute("UPDATE books SET stock = %s WHERE id = %s", (stock, book_id))
    db.commit()


def state(db: psycopg.Connection, statuses: list[int]) -> dict:
    with db.cursor() as cur:
        cur.execute(
            "SELECT count(*), coalesce(sum(qty), 0), coalesce(sum(total_paise), 0) FROM orders"
        )
        n, qty, paise = cur.fetchone()
        cur.execute("SELECT coalesce(sum(stock), 0) FROM books")
        (stock,) = cur.fetchone()
    db.commit()
    return {
        "orders.count": n,
        "orders.qty.sum": int(qty),
        "orders.total_paise.sum": int(paise),
        "books.stock.sum": int(stock),
        "response.codes": sorted(set(statuses)),
    }


def orders_timeline(db: psycopg.Connection) -> list[tuple[int, int, float]]:
    with db.cursor() as cur:
        cur.execute(
            "SELECT id, user_id, extract(epoch FROM created_at - min(created_at) OVER ()) * 1000 "
            "FROM orders ORDER BY created_at, id"
        )
        rows = [(r[0], r[1], float(r[2])) for r in cur.fetchall()]
    db.commit()
    return rows


def differences(serial: dict, together: dict) -> list[str]:
    return [
        f"{k}: one-at-a-time {serial[k]} vs at-once {together[k]}"
        for k in serial
        if serial[k] != together[k]
    ]


# --------------------------------------------------------------------------


@dataclass
class Run:
    label: str
    violations: int = 0
    rows: list[dict] = field(default_factory=list)


def wait_healthy(addr: tuple[str, int], host: str, seconds: int = 90) -> None:
    req = f"GET /health HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n\r\n".encode()
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            if send_one(addr, req) == 200:
                return
        except OSError:
            pass
        time.sleep(0.5)
    sys.exit(f"app at {host} not healthy after {seconds}s")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--target", default=os.environ.get("WS_TARGET", "127.0.0.1:8000"), help="host:port of the app")
    ap.add_argument("--db", default=os.environ.get("WS_DB", "postgresql://bookshop:bookshop@127.0.0.1:5432/bookshop"))
    ap.add_argument("--n", type=int, default=20, help="copies per burst (PRD default 20)")
    ap.add_argument("--bursts", type=int, default=10, help="bursts (PRD default 10)")
    ap.add_argument("--identity", choices=["same-user", "many-users"], default="many-users")
    ap.add_argument("--book", type=int, default=7)
    ap.add_argument("--stock", type=int, default=1, help="boundary value for the checked column")
    ap.add_argument("--settle-ms", type=int, default=100)
    ap.add_argument("--warmup", action="store_true",
                    help="send GET /health on each connection (keep-alive) before the burst")
    ap.add_argument("--expect", choices=["bug", "clean"], default="bug",
                    help="bug: pass at >= --need violations. clean: pass at 0 violations")
    ap.add_argument("--need", type=int, default=8)
    ap.add_argument("--label", default="bookshop")
    ap.add_argument("--json", help="write the raw results here")
    a = ap.parse_args()

    host, port = a.target.rsplit(":", 1)
    addr = (host, int(port))
    users = [1] * a.n if a.identity == "same-user" else list(range(1, a.n + 1))
    body = {"book_id": a.book, "qty": 1}
    reqs = [build_request(a.target, body, u) for u in users]
    warm = (
        f"GET /books/{a.book} HTTP/1.1\r\nHost: {a.target}\r\n\r\n".encode()
        if a.warmup
        else None
    )

    wait_healthy(addr, a.target)
    db = psycopg.connect(a.db)

    print(f"writeskew spike  {a.label}  POST /checkout  N={a.n}  bursts={a.bursts}  "
          f"identity={a.identity}  warmup={'on' if a.warmup else 'off'}  boundary books[{a.book}].stock={a.stock}")

    # 1. One at a time, twice (FR-14 nondeterminism guard).
    baselines = []
    for _ in range(2):
        reset(db, a.book, a.stock)
        statuses = [send_one(addr, r) for r in reqs]
        baselines.append(state(db, statuses))
    if baselines[0] != baselines[1]:
        print("NONDETERMINISTIC: the two one-at-a-time runs differ:")
        for d in differences(*baselines):
            print("  " + d)
        return 2
    serial = baselines[0]
    print(f"one at a time    {serial['orders.count']} order(s), stock sum {serial['books.stock.sum']}, "
          f"codes {serial['response.codes']}  (stable across 2 runs)")

    # 2. All at once.
    run = Run(a.label)
    worst = (0, None)
    for i in range(1, a.bursts + 1):
        reset(db, a.book, a.stock)
        res = burst(addr, reqs, a.settle_ms, warm)
        together = state(db, res.statuses)
        diff = differences(serial, together)
        codes = Counter(res.statuses)
        if diff:
            run.violations += 1
            if together["orders.count"] > worst[0]:
                worst = (together["orders.count"], orders_timeline(db))
        run.rows.append({"burst": i, "spread_us": res.spread_us, "codes": dict(codes),
                         "state": together, "differences": diff})
        mark = "VIOLATION" if diff else "same"
        print(f"burst {i:02d}         {together['orders.count']:>2} order(s)  stock sum "
              f"{together['books.stock.sum']}  codes {dict(sorted(codes.items()))}  "
              f"release spread {res.spread_us:7.1f} µs  {mark}")

    # 3. Verdict.
    print()
    print(f"violations       {run.violations} of {a.bursts} bursts")
    if worst[1]:
        print(f"worst burst      {worst[0]} orders from {a.stock} copy in stock:")
        for oid, uid, ms in worst[1]:
            print(f"                 order {oid:>2}  user {uid:>2}  txn start +{ms:6.2f} ms")
    if a.expect == "bug":
        ok = run.violations >= a.need
        print(f"GATE {'PASS' if ok else 'FAIL'}       need >= {a.need} of {a.bursts} on the planted app")
    else:
        ok = run.violations == 0
        print(f"GATE {'PASS' if ok else 'FAIL'}       need 0 of {a.bursts} on the clean twin")
    
    if a.json:
        out_path = os.path.abspath(a.json)
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        with open(out_path, "w") as f:
            json.dump({"label": a.label, "args": vars(a), "serial": serial,
                       "violations": run.violations, "bursts": run.rows}, f, indent=2)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
