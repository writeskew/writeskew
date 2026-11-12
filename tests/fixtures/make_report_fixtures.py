"""Regenerate finding_ws001.json and scan_report_bookshop.json.

    uv run python tests/fixtures/make_report_fixtures.py

Numbers come from the week 1 spike (spike/results/planted-n20-run1.json: 9 of 10 bursts,
worst burst 14 orders from 1 copy). The timeline is ILLUSTRATIVE: it shows the shape the
report UI must draw (two buyers, both read stock = 1, both write). Lane C replaces it with
a real timeline from the SQL trace (task S2-C-03).
"""

from __future__ import annotations

import sys
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "src"))

from writeskew.core.models import (  # noqa: E402
    AppInfo,
    Boundary,
    BugClass,
    CallSite,
    Difference,
    EvidenceLevel,
    Finding,
    IdentityMode,
    NormalizedState,
    Rate,
    ScanReport,
    TimelineEvent,
)

read = CallSite(file="app/checkout.py", line=23, function="checkout")
write = CallSite(file="app/checkout.py", line=37, function="checkout")

serial = NormalizedState(
    metrics={
        "orders.count": 1,
        "orders.qty.sum": 1,
        "orders.total_paise.sum": 59900,
        "books.stock.sum": 17,
        "response.codes": [201, 409],
    }
)
worst = NormalizedState(
    metrics={
        "orders.count": 14,
        "orders.qty.sum": 14,
        "orders.total_paise.sum": 838600,
        "books.stock.sum": 17,
        "response.codes": [201, 409],
    }
)

finding = Finding(
    id="WS-001",
    route="POST /checkout",
    bug_class=BugClass.LIMIT_OVERRUN,
    level=EvidenceLevel.REPRODUCED,
    rate=Rate(violations=9, bursts=10),
    n=20,
    smallest_n=2,
    identity=IdentityMode.MANY_USERS,
    boundary=[
        Boundary(
            table="books",
            where={"id": 7},
            set={"stock": 1},
            reason="The dry run lowered stock by 1, so 1 copy allows exactly one sale.",
        )
    ],
    serial=serial,
    worst_burst=worst,
    differences=[
        Difference(metric="orders.count", serial=1, burst=14),
        Difference(metric="orders.qty.sum", serial=1, burst=14),
        Difference(metric="orders.total_paise.sum", serial=59900, burst=838600),
    ],
    read_sql="SELECT books.id, books.title, books.price_paise, books.stock FROM books WHERE books.id = %(pk_1)s",
    write_sql="UPDATE books SET stock=%(stock)s WHERE books.id = %(books_id)s",
    read_site=read,
    write_site=write,
    timeline=[
        TimelineEvent(
            t_ms=0.00, request=0, action="read", detail="reads stock = 1", call_site=read
        ),
        TimelineEvent(
            t_ms=0.12, request=1, action="read", detail="reads stock = 1", call_site=read
        ),
        TimelineEvent(
            t_ms=1.90,
            request=0,
            action="write",
            detail="writes stock = 0, adds order 1",
            call_site=write,
        ),
        TimelineEvent(
            t_ms=2.05,
            request=1,
            action="write",
            detail="writes stock = 0, adds order 2",
            call_site=write,
        ),
        TimelineEvent(t_ms=2.40, request=0, action="commit", detail="commits"),
        TimelineEvent(t_ms=2.61, request=1, action="commit", detail="commits"),
        TimelineEvent(t_ms=3.10, request=0, action="response", detail="201 Created"),
        TimelineEvent(t_ms=3.30, request=1, action="response", detail="201 Created"),
    ],
    headline="1 copy in stock, 20 buyers at once. One at a time: 1 order. At once: 14 orders.",
    explanation=(
        "Buyer A and buyer B both read stock = 1 before either one saved. "
        "Each one saw enough stock, so each one created an order. "
        "One copy was sold twice. Stock still shows 0, so the stock column hides the bug: "
        "only the order count shows it."
    ),
    test_path="tests/writeskew/test_ws_001_checkout.py",
)

report = ScanReport(
    tool_version="0.1.0",
    app=AppInfo(name="bookshop-api", stack="FastAPI, SQLAlchemy 2, PostgreSQL 16"),
    started_at=datetime(2026, 10, 22, 10, 28, 0, tzinfo=UTC),
    duration_s=41.7,
    routes_total=3,
    routes_changing_data=1,
    targets=1,
    findings=[finding],
    passed=[],
    nondeterministic=[],
    skipped={},
)

(HERE / "finding_ws001.json").write_text(finding.model_dump_json(indent=2) + "\n")
(HERE / "scan_report_bookshop.json").write_text(report.model_dump_json(indent=2) + "\n")
print("wrote finding_ws001.json and scan_report_bookshop.json")
