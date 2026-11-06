"""The terminal summary of a scan (S1-D-02, FR-22): the PRD's "Terminal output of a scan"."""

from __future__ import annotations

import re
from pathlib import Path

from writeskew.core.models import EvidenceLevel, ScanReport
from writeskew.output.terminal import render, use_color

FIXTURE = Path(__file__).parent / "fixtures" / "scan_report_bookshop.json"
REPORT = ScanReport.model_validate_json(FIXTURE.read_text(encoding="utf-8"))
ANSI = re.compile(r"\x1b\[[0-9;]*m")

BOOKSHOP = """\
writeskew 0.1.0   bookshop-api   FastAPI, SQLAlchemy 2, PostgreSQL 16
Mapped 3 routes. 1 changes data. 1 reads, then writes, the same table.

FAIL WS-001 POST /checkout   limit overrun   Reproduced 9 of 10 bursts
     1 copy in stock, 20 buyers at once.
     One at a time: 1 order. At once: 14 orders.
     read   app/checkout.py:23   SELECT books.id, books.title, books.price_paise, books.stock FROM books WHERE books.id = %(pk_1)s
     write  app/checkout.py:37   UPDATE books SET stock=%(stock)s WHERE books.id = %(books_id)s
     test   tests/writeskew/test_ws_001_checkout.py

0 routes passed. Exit code 1.
"""  # noqa: E501


def clean_report() -> ScanReport:
    return REPORT.model_copy(update={"findings": [], "passed": ["POST /checkout"]})


def test_the_bookshop_report_renders_in_the_prd_layout() -> None:
    assert render(REPORT) == BOOKSHOP


def test_a_clean_scan_shows_the_route_that_passed_and_exit_code_0() -> None:
    text = render(clean_report())
    assert "\n\nPASS POST /checkout\n\n" in text
    assert text.endswith("1 route passed. Exit code 0.\n")
    assert "FAIL" not in text


def test_colour_is_only_on_fail_and_pass() -> None:
    both = REPORT.model_copy(update={"passed": ["POST /refund"]})
    coloured = render(both, color=True)
    assert ANSI.findall(coloured) == ["\x1b[1;31m", "\x1b[0m", "\x1b[1;32m", "\x1b[0m"]
    assert "\x1b[1;31mFAIL\x1b[0m WS-001" in coloured
    assert "\x1b[1;32mPASS\x1b[0m POST /refund" in coloured
    assert ANSI.sub("", coloured) == render(both)


def test_no_color_turns_colour_off_and_a_pipe_gets_none() -> None:
    assert use_color({}, is_tty=True)
    assert not use_color({"NO_COLOR": "1"}, is_tty=True)
    assert use_color({"NO_COLOR": ""}, is_tty=True)  # no-color.org: only a non-empty value counts
    assert not use_color({}, is_tty=False)


def test_a_suspected_finding_is_counted_not_shown_and_does_not_fail() -> None:
    suspected = REPORT.findings[0].model_copy(update={"level": EvidenceLevel.SUSPECTED})
    report = REPORT.model_copy(update={"findings": [suspected], "passed": ["POST /refund"]})
    text = render(report)
    assert "FAIL" not in text and "WS-001" not in text
    assert text.endswith("1 route passed. 1 suspected (see the report). Exit code 0.\n")


def test_routes_line_up_and_counts_read_naturally() -> None:
    first = REPORT.findings[0]
    second = first.model_copy(update={"id": "WS-002", "route": "POST /signup"})
    report = REPORT.model_copy(
        update={
            "routes_total": 1,
            "routes_changing_data": 2,
            "targets": 4,
            "findings": [first, second],
            "passed": ["PUT /a", "PUT /b"],
        }
    )
    text = render(report)
    assert "Mapped 1 route. 2 change data. 4 read, then write, the same table." in text
    assert "FAIL WS-001 POST /checkout   limit overrun" in text
    assert "FAIL WS-002 POST /signup     limit overrun" in text
    assert text.endswith("2 routes passed. Exit code 1.\n")
