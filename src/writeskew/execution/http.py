"""HTTP/1.1 on raw sockets, for the burst engine (FR-13).

A client library would hide the byte the burst holds back, so this module talks to the socket
directly. Standard library only. Ported from spike/gate.py, with clear errors added.

Status 0 means "the connection closed without a valid HTTP response". A copy that sends
nothing at all before the deadline is a timeout error, not a status: a hung server is not a
measurement.
"""

from __future__ import annotations

import selectors
import socket
import time
from collections.abc import Sequence


class BurstError(RuntimeError):
    """The burst could not be sent or read. The message says which copy and why."""


class BurstTimeout(BurstError):
    """Some copies got no response before the deadline."""


def connect(addr: tuple[str, int], timeout: float = 10.0) -> socket.socket:
    """Open one TCP connection with Nagle off, so a 1-byte send leaves at once."""
    host, port = addr
    try:
        s = socket.create_connection(addr, timeout=timeout)
    except OSError as exc:
        raise BurstError(f"could not connect to {host}:{port} within {timeout:g} s: {exc}") from exc
    s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    return s


def read_status(raw: bytes) -> int:
    """Status code from the first response line, or 0 if there is no valid one."""
    parts = raw.split(b"\r\n", 1)[0].split(b" ")
    if len(parts) < 2 or not parts[0].startswith(b"HTTP/") or not parts[1].isdigit():
        return 0
    return int(parts[1])


def read_all(socks: Sequence[socket.socket], timeout: float) -> list[int]:
    """Read every socket until the server closes it; one status per socket, in order.

    Closes every socket. Raises BurstTimeout if, at the deadline, a socket has sent no
    status line. A socket that answered but stayed open keeps its status.
    """
    sel = selectors.DefaultSelector()
    bufs = [bytearray() for _ in socks]
    for i, s in enumerate(socks):
        s.setblocking(False)
        sel.register(s, selectors.EVENT_READ, i)
    deadline = time.monotonic() + timeout
    try:
        while sel.get_map() and (left := deadline - time.monotonic()) > 0:
            for key, _ in sel.select(timeout=left):
                i = key.data
                try:
                    data = socks[i].recv(65536)
                except BlockingIOError:
                    continue
                except OSError:
                    data = b""
                if data:
                    bufs[i] += data
                else:
                    sel.unregister(socks[i])
        still_open = [key.data for key in sel.get_map().values()]
        silent = [i for i in still_open if read_status(bytes(bufs[i])) == 0]
    finally:
        sel.close()
        for s in socks:
            s.close()
    if silent:
        which = ", ".join(str(i + 1) for i in sorted(silent))
        label = "copy" if len(silent) == 1 else "copies"
        raise BurstTimeout(
            f"no response from {len(silent)} of {len(socks)} copies within {timeout:g} s "
            f"({label} {which})"
        )
    return [read_status(bytes(b)) for b in bufs]


def read_one_response(s: socket.socket) -> int:
    """Read exactly one keep-alive response (headers plus Content-Length body)."""
    buf = bytearray()
    while b"\r\n\r\n" not in buf:
        chunk = s.recv(65536)
        if not chunk:
            raise BurstError("connection closed before a full response arrived")
        buf += chunk
    head, _, rest = bytes(buf).partition(b"\r\n\r\n")
    length = 0
    for line in head.split(b"\r\n")[1:]:
        name, _, value = line.partition(b":")
        if name.strip().lower() == b"content-length":
            length = int(value.strip())
    body = bytearray(rest)
    while len(body) < length:
        chunk = s.recv(65536)
        if not chunk:
            raise BurstError("connection closed before a full response arrived")
        body += chunk
    return read_status(head)
