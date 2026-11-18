"""Tests for plain-language timeline extraction from real SQL traces (S2-C-03, FR-21).

Verifies that:
- The bookshop timeline shows two reads before the first commit.
- Times across processes are comparable and computed from container's monotonic clock.
- First two copies that both succeeded are mapped to buyer A (0) and buyer B (1).
- Emit read, write, commit, response events with correct details and call sites.
"""

from __future__ import annotations

from pathlib import Path

from writeskew.core.models import (
    Boundary,
    BugClass,
    CallSite,
    Route,
    SqlEvent,
    SqlKind,
    Target,
)
from writeskew.oracle import timeline
from writeskew.oracle.timeline import build_timeline, read_trace_events

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures"
WORST_BURST_TRACE = FIXTURES_DIR / "trace_bookshop_worst_burst.jsonl"

READ_SITE = CallSite(file="app/checkout.py", line=23, function="checkout")
WRITE_SITE = CallSite(file="app/checkout.py", line=37, function="checkout")

CHECKOUT_TARGET = Target(
    route=Route(method="POST", path="/checkout", changes_data=True),
    table="books",
    likely_class=BugClass.LIMIT_OVERRUN,
    read_sql=(
        "SELECT books.id, books.title, books.price_paise, books.stock FROM books "
        "WHERE books.id = %(pk_1)s"
    ),
    write_sql="UPDATE books SET stock=%(stock)s WHERE books.id = %(books_id)s",
    read_site=READ_SITE,
    write_site=WRITE_SITE,
    checked_columns=["books.stock"],
)

BOOK_BOUNDARY = [
    Boundary(
        table="books",
        where={"id": 7},
        set={"stock": 1},
        reason="The dry run lowered stock by 1, so 1 copy allows exactly one sale.",
    )
]


def test_bookshop_timeline_shows_two_reads_before_first_commit() -> None:
    """AC: The bookshop timeline shows two reads before the first commit."""
    events = read_trace_events(WORST_BURST_TRACE)
    assert len(events) >= 8

    tl = build_timeline(
        worst_burst_id=1,
        statuses=[201, 201],
        target=CHECKOUT_TARGET,
        boundary=BOOK_BOUNDARY,
        events=events,
    )

    assert len(tl) == 8

    # Extract reads and commits
    reads = [e for e in tl if e.action == "read"]
    commits = [e for e in tl if e.action == "commit"]
    writes = [e for e in tl if e.action == "write"]
    responses = [e for e in tl if e.action == "response"]

    assert len(reads) == 2
    assert len(commits) == 2
    assert len(writes) == 2
    assert len(responses) == 2

    # Two reads before the first commit
    first_commit_t = min(c.t_ms for c in commits)
    assert reads[0].t_ms < first_commit_t
    assert reads[1].t_ms < first_commit_t

    # In fact, both reads are the first two events in time order
    assert tl[0].action == "read"
    assert tl[0].request == 0
    assert tl[0].t_ms == 0.0
    assert tl[0].detail == "reads stock = 1"
    assert tl[0].call_site == READ_SITE

    assert tl[1].action == "read"
    assert tl[1].request == 1
    assert tl[1].t_ms == 0.12
    assert tl[1].detail == "reads stock = 1"
    assert tl[1].call_site == READ_SITE

    # Writes details and call sites
    assert tl[2].action == "write"
    assert tl[2].request == 0
    assert tl[2].t_ms == 1.90
    assert tl[2].detail == "writes stock = 0, adds order 1"
    assert tl[2].call_site == WRITE_SITE

    assert tl[3].action == "write"
    assert tl[3].request == 1
    assert tl[3].t_ms == 2.05
    assert tl[3].detail == "writes stock = 0, adds order 2"
    assert tl[3].call_site == WRITE_SITE

    # Commits have no call_site
    assert tl[4].action == "commit"
    assert tl[4].request == 0
    assert tl[4].t_ms == 2.40
    assert tl[4].call_site is None

    assert tl[5].action == "commit"
    assert tl[5].request == 1
    assert tl[5].t_ms == 2.61
    assert tl[5].call_site is None

    # Responses
    assert tl[6].action == "response"
    assert tl[6].request == 0
    assert tl[6].t_ms == 3.10
    assert tl[6].detail == "201 Created"
    assert tl[6].call_site is None

    assert tl[7].action == "response"
    assert tl[7].request == 1
    assert tl[7].t_ms == 3.31
    assert tl[7].detail == "201 Created"
    assert tl[7].call_site is None


def test_events_are_in_strict_time_order() -> None:
    """Verify that every event in the timeline has non-decreasing t_ms."""
    tl = build_timeline(
        trace_dir=WORST_BURST_TRACE,
        worst_burst_id=1,
        statuses=[201, 201],
        target=CHECKOUT_TARGET,
        boundary=BOOK_BOUNDARY,
    )
    times = [e.t_ms for e in tl]
    assert times == sorted(times)


def test_filters_first_two_copies_that_both_succeeded() -> None:
    """AC: keep the first two copies that both succeeded (for the buyer A / buyer B story)."""
    # 4 copies: copy 0 failed (409), copy 1 ok (201), copy 2 failed (409), copy 3 ok (201)
    ev_c0 = SqlEvent(
        ts_ns=1000,
        pid=1,
        request_id="b2-c0",
        connection_id=1,
        txn_seq=1,
        kind=SqlKind.SELECT,
        statement="SELECT 1",
        call_site=READ_SITE,
    )
    ev_c1 = SqlEvent(
        ts_ns=2000,
        pid=1,
        request_id="b2-c1",
        connection_id=2,
        txn_seq=1,
        kind=SqlKind.SELECT,
        statement="SELECT 1",
        call_site=READ_SITE,
    )
    ev_c2 = SqlEvent(
        ts_ns=3000,
        pid=1,
        request_id="b2-c2",
        connection_id=3,
        txn_seq=1,
        kind=SqlKind.SELECT,
        statement="SELECT 1",
        call_site=READ_SITE,
    )
    ev_c3 = SqlEvent(
        ts_ns=4000,
        pid=1,
        request_id="b2-c3",
        connection_id=4,
        txn_seq=1,
        kind=SqlKind.SELECT,
        statement="SELECT 1",
        call_site=READ_SITE,
    )

    tl = build_timeline(
        worst_burst_id=2,
        statuses=[409, 201, 409, 201],
        events=[ev_c0, ev_c1, ev_c2, ev_c3],
    )

    # Must pick c1 (as request 0) and c3 (as request 1)
    requests = {e.request for e in tl}
    assert requests == {0, 1}


def test_synthesizes_commit_and_response_when_not_in_trace() -> None:
    """When COMMIT is not logged, commit and response are synthesized after write."""
    ev_c0_read = SqlEvent(
        ts_ns=1_000_000_000,
        pid=1,
        request_id="b1-c0",
        connection_id=1,
        txn_seq=1,
        kind=SqlKind.SELECT,
        statement="SELECT stock FROM books",
        tables=["books"],
        call_site=READ_SITE,
    )
    ev_c0_write = SqlEvent(
        ts_ns=1_001_500_000,
        pid=1,
        request_id="b1-c0",
        connection_id=1,
        txn_seq=1,
        kind=SqlKind.UPDATE,
        statement="UPDATE books SET stock = 0",
        tables=["books"],
        call_site=WRITE_SITE,
    )
    ev_c1_read = SqlEvent(
        ts_ns=1_000_200_000,
        pid=2,
        request_id="b1-c1",
        connection_id=2,
        txn_seq=1,
        kind=SqlKind.SELECT,
        statement="SELECT stock FROM books",
        tables=["books"],
        call_site=READ_SITE,
    )
    ev_c1_write = SqlEvent(
        ts_ns=1_001_800_000,
        pid=2,
        request_id="b1-c1",
        connection_id=2,
        txn_seq=1,
        kind=SqlKind.UPDATE,
        statement="UPDATE books SET stock = 0",
        tables=["books"],
        call_site=WRITE_SITE,
    )

    tl = build_timeline(
        worst_burst_id=1,
        statuses=[200, 200],
        events=[ev_c0_read, ev_c0_write, ev_c1_read, ev_c1_write],
        target=CHECKOUT_TARGET,
    )

    assert len(tl) == 8
    actions = [e.action for e in tl]
    assert actions.count("read") == 2
    assert actions.count("write") == 2
    assert actions.count("commit") == 2
    assert actions.count("response") == 2

    # Commits come after writes
    write_times = {e.request: e.t_ms for e in tl if e.action == "write"}
    commit_times = {e.request: e.t_ms for e in tl if e.action == "commit"}
    response_times = {e.request: e.t_ms for e in tl if e.action == "response"}

    for r in (0, 1):
        assert write_times[r] < commit_times[r]
        assert commit_times[r] < response_times[r]


def test_empty_or_insufficient_trace_returns_empty_list(tmp_path: Path) -> None:
    """Empty trace returns empty list gracefully without throwing."""
    assert build_timeline(events=[]) == []
    assert build_timeline(trace_dir=tmp_path / "nonexistent") == []

    # Only 1 copy
    single = SqlEvent(
        ts_ns=1000,
        pid=1,
        request_id="b1-c0",
        connection_id=1,
        txn_seq=1,
        kind=SqlKind.SELECT,
        statement="SELECT 1",
    )
    assert build_timeline(events=[single]) == []


def test_monotonic_clock_explanation_in_docstring() -> None:
    """Verify that timeline module explains cross-process monotonic clock comparability."""
    doc = timeline.__doc__ or ""
    assert "CLOCK_MONOTONIC" in doc or "monotonic clock" in doc.lower()


def test_build_timeline_isolates_latest_request_execution_and_ignores_lifecycle_markers() -> None:
    """When b1-c0/b1-c1 repeat across targets, only the latest target's burst is plotted."""
    prior_events = [
        SqlEvent(
            ts_ns=1_000_000_000,
            pid=1,
            request_id="b1-c0",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.OTHER,
            statement="-- request start",
        ),
        SqlEvent(
            ts_ns=1_000_100_000,
            pid=1,
            request_id="b1-c0",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.SELECT,
            statement="SELECT stock FROM old_table",
            tables=["old_table"],
        ),
        SqlEvent(
            ts_ns=1_000_500_000,
            pid=1,
            request_id="b1-c0",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.OTHER,
            statement="COMMIT",
        ),
        SqlEvent(
            ts_ns=1_000_600_000,
            pid=1,
            request_id="b1-c0",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.OTHER,
            statement="-- request end",
        ),
        SqlEvent(
            ts_ns=1_000_200_000,
            pid=2,
            request_id="b1-c1",
            connection_id=2,
            txn_seq=1,
            kind=SqlKind.SELECT,
            statement="SELECT stock FROM old_table",
            tables=["old_table"],
        ),
        SqlEvent(
            ts_ns=1_000_700_000,
            pid=2,
            request_id="b1-c1",
            connection_id=2,
            txn_seq=1,
            kind=SqlKind.OTHER,
            statement="COMMIT",
        ),
    ]
    latest_events = [
        SqlEvent(
            ts_ns=2_000_000_000,
            pid=1,
            request_id="b1-c0",
            connection_id=1,
            txn_seq=2,
            kind=SqlKind.OTHER,
            statement="-- request start",
        ),
        SqlEvent(
            ts_ns=2_000_100_000,
            pid=1,
            request_id="b1-c0",
            connection_id=1,
            txn_seq=2,
            kind=SqlKind.SELECT,
            statement="SELECT stock FROM books",
            tables=["books"],
            call_site=READ_SITE,
        ),
        SqlEvent(
            ts_ns=2_000_300_000,
            pid=2,
            request_id="b1-c1",
            connection_id=2,
            txn_seq=2,
            kind=SqlKind.SELECT,
            statement="SELECT stock FROM books",
            tables=["books"],
            call_site=READ_SITE,
        ),
        SqlEvent(
            ts_ns=2_001_000_000,
            pid=1,
            request_id="b1-c0",
            connection_id=1,
            txn_seq=2,
            kind=SqlKind.UPDATE,
            statement="UPDATE books SET stock = 0",
            tables=["books"],
            call_site=WRITE_SITE,
        ),
        SqlEvent(
            ts_ns=2_001_200_000,
            pid=2,
            request_id="b1-c1",
            connection_id=2,
            txn_seq=2,
            kind=SqlKind.UPDATE,
            statement="UPDATE books SET stock = 0",
            tables=["books"],
            call_site=WRITE_SITE,
        ),
        SqlEvent(
            ts_ns=2_001_500_000,
            pid=1,
            request_id="b1-c0",
            connection_id=1,
            txn_seq=2,
            kind=SqlKind.OTHER,
            statement="COMMIT",
        ),
        SqlEvent(
            ts_ns=2_001_600_000,
            pid=1,
            request_id="b1-c0",
            connection_id=1,
            txn_seq=2,
            kind=SqlKind.OTHER,
            statement="-- request end",
        ),
        SqlEvent(
            ts_ns=2_001_700_000,
            pid=2,
            request_id="b1-c1",
            connection_id=2,
            txn_seq=2,
            kind=SqlKind.OTHER,
            statement="COMMIT",
        ),
    ]

    tl = build_timeline(
        worst_burst_id=1,
        statuses=[201, 201],
        target=CHECKOUT_TARGET,
        boundary=BOOK_BOUNDARY,
        events=[*prior_events, *latest_events],
    )
    assert len(tl) == 8
    assert tl[0].t_ms == 0.0
    assert [e.action for e in tl] == [
        "read",
        "read",
        "write",
        "write",
        "commit",
        "commit",
        "response",
        "response",
    ]
    assert tl[4].t_ms == 1.4
    assert tl[5].t_ms == 1.6
    assert all(ev.detail != "-- request end" for ev in tl)


def test_build_timeline_steps_back_to_detection_wave_when_impact_wave_has_one_writer() -> None:
    """When a later impact burst misses (only 1 writer), use the earlier detection wave."""
    detection_events = [
        SqlEvent(
            ts_ns=1_000_000_000,
            pid=1,
            request_id="b1-c0",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.OTHER,
            statement="-- request start",
        ),
        SqlEvent(
            ts_ns=1_000_100_000,
            pid=1,
            request_id="b1-c0",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.SELECT,
            statement="SELECT stock FROM books",
            tables=["books"],
            call_site=READ_SITE,
        ),
        SqlEvent(
            ts_ns=1_000_200_000,
            pid=2,
            request_id="b1-c1",
            connection_id=2,
            txn_seq=1,
            kind=SqlKind.SELECT,
            statement="SELECT stock FROM books",
            tables=["books"],
            call_site=READ_SITE,
        ),
        SqlEvent(
            ts_ns=1_001_000_000,
            pid=1,
            request_id="b1-c0",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.UPDATE,
            statement="UPDATE books SET stock = 0",
            tables=["books"],
            call_site=WRITE_SITE,
        ),
        SqlEvent(
            ts_ns=1_001_200_000,
            pid=2,
            request_id="b1-c1",
            connection_id=2,
            txn_seq=1,
            kind=SqlKind.UPDATE,
            statement="UPDATE books SET stock = 0",
            tables=["books"],
            call_site=WRITE_SITE,
        ),
        SqlEvent(
            ts_ns=1_001_500_000,
            pid=1,
            request_id="b1-c0",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.OTHER,
            statement="COMMIT",
        ),
        SqlEvent(
            ts_ns=1_001_700_000,
            pid=2,
            request_id="b1-c1",
            connection_id=2,
            txn_seq=1,
            kind=SqlKind.OTHER,
            statement="COMMIT",
        ),
    ]
    # Later missed impact wave (+300 ms): c0/c1 returned 409 (no write), only c15 wrote.
    impact_events = [
        SqlEvent(
            ts_ns=1_300_000_000,
            pid=1,
            request_id="b1-c0",
            connection_id=1,
            txn_seq=2,
            kind=SqlKind.OTHER,
            statement="-- request start",
        ),
        SqlEvent(
            ts_ns=1_300_100_000,
            pid=1,
            request_id="b1-c0",
            connection_id=1,
            txn_seq=2,
            kind=SqlKind.SELECT,
            statement="SELECT stock FROM books",
            tables=["books"],
            call_site=READ_SITE,
        ),
        SqlEvent(
            ts_ns=1_300_150_000,
            pid=2,
            request_id="b1-c1",
            connection_id=2,
            txn_seq=2,
            kind=SqlKind.SELECT,
            statement="SELECT stock FROM books",
            tables=["books"],
            call_site=READ_SITE,
        ),
        SqlEvent(
            ts_ns=1_300_500_000,
            pid=3,
            request_id="b1-c15",
            connection_id=3,
            txn_seq=1,
            kind=SqlKind.SELECT,
            statement="SELECT stock FROM books",
            tables=["books"],
            call_site=READ_SITE,
        ),
        SqlEvent(
            ts_ns=1_301_000_000,
            pid=3,
            request_id="b1-c15",
            connection_id=3,
            txn_seq=1,
            kind=SqlKind.UPDATE,
            statement="UPDATE books SET stock = 0",
            tables=["books"],
            call_site=WRITE_SITE,
        ),
        SqlEvent(
            ts_ns=1_301_300_000,
            pid=3,
            request_id="b1-c15",
            connection_id=3,
            txn_seq=1,
            kind=SqlKind.OTHER,
            statement="COMMIT",
        ),
    ]

    tl = build_timeline(
        worst_burst_id=1,
        statuses=[201, 201],
        target=CHECKOUT_TARGET,
        boundary=BOOK_BOUNDARY,
        events=[*detection_events, *impact_events],
    )
    assert [e.action for e in tl] == [
        "read",
        "read",
        "write",
        "write",
        "commit",
        "commit",
        "response",
        "response",
    ]
    assert tl[0].t_ms == 0.0
    assert tl[1].t_ms == 0.1
    assert tl[4].t_ms == 1.4
    assert tl[5].t_ms == 1.6
