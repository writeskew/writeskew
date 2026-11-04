"""Snapshot and restore from inside the driver container, on the real bookshop (Docker)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from writeskew.sandbox import DockerSandbox
from writeskew.sandbox.driver import write_handoff

PLANTED = Path(__file__).parents[2] / "racebench/apps/bookshop/planted"

# Runs in the driver container, which has writeskew installed and no Docker CLI.
INNER = r"""
import http.client, json
from writeskew.sandbox.driver import DriverSandbox

FACTS = "SELECT (SELECT count(*) FROM orders), (SELECT sum(stock) FROM books)"

def facts(sb):
    with sb.connect() as conn:
        return conn.execute(FACTS).fetchone()

with DriverSandbox.from_handoff() as sb:
    sb.snapshot()
    before = facts(sb)
    http = http.client.HTTPConnection(*sb.host_port, timeout=10)
    http.request("POST", "/checkout", body=json.dumps({"book_id": 3, "qty": 1}),
                 headers={"Content-Type": "application/json", "Authorization": "Bearer user-1"})
    status = http.getresponse().status
    after_checkout = facts(sb)
    sb.restore()
    print(json.dumps({
        "status": status,
        "before": list(before),
        "after_checkout": list(after_checkout),
        "after_restore": list(facts(sb)),
        "restore_ms": sb.last_restore_ms,
        "trace_files": len(list(sb.trace_dir.glob("*.jsonl"))),
    }))
"""


@pytest.mark.docker
def test_the_driver_restores_the_bookshop_over_a_connection() -> None:
    sandbox = DockerSandbox(PLANTED)
    try:
        sandbox.up()
        write_handoff(sandbox)
        result = sandbox.exec_in_driver(["python", "-c", INNER])
    finally:
        sandbox.down()
    facts = json.loads(result.stdout.strip().splitlines()[-1])
    assert facts["status"] == 201
    assert facts["before"] == [0, 18]  # the seed: no orders, 12 + 1 + 5 copies
    assert facts["after_checkout"] == [1, 17]
    assert facts["after_restore"] == [0, 18]
    assert facts["restore_ms"] < 300  # S1-B-02's limit, now measured from the driver
    assert facts["trace_files"] >= 1  # the hook's lines reach the driver too
