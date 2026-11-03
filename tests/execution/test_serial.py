"""One-at-a-time runs (writeskew.execution.serial), against a local asyncio server."""

from __future__ import annotations

import pytest

from writeskew.core.models import HttpRequest
from writeskew.execution.http import BurstError, BurstTimeout
from writeskew.execution.serial import serial


def answered_with(status: int) -> HttpRequest:
    """A request the local server answers with `status` (its /status/<n> path)."""
    return HttpRequest(method="POST", path=f"/status/{status}", json_body={"book_id": 7})


def test_serial_returns_one_status_per_copy_in_copy_order(http_server) -> None:
    copies = [answered_with(s) for s in (201, 409, 201, 422)]
    assert serial(http_server.host_port, copies) == [201, 409, 201, 422]


def test_each_copy_is_sent_only_after_the_previous_response(slow_server) -> None:
    """The server answers delay_ms after a request is complete. A serial run
    cannot start the next copy before that answer, so every gap is at least the delay."""
    serial(slow_server.host_port, [answered_with(201)] * 4)
    stats = slow_server.stats()
    gaps_ms = [
        (nxt - done) / 1e6
        for done, nxt in zip(stats["complete_ns"], stats["first_byte_ns"][1:], strict=False)
    ]
    assert len(gaps_ms) == 3
    assert min(gaps_ms) >= slow_server.delay_ms * 0.75, gaps_ms


def test_the_server_receives_every_copy_whole_and_in_order(http_server) -> None:
    host, port = http_server.host_port
    copies = [answered_with(201), answered_with(409)]
    serial(http_server.host_port, copies)
    sent = [c.to_bytes(f"{host}:{port}") for c in copies]
    assert [r.encode("latin-1") for r in http_server.stats()["requests"]] == sent


def test_a_refused_connection_names_the_copy(closed_port) -> None:
    with pytest.raises(BurstError, match=r"copy 1 of 2: could not connect"):
        serial(closed_port, [answered_with(201)] * 2, connect_timeout=1)


def test_a_copy_without_a_response_is_a_timeout_that_names_the_copy(silent_server) -> None:
    with pytest.raises(BurstTimeout, match=r"copy 1 of 3: no response within 0.3 s"):
        serial(silent_server.host_port, [answered_with(201)] * 3, read_timeout=0.3)


def test_serial_needs_at_least_one_copy(http_server) -> None:
    with pytest.raises(ValueError, match="at least one copy"):
        serial(http_server.host_port, [])
