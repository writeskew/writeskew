"""Capture one real race from a PostgreSQL statement log, as JSON for the brand generators.

The log comes from a spike gate run (spike/gate.py) against the planted bookshop, with
log_min_duration_statement = 0 and log_line_prefix = '%m [%p] '. The parsing follows
spike/parse_pg_log.py: every "TRUNCATE orders" starts a segment, the first two segments are
the one-at-a-time baselines, and the rest are bursts.

For each request (one backend pid) in the chosen burst we keep the time of the book read,
the stock write, the order insert and the commit or rollback. PostgreSQL log timestamps
have millisecond resolution, so we also keep the log line number: it orders events that
share a millisecond.

Usage:
    python design/brand/gen/capture_race.py postgres.log [--burst N] > race.json
Without --burst, the burst with the most orders is chosen.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime

LINE = re.compile(
    r"^(\S+ \S+) \S+ \[(\d+)\] LOG:  duration: [\d.]+ ms  (?:statement|execute [^:]*): (.*)$"
)
BASELINES = 2


def segments(lines: list[str]) -> list[list[tuple[int, datetime, str, str]]]:
    segs: list[list[tuple[int, datetime, str, str]]] = []
    cur: list[tuple[int, datetime, str, str]] | None = None
    for no, line in enumerate(lines, 1):
        m = LINE.match(line.rstrip())
        if not m:
            continue
        t = datetime.strptime(m[1], "%Y-%m-%d %H:%M:%S.%f")
        pid, sql = m[2], m[3]
        if sql.startswith("TRUNCATE orders"):
            cur = []
            segs.append(cur)
            continue
        if cur is not None:
            cur.append((no, t, pid, sql))
    return segs


def requests(seg: list[tuple[int, datetime, str, str]]) -> list[dict]:
    """One record per backend that read the book in this segment."""
    t0 = seg[0][1]

    def ms(t: datetime) -> float:
        return round((t - t0).total_seconds() * 1000, 3)

    by_pid: dict[str, dict] = {}
    for no, t, pid, sql in seg:
        rec = by_pid.setdefault(pid, {"pid": int(pid)})
        if sql.startswith("SELECT books"):
            rec["read"], rec["read_line"] = ms(t), no
        elif "read" in rec and sql.startswith("UPDATE books"):
            rec["write"], rec["write_line"] = ms(t), no
        elif "read" in rec and sql.startswith("INSERT INTO orders"):
            rec["insert"], rec["insert_line"] = ms(t), no
        elif "read" in rec and sql in ("COMMIT", "ROLLBACK") and "end" not in rec:
            rec["end"], rec["end_line"] = ms(t), no
            rec["outcome"] = "order" if "insert" in rec and sql == "COMMIT" else "refused"
    out = [r for r in by_pid.values() if "read" in r and "end" in r]
    return sorted(out, key=lambda r: r["read_line"])


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("log")
    ap.add_argument("--burst", type=int, help="1-based burst number (default: most orders)")
    a = ap.parse_args()
    with open(a.log, encoding="utf-8") as fh:
        segs = segments(fh.readlines())
    bursts = segs[BASELINES:]
    if not bursts:
        sys.exit("no bursts found: is this a gate run with statement logging on?")
    reqs = [requests(s) for s in bursts]
    orders = [sum(r["outcome"] == "order" for r in rs) for rs in reqs]
    idx = (a.burst - 1) if a.burst else max(range(len(bursts)), key=lambda i: orders[i])
    chosen = reqs[idx]
    first_commit = min((r["end"] for r in chosen if r["outcome"] == "order"), default=None)
    json.dump(
        {
            "source": "PostgreSQL statement log of a spike gate run on the planted bookshop",
            "resolution_ms": 1,
            "burst": idx + 1,
            "orders_per_burst": orders,
            "stock": 1,
            "orders": orders[idx],
            "first_commit_ms": first_commit,
            "reads_before_first_commit": sum(
                1 for r in chosen if first_commit is None or r["read"] < first_commit
            ),
            "requests": chosen,
        },
        sys.stdout,
        indent=1,
    )
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
