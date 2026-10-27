"""The fixtures must always validate against the contracts. A failure here means a
contract change PR forgot to regenerate tests/fixtures/ (see tests/fixtures/README.md)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from writeskew.core.models import (
    CONTRACT_VERSION,
    EvidenceLevel,
    Finding,
    HttpRequest,
    ScanReport,
    SqlEvent,
    SqlKind,
)

FIX = Path(__file__).parent / "fixtures"


def _trace(name: str) -> list[SqlEvent]:
    lines = (FIX / name).read_text().splitlines()
    return [SqlEvent.model_validate_json(line) for line in lines if line.strip()]


def test_planted_trace_has_read_then_write_on_books() -> None:
    events = _trace("trace_bookshop_checkout.jsonl")
    kinds = [(e.kind, tuple(e.tables)) for e in events]
    assert (SqlKind.SELECT, ("books",)) in kinds
    assert (SqlKind.UPDATE, ("books",)) in kinds
    books_read = next(e for e in events if e.kind == SqlKind.SELECT and e.tables == ["books"])
    assert books_read.for_update is False
    assert books_read.call_site is not None and books_read.call_site.file == "app/checkout.py"


def test_clean_trace_locks_the_row() -> None:
    events = _trace("trace_bookshop_checkout_clean.jsonl")
    books_read = next(e for e in events if e.kind == SqlKind.SELECT and e.tables == ["books"])
    assert books_read.for_update is True


def test_openapi_fixture_has_checkout() -> None:
    spec = json.loads((FIX / "openapi_bookshop.json").read_text())
    assert "post" in spec["paths"]["/checkout"]


def test_finding_fixture_validates() -> None:
    f = Finding.model_validate_json((FIX / "finding_ws001.json").read_text())
    assert f.level == EvidenceLevel.REPRODUCED
    assert f.rate.violations >= 2  # Reproduced means at least 2 bursts (PRD)


def test_report_fixture_exit_code() -> None:
    r = ScanReport.model_validate_json((FIX / "scan_report_bookshop.json").read_text())
    assert r.contract_version == CONTRACT_VERSION
    assert r.exit_code == 1


def test_http_request_bytes() -> None:
    req = HttpRequest(
        method="POST",
        path="/checkout",
        headers={"Authorization": "Bearer user-1"},
        json_body={"book_id": 7, "qty": 1},
    )
    raw = req.to_bytes("api:8000")
    head, _, body = raw.partition(b"\r\n\r\n")
    assert head.startswith(b"POST /checkout HTTP/1.1\r\nHost: api:8000\r\n")
    assert body == b'{"book_id":7,"qty":1}'
    assert f"Content-Length: {len(body)}".encode() in head


def test_finding_id_pattern() -> None:
    data = json.loads((FIX / "finding_ws001.json").read_text())
    data["id"] = "BUG-1"
    with pytest.raises(ValueError):
        Finding.model_validate(data)
