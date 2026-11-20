#!/usr/bin/env python3
"""Burst check script for ledger race bugs (Lane B, S4-B-01).

Usage:
  uv run python racebench/apps/ledger/burst_check.py <planted|clean>
    [--routes withdrawals,accounts,invoices,transfers,payouts,notifications]
    [--bursts 10] [--n 2]

Tests that:
  - planted twin reproduces:
    1. limit overrun on withdrawal (POST /withdrawals) in >= 8 of 10 bursts at N = 2.
    2. duplicate creation on accounts (POST /accounts) in >= 8 of 10 bursts at N = 2.
    3. duplicate creation on invoices (POST /invoices) in >= 8 of 10 bursts at N = 2.
    4. lost update on transfers (POST /transfers) in >= 8 of 10 bursts at N = 2.
    5. retry duplication on payouts (POST /payouts) showing 2 Stripe stub calls
       in >= 8 of 10 bursts at N = 2.
    6. retry duplication on notifications (POST /notifications) showing 2 SendGrid stub calls
       in >= 8 of 10 bursts at N = 2.
  - clean twin shows 0 violations for all six routes.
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
    """Run burst check against the specified ledger twin."""
    if twin not in ("planted", "clean"):
        raise ValueError(f"Unknown twin '{twin}', must be 'planted' or 'clean'")

    all_supported = ["withdrawals", "accounts", "invoices", "transfers", "payouts", "notifications"]
    if routes is None:
        routes = all_supported

    app_dir = REPO_ROOT / "racebench" / "apps" / "ledger" / twin
    if not app_dir.exists():
        raise FileNotFoundError(f"App dir {app_dir} does not exist")

    sandbox = DockerSandbox(app_dir)
    results: dict[str, int] = {}

    if verbose:
        print(f"writeskew burst_check  ledger/{twin}  routes={routes}  N={n}  bursts={bursts}")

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

        # Reset accounts to clean seed values before taking snapshot
        _exec_sql(
            sandbox,
            "UPDATE accounts SET balance = 1000 WHERE id IN (1, 2); "
            "UPDATE accounts SET balance = 100 WHERE id = 3;",
        )

        # Take baseline snapshot
        sandbox.snapshot()

        for route in routes:
            route_clean = route.strip().lower().removeprefix("post /").removeprefix("/")
            if verbose:
                print(f"\nPOST /{route_clean}:")

            violations = 0

            for b_idx in range(1, bursts + 1):
                sandbox.restore()

                if route_clean == "withdrawals":
                    _exec_sql(sandbox, "UPDATE accounts SET balance = 100 WHERE id = 3;")
                    body = json.dumps({"account_id": 3, "amount": 100})
                    reqs = [
                        {
                            "method": "POST",
                            "path": "/withdrawals",
                            "headers": {"Content-Type": "application/json"},
                            "body": body,
                        }
                        for _ in range(n)
                    ]
                    statuses, spread = _send_burst_via_driver(sandbox, reqs)
                    success_count = sum(1 for s in statuses if s == 201)
                    is_violation = success_count > 1
                    if is_violation:
                        violations += 1
                    if verbose:
                        code_counts = dict(sorted(Counter(statuses).items()))
                        mark = "VIOLATION" if is_violation else "same"
                        print(
                            f"  burst {b_idx:02d}: codes={code_counts}  "
                            f"201_count={success_count}  spread={spread:6.1f} us  {mark}"
                        )

                elif route_clean == "accounts":
                    acc_num = f"ACC-BURST-{b_idx:02d}"
                    body = json.dumps(
                        {"account_number": acc_num, "name": "Burst Corp", "balance": 1000}
                    )
                    reqs = [
                        {
                            "method": "POST",
                            "path": "/accounts",
                            "headers": {"Content-Type": "application/json"},
                            "body": body,
                        }
                        for _ in range(n)
                    ]
                    statuses, spread = _send_burst_via_driver(sandbox, reqs)
                    cnt_out = _exec_sql(
                        sandbox,
                        f"SELECT count(*) FROM accounts WHERE account_number = '{acc_num}';",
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
                            f"accounts={count}  spread={spread:6.1f} us  {mark}"
                        )

                elif route_clean == "invoices":
                    inv_ref = f"INV-BURST-{b_idx:02d}"
                    body = json.dumps({"reference": inv_ref, "amount": 250})
                    reqs = [
                        {
                            "method": "POST",
                            "path": "/invoices",
                            "headers": {"Content-Type": "application/json"},
                            "body": body,
                        }
                        for _ in range(n)
                    ]
                    statuses, spread = _send_burst_via_driver(sandbox, reqs)
                    cnt_out = _exec_sql(
                        sandbox,
                        f"SELECT count(*) FROM invoices WHERE reference = '{inv_ref}';",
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
                            f"invoices={count}  spread={spread:6.1f} us  {mark}"
                        )

                elif route_clean == "transfers":
                    body = json.dumps({"from_account_id": 1, "to_account_id": 2, "amount": 50})
                    reqs = [
                        {
                            "method": "POST",
                            "path": "/transfers",
                            "headers": {"Content-Type": "application/json"},
                            "body": body,
                        }
                        for _ in range(n)
                    ]
                    statuses, spread = _send_burst_via_driver(sandbox, reqs)
                    b1_out = _exec_sql(sandbox, "SELECT balance FROM accounts WHERE id = 1;")
                    b2_out = _exec_sql(sandbox, "SELECT balance FROM accounts WHERE id = 2;")
                    b1 = int(b1_out) if b1_out.isdigit() else 0
                    b2 = int(b2_out) if b2_out.isdigit() else 0
                    # Expected: 1000 - 2*50 = 900 for acc 1, 1000 + 2*50 = 1100 for acc 2.
                    is_violation = (b1 != 900) or (b2 != 1100)
                    if is_violation:
                        violations += 1
                    if verbose:
                        code_counts = dict(sorted(Counter(statuses).items()))
                        mark = "VIOLATION" if is_violation else "same"
                        print(
                            f"  burst {b_idx:02d}: codes={code_counts}  "
                            f"acc1_bal={b1} acc2_bal={b2}  spread={spread:6.1f} us  {mark}"
                        )

                elif route_clean == "payouts":
                    initial_stub = sandbox.stub_calls().get("stripe", 0)
                    if initial_stub != 0:
                        raise RuntimeError(f"Stripe stub calls not 0 after restore: {initial_stub}")

                    idemp_key = f"ws-ledger-payout-b{b_idx:02d}"
                    body = json.dumps({"amount": 500, "currency": "usd"})
                    reqs = [
                        {
                            "method": "POST",
                            "path": "/payouts",
                            "headers": {
                                "Content-Type": "application/json",
                                "Idempotency-Key": idemp_key,
                            },
                            "body": body,
                        }
                        for _ in range(n)
                    ]
                    statuses, spread = _send_burst_via_driver(sandbox, reqs)
                    stripe_calls = sandbox.stub_calls().get("stripe", 0)
                    is_violation = stripe_calls > 1
                    if is_violation:
                        violations += 1
                    if verbose:
                        code_counts = dict(sorted(Counter(statuses).items()))
                        mark = "VIOLATION" if is_violation else "same"
                        print(
                            f"  burst {b_idx:02d}: codes={code_counts}  "
                            f"key={idemp_key}  stripe_calls={stripe_calls}  "
                            f"spread={spread:6.1f} us  {mark}"
                        )

                elif route_clean == "notifications":
                    initial_stub = sandbox.stub_calls().get("sendgrid", 0)
                    if initial_stub != 0:
                        msg = f"SendGrid stub calls not 0 after restore: {initial_stub}"
                        raise RuntimeError(msg)

                    idemp_key = f"ws-ledger-notif-b{b_idx:02d}"
                    body = json.dumps(
                        {
                            "account_id": 1,
                            "recipient": "audit@ledger.internal",
                            "message": "Monthly audit summary ready",
                        }
                    )
                    reqs = [
                        {
                            "method": "POST",
                            "path": "/notifications",
                            "headers": {
                                "Content-Type": "application/json",
                                "Idempotency-Key": idemp_key,
                            },
                            "body": body,
                        }
                        for _ in range(n)
                    ]
                    statuses, spread = _send_burst_via_driver(sandbox, reqs)
                    sendgrid_calls = sandbox.stub_calls().get("sendgrid", 0)
                    is_violation = sendgrid_calls > 1
                    if is_violation:
                        violations += 1
                    if verbose:
                        code_counts = dict(sorted(Counter(statuses).items()))
                        mark = "VIOLATION" if is_violation else "same"
                        print(
                            f"  burst {b_idx:02d}: codes={code_counts}  "
                            f"key={idemp_key}  sendgrid_calls={sendgrid_calls}  "
                            f"spread={spread:6.1f} us  {mark}"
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
        default="withdrawals,accounts,invoices,transfers,payouts,notifications",
        help="Comma-separated routes to test",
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
