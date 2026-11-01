"""The synchronized burst: N copies of one request arrive at the same moment (FR-13).

1. Open one TCP connection per copy, before anything is sent.
2. On each, send the whole request except its last byte. The server parses the headers and
   waits for the rest.
3. Wait `settle_ms`, so every worker is parked at the same point.
4. Send the N last bytes in one tight loop. Release spread is typically 50-300 µs.

Standard library only. Ported from spike/gate.py (week 1).
"""

from __future__ import annotations

import socket
import time
from collections.abc import Sequence
from typing import NamedTuple

from writeskew.core.models import HttpRequest

from .http import BurstError, connect, read_all


class BurstResult(NamedTuple):
    statuses: list[int]  # one per copy, in order; 0 = closed without a valid response
    release_spread_us: float  # first to last released byte


def burst(
    host_port: tuple[str, int],
    copies: Sequence[HttpRequest],
    settle_ms: int = 100,
    *,
    connect_timeout: float = 10.0,
    read_timeout: float = 15.0,
) -> BurstResult:
    """Send all copies at once. Raises BurstError (or BurstTimeout) with the reason."""
    if not copies:
        raise ValueError("burst needs at least one copy")
    if settle_ms < 0:
        raise ValueError("settle_ms must be >= 0")
    host, port = host_port
    payloads = [c.to_bytes(f"{host}:{port}") for c in copies]
    n = len(payloads)
    socks: list[socket.socket] = []
    try:
        for i in range(n):
            try:
                socks.append(connect(host_port, connect_timeout))
            except BurstError as exc:
                raise BurstError(f"copy {i + 1} of {n}: {exc}") from exc
        for i, (s, p) in enumerate(zip(socks, payloads, strict=True)):
            _send(s, p[:-1], i, n)
        time.sleep(settle_ms / 1000)
        last = [p[-1:] for p in payloads]
        t0 = time.perf_counter_ns()
        for s, b in zip(socks, last, strict=True):  # the release: no other work in this loop
            s.send(b)
        t1 = time.perf_counter_ns()
        statuses = read_all(socks, read_timeout)
    finally:
        for s in socks:
            s.close()
    return BurstResult(statuses, (t1 - t0) / 1000)


def warm_up(
    host_port: tuple[str, int],
    copies: Sequence[HttpRequest],
    *,
    rounds: int = 3,
    settle_ms: int = 100,
    connect_timeout: float = 10.0,
    read_timeout: float = 15.0,
) -> list[BurstResult]:
    """Send `rounds` throwaway bursts so the app opens its per-worker resources first.

    Why: on a fresh app each server worker's database pool is empty. A burst request that has
    to open a new connection (TCP, auth, pre-ping) reads a few ms late, misses the race window,
    and the burst looks clean. On the bookshop, a cold N = 2 gate found the race in 7 of 10
    bursts; after 3 rounds of 20 copies it found it in 60 of 60 (spike/README.md, Finding 5).

    Pass at least as many copies as the largest burst you will measure. The warm-up changes
    the app's data: restore the sandbox before the measured runs.
    """
    if rounds < 1:
        raise ValueError("warm_up needs at least one round")
    return [
        burst(
            host_port,
            copies,
            settle_ms,
            connect_timeout=connect_timeout,
            read_timeout=read_timeout,
        )
        for _ in range(rounds)
    ]


def _send(s: socket.socket, data: bytes, i: int, n: int) -> None:
    try:
        s.sendall(data)
    except OSError as exc:
        raise BurstError(f"copy {i + 1} of {n}: sending the request failed: {exc}") from exc
