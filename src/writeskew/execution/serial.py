"""One at a time: each copy is sent only after the previous copy has its response (FR-12).

This is the baseline. N copies sent one after another leave the database in a state a
correct app can reach; the burst (burst.py) sends the same copies at once, and a difference
between the two states is the evidence (FR-16).

Standard library only. It uses the same raw-socket helpers as the burst, so both runs send
exactly the same bytes, and the same errors: status 0 means "closed without a valid HTTP
response", and a copy that gets no answer before the deadline raises BurstTimeout.
"""

from __future__ import annotations

from collections.abc import Sequence

from writeskew.core.models import HttpRequest

from .http import BurstError, BurstTimeout, connect, read_all


def serial(
    host_port: tuple[str, int],
    copies: Sequence[HttpRequest],
    *,
    connect_timeout: float = 10.0,
    read_timeout: float = 15.0,
) -> list[int]:
    """Send the copies one after another. Returns one status per copy, in copy order."""
    if not copies:
        raise ValueError("serial needs at least one copy")
    host, port = host_port
    n = len(copies)
    return [
        _send_and_wait(
            host_port,
            copy.to_bytes(f"{host}:{port}"),
            f"copy {i + 1} of {n}",
            connect_timeout,
            read_timeout,
        )
        for i, copy in enumerate(copies)
    ]


def _send_and_wait(
    host_port: tuple[str, int],
    payload: bytes,
    which: str,
    connect_timeout: float,
    read_timeout: float,
) -> int:
    try:
        s = connect(host_port, connect_timeout)
    except BurstError as exc:
        raise BurstError(f"{which}: {exc}") from exc
    try:
        s.sendall(payload)
        return read_all([s], read_timeout)[0]
    except BurstTimeout as exc:
        raise BurstTimeout(f"{which}: no response within {read_timeout:g} s") from exc
    except OSError as exc:
        raise BurstError(f"{which}: sending the request failed: {exc}") from exc
    finally:
        s.close()
