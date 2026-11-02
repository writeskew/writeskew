"""The synchronized burst (writeskew.execution.burst), against a local asyncio server."""

from __future__ import annotations

import pytest

from writeskew.core.models import HttpRequest
from writeskew.execution.burst import BurstResult, burst, warm_up
from writeskew.execution.http import BurstError, BurstTimeout


def checkout(user: int) -> HttpRequest:
    return HttpRequest(
        method="POST",
        path="/checkout",
        headers={"Authorization": f"Bearer user-{user}"},
        json_body={"book_id": 7, "qty": 1},
    )


def copies(n: int) -> list[HttpRequest]:
    return [checkout(u) for u in range(1, n + 1)]


def held_back_ms(stats: dict[str, list]) -> float:
    """Time from the last request starting to arrive to the first request completing."""
    return (min(stats["complete_ns"]) - max(stats["first_byte_ns"])) / 1e6


def test_burst_returns_one_status_per_copy_and_the_release_spread(http_server) -> None:
    res = burst(http_server.host_port, copies(5))
    assert isinstance(res, BurstResult)
    assert res.statuses == [201] * 5
    assert res.release_spread_us >= 0
    statuses, spread = res  # also unpacks as (statuses, release_spread_us)
    assert statuses == res.statuses and spread == res.release_spread_us


def test_every_copy_uses_its_own_pre_opened_connection(http_server) -> None:
    burst(http_server.host_port, copies(6))
    assert len(set(http_server.stats()["peers"])) == 6


def test_the_server_receives_the_exact_request_bytes(http_server) -> None:
    host, port = http_server.host_port
    burst(http_server.host_port, [checkout(3)])
    sent = checkout(3).to_bytes(f"{host}:{port}")
    assert [r.encode("latin-1") for r in http_server.stats()["requests"]] == [sent]


def test_no_request_completes_before_the_settle_wait_ends(http_server) -> None:
    burst(http_server.host_port, copies(10), settle_ms=200)
    assert held_back_ms(http_server.stats()) >= 150


def test_twenty_copies_complete_within_5_ms_of_each_other(http_server) -> None:
    """S1-C-01 acceptance: for N = 20 the spread between first and last completed body
    is under 5 ms (the spike's race window on the bookshop is about 3 ms)."""
    burst(http_server.host_port, copies(20))
    done = http_server.stats()["complete_ns"]
    assert len(done) == 20
    spread_ms = (max(done) - min(done)) / 1e6
    assert spread_ms < 5, f"bodies completed over {spread_ms:.2f} ms"


def test_a_request_without_a_body_is_also_held_back(http_server) -> None:
    health = HttpRequest(method="GET", path="/health")
    burst(http_server.host_port, [health, health], settle_ms=200)
    assert held_back_ms(http_server.stats()) >= 150


def test_burst_needs_at_least_one_copy(http_server) -> None:
    with pytest.raises(ValueError, match="at least one copy"):
        burst(http_server.host_port, [])


def test_connect_failure_names_the_copy_and_the_address(closed_port) -> None:
    host, port = closed_port
    with pytest.raises(BurstError, match=rf"copy 1 of 2: could not connect to {host}:{port}"):
        burst(closed_port, copies(2))


def test_a_server_that_never_answers_is_a_timeout_error(silent_server) -> None:
    with pytest.raises(BurstTimeout, match=r"no response from 2 of 2 copies within 0\.3 s"):
        burst(silent_server.host_port, copies(2), read_timeout=0.3)


def test_warm_up_sends_throwaway_bursts_of_the_given_copies(http_server) -> None:
    results = warm_up(http_server.host_port, copies(4), rounds=3)
    assert len(results) == 3
    assert all(r.statuses == [201] * 4 for r in results)
    assert len(http_server.stats()["requests"]) == 12


def test_warm_up_needs_at_least_one_round(http_server) -> None:
    with pytest.raises(ValueError, match="at least one round"):
        warm_up(http_server.host_port, copies(2), rounds=0)
