#!/usr/bin/env python3
"""Burst check script for bookshop race bugs (Lane B, S2-B-01).

Usage:
  uv run python racebench/apps/bookshop/burst_check.py <planted|clean>
    [--routes signup,deposit] [--bursts 10] [--n 2]

Tests that:
  - planted twin reproduces duplicate creation (signup) and lost update (deposit)
    in at least 8 of 10 bursts at N = 2.
  - clean twin shows 0 violations for the same bursts.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from writeskew.sandbox.compose import DockerSandbox

REPO_ROOT = Path(__file__).resolve().parents[3]

DRIVER_BURST_RUNNER = """
import json
import selectors
import socket
import sys
import time

def run():
    raw_in = sys.stdin.read()
    data = json.loads(raw_in)
    host, port_str = data.get("target", "api:8000").split(":")
    port = int(port_str)
    settle_ms = data.get("settle_ms", 100)
    requests = data["requests"]

    payloads = []
    for req in requests:
        method = req["method"]
        path = req["path"]
        raw_b = req.get("body", "")
        body = raw_b.encode("utf-8") if isinstance(raw_b, str) else raw_b
        headers = req.get("headers", {})
        h_lines = [f"{method} {path} HTTP/1.1", f"Host: {host}:{port}"]
        for k, v in headers.items():
            h_lines.append(f"{k}: {v}")
        h_lines.append(f"Content-Length: {len(body)}")
        h_lines.append("Connection: close")
        crlf = chr(13) + chr(10)
        head = crlf.join(h_lines) + crlf + crlf
        payloads.append(head.encode("utf-8") + body)

    socks = []
    for _ in payloads:
        s = socket.create_connection((host, port), timeout=10)
        s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        socks.append(s)

    for s, p in zip(socks, payloads):
        s.sendall(p[:-1])

    time.sleep(settle_ms / 1000.0)

    last = [p[-1:] for p in payloads]
    t0 = time.perf_counter_ns()
    for s, b in zip(socks, last):
        s.send(b)
    t1 = time.perf_counter_ns()

    sel = selectors.DefaultSelector()
    bufs = {}
    for i, s in enumerate(socks):
        s.setblocking(False)
        sel.register(s, selectors.EVENT_READ, i)
        bufs[i] = bytearray()

    open_count = len(socks)
    deadline = time.monotonic() + 15.0
    while open_count and time.monotonic() < deadline:
        for key, _ in sel.select(timeout=max(0.0, deadline - time.monotonic())):
            s, i = key.fileobj, key.data
            try:
                chunk = s.recv(65536)
            except Exception:
                chunk = b""
            if chunk:
                bufs[i] += chunk
            else:
                sel.unregister(s)
                s.close()
                open_count -= 1

    for key in list(sel.get_map().values()):
        key.fileobj.close()
    sel.close()

    statuses = []
    b_crlf = bytes([13, 10])
    for i in range(len(payloads)):
        lines = bytes(bufs[i]).split(b_crlf, 1)
        if lines and lines[0].startswith(b"HTTP/"):
            parts = lines[0].split(b" ")
            statuses.append(int(parts[1]))
        else:
            statuses.append(0)

    print(json.dumps({"statuses": statuses, "spread_us": (t1 - t0) / 1000.0}))

if __name__ == "__main__":
    run()
"""


def _send_burst_via_driver(
    sandbox: DockerSandbox,
    requests: list[dict[str, Any]],
    settle_ms: int = 100,
) -> tuple[list[int], float]:
    """Execute concurrent requests from inside the driver container."""
    input_payload = json.dumps(
        {
            "target": f"{sandbox.config.app.service}:8000",
            "settle_ms": settle_ms,
            "requests": requests,
        }
    )
    sandbox.out_dir.mkdir(parents=True, exist_ok=True)
    runner_path = sandbox.out_dir / "burst_runner.py"
    runner_path.write_text(DRIVER_BURST_RUNNER, encoding="utf-8")

    res = sandbox.exec_in_service(
        "driver",
        ["python", "/writeskew/out/burst_runner.py"],
        input_data=input_payload,
    )
    if res.returncode != 0:
        raise RuntimeError(f"Driver burst execution failed:\n{res.stderr or res.stdout}")

    out_line = ""
    for line in res.stdout.splitlines():
        line_clean = line.strip()
        if line_clean.startswith("{") and line_clean.endswith("}"):
            out_line = line_clean
            break

    if not out_line:
        raise RuntimeError(f"No JSON output from driver burst execution:\n{res.stdout}")

    data = json.loads(out_line)
    return data["statuses"], data["spread_us"]


def _exec_sql(sandbox: DockerSandbox, sql_text: str) -> str:
    """Execute SQL inside db container via psql and return stripped stdout."""
    from writeskew.sandbox.snapshot import psql_command

    cmd = f"{psql_command(sandbox.db_dsn)} -A -t"
    proc = sandbox.exec_in_db(cmd, input_data=sql_text)
    return proc.stdout.strip()


def run_burst_check(
    twin: str,
    routes: list[str] | None = None,
    bursts: int = 10,
    n: int = 2,
    verbose: bool = True,
) -> dict[str, int]:
    """Run burst check against the specified bookshop twin."""
    if twin not in ("planted", "clean"):
        raise ValueError(f"Unknown twin '{twin}', must be 'planted' or 'clean'")

    if routes is None:
        routes = ["signup", "deposit"]

    app_dir = REPO_ROOT / "racebench" / "apps" / "bookshop" / twin
    if not app_dir.exists():
        raise FileNotFoundError(f"App dir {app_dir} does not exist")

    sandbox = DockerSandbox(app_dir)
    results: dict[str, int] = {}

    if verbose:
        print(f"writeskew burst_check  {twin}  routes={routes}  N={n}  bursts={bursts}")

    try:
        sandbox.up()

        # Warm-up: open database connections across worker processes
        if verbose:
            print("warm-up: 3 throwaway bursts to open per-worker database connections")
        warmup_reqs = [
            {"method": "GET", "path": "/health", "headers": {}} for _ in range(max(n, 4))
        ]
        for _ in range(3):
            _send_burst_via_driver(sandbox, warmup_reqs, settle_ms=50)

        # Take baseline snapshot
        sandbox.snapshot()

        for route in routes:
            route_clean = route.strip().lower().removeprefix("post /").removeprefix("/")
            if verbose:
                print(f"\nPOST /{route_clean}:")

            violations = 0

            for b_idx in range(1, bursts + 1):
                sandbox.restore()

                if route_clean in ("signup", "post /signup"):
                    signup_email = "race_signup@example.com"
                    body = json.dumps({"email": signup_email, "name": f"User {b_idx}"})
                    reqs = [
                        {
                            "method": "POST",
                            "path": "/signup",
                            "headers": {"Content-Type": "application/json"},
                            "body": body,
                        }
                        for _ in range(n)
                    ]

                    statuses, spread = _send_burst_via_driver(sandbox, reqs)
                    cnt_out = _exec_sql(
                        sandbox,
                        f"SELECT count(*) FROM users WHERE email = '{signup_email}';",
                    )
                    count = int(cnt_out) if cnt_out.isdigit() else 0

                    is_violation = count > 1
                    if is_violation:
                        violations += 1

                    if verbose:
                        code_counts = dict(sorted(Counter(statuses).items()))
                        mark = "VIOLATION" if is_violation else "same"
                        print(
                            f"  burst {b_idx:02d}: codes={code_counts}  "
                            f"users with email={count}  spread={spread:6.1f} µs  {mark}"
                        )

                elif route_clean in ("deposit", "wallet/deposit", "post /wallet/deposit"):
                    deposit_amount = 50
                    user_id = 1
                    bal_out = _exec_sql(
                        sandbox,
                        f"SELECT balance FROM wallets WHERE user_id = {user_id};",
                    )
                    initial_bal = int(bal_out) if bal_out.isdigit() else 100

                    body = json.dumps({"amount": deposit_amount})
                    reqs = [
                        {
                            "method": "POST",
                            "path": "/wallet/deposit",
                            "headers": {
                                "Content-Type": "application/json",
                                "Authorization": f"Bearer user-{user_id}",
                            },
                            "body": body,
                        }
                        for _ in range(n)
                    ]

                    statuses, spread = _send_burst_via_driver(sandbox, reqs)
                    bal_out = _exec_sql(
                        sandbox,
                        f"SELECT balance FROM wallets WHERE user_id = {user_id};",
                    )
                    final_bal = int(bal_out) if bal_out.isdigit() else 0

                    expected_bal = initial_bal + n * deposit_amount
                    is_violation = final_bal != expected_bal
                    if is_violation:
                        violations += 1

                    if verbose:
                        code_counts = dict(sorted(Counter(statuses).items()))
                        mark = "VIOLATION" if is_violation else "same"
                        print(
                            f"  burst {b_idx:02d}: codes={code_counts}  "
                            f"balance={final_bal} (expected {expected_bal})  "
                            f"spread={spread:6.1f} µs  {mark}"
                        )

                elif route_clean in ("checkout", "post /checkout"):
                    book_id = 7
                    _exec_sql(
                        sandbox,
                        f"UPDATE books SET stock = 1 WHERE id = {book_id}; "
                        f"DELETE FROM orders WHERE book_id = {book_id};",
                    )
                    body = json.dumps({"book_id": book_id, "qty": 1})
                    reqs = [
                        {
                            "method": "POST",
                            "path": "/checkout",
                            "headers": {
                                "Content-Type": "application/json",
                                "Authorization": f"Bearer user-{i + 1}",
                            },
                            "body": body,
                        }
                        for i in range(n)
                    ]

                    statuses, spread = _send_burst_via_driver(sandbox, reqs)
                    cnt_out = _exec_sql(
                        sandbox,
                        f"SELECT count(*) FROM orders WHERE book_id = {book_id};",
                    )
                    orders_count = int(cnt_out) if cnt_out.isdigit() else 0

                    is_violation = orders_count > 1
                    if is_violation:
                        violations += 1

                    if verbose:
                        code_counts = dict(sorted(Counter(statuses).items()))
                        mark = "VIOLATION" if is_violation else "same"
                        print(
                            f"  burst {b_idx:02d}: codes={code_counts}  "
                            f"orders={orders_count}  spread={spread:6.1f} µs  {mark}"
                        )

            results[route_clean] = violations
            if verbose:
                print(f"  {route_clean}: {violations} of {bursts} bursts violated")

    finally:
        sandbox.down()

    return results


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("twin", choices=["planted", "clean"], help="Which twin to test")
    parser.add_argument(
        "--routes",
        default="signup,deposit",
        help="Comma-separated routes to test (e.g. 'signup,deposit' or 'checkout,signup,deposit')",
    )
    parser.add_argument("--bursts", type=int, default=10, help="Number of bursts per route")
    parser.add_argument("--n", type=int, default=2, help="Number of concurrent requests per burst")

    args = parser.parse_args()
    routes = [r.strip() for r in args.routes.split(",") if r.strip()]

    results = run_burst_check(args.twin, routes=routes, bursts=args.bursts, n=args.n, verbose=True)

    print("\nSummary:")
    all_ok = True
    for route, violations in results.items():
        if args.twin == "planted":
            ok = violations >= 8
            need_str = ">= 8"
        else:
            ok = violations == 0
            need_str = "0"
        status = "PASS" if ok else "FAIL"
        if not ok:
            all_ok = False
        summary_line = (
            f"  {route}: {violations} of {args.bursts} bursts violated "
            f"(need {need_str}) -> {status}"
        )
        print(summary_line)

    if all_ok:
        print("\nALL CHECKS PASSED")
        return 0
    else:
        print("\nONE OR MORE CHECKS FAILED")
        return 1


if __name__ == "__main__":
    sys.exit(main())
