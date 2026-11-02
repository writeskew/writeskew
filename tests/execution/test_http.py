"""Raw-socket helpers of the burst engine (writeskew.execution.http)."""

from __future__ import annotations

import socket

import pytest

from writeskew.execution.http import (
    BurstError,
    BurstTimeout,
    connect,
    read_all,
    read_one_response,
    read_status,
)

OK = b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok"
CONFLICT = b"HTTP/1.1 409 Conflict\r\nContent-Length: 0\r\n\r\n"


@pytest.mark.parametrize(
    ("raw", "status"),
    [
        (b"HTTP/1.1 201 Created\r\nContent-Length: 0\r\n\r\n", 201),
        (b"HTTP/1.0 503 Service Unavailable\r\n\r\n", 503),
    ],
)
def test_read_status_parses_the_status_line(raw: bytes, status: int) -> None:
    assert read_status(raw) == status


@pytest.mark.parametrize("raw", [b"", b"garbage\r\n", b"HTTP/1.1\r\n", b"HTTP/1.1 abc OK\r\n"])
def test_read_status_is_zero_without_a_valid_response(raw: bytes) -> None:
    assert read_status(raw) == 0


def test_read_all_returns_one_status_per_socket_in_order() -> None:
    (a1, b1), (a2, b2) = socket.socketpair(), socket.socketpair()
    b2.sendall(CONFLICT)  # the second answers first
    b2.close()
    b1.sendall(OK)
    b1.close()
    assert read_all([a1, a2], timeout=2) == [200, 409]


def test_read_all_is_zero_when_the_server_closes_without_answering() -> None:
    a, b = socket.socketpair()
    b.close()
    assert read_all([a], timeout=2) == [0]


def test_read_all_keeps_the_status_when_the_server_never_closes() -> None:
    a, b = socket.socketpair()
    b.sendall(OK)  # answered, but the connection stays open
    assert read_all([a], timeout=0.2) == [200]
    b.close()


def test_read_all_raises_a_clear_timeout_when_a_copy_never_answers() -> None:
    (a1, b1), (a2, b2) = socket.socketpair(), socket.socketpair()
    b1.sendall(OK)
    b1.close()
    expected = r"no response from 1 of 2 copies within 0\.2 s \(copy 2\)"
    with pytest.raises(BurstTimeout, match=expected):
        read_all([a1, a2], timeout=0.2)
    b2.close()


def test_read_one_response_reads_one_keep_alive_response_without_waiting_for_close() -> None:
    a, b = socket.socketpair()
    a.settimeout(2)
    b.sendall(OK)
    assert read_one_response(a) == 200
    a.close()
    b.close()


def test_connect_refused_is_a_burst_error_naming_the_address(closed_port: tuple[str, int]) -> None:
    host, port = closed_port
    with pytest.raises(BurstError, match=rf"could not connect to {host}:{port}"):
        connect(closed_port, timeout=1)


def test_connect_sets_no_delay(http_server) -> None:
    s = connect(http_server.host_port, timeout=1)
    try:
        assert s.getsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY) != 0
    finally:
        s.close()
