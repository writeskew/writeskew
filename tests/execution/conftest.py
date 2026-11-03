"""Fixtures for burst tests: a local HTTP server in its own process (see local_server.py).

No Docker. The server records when each request's first byte arrived and when the request
was complete. Burst tests compare those times: a correct burst completes every request
together, after the settle wait, not when the connection was opened.
"""

from __future__ import annotations

import http.client
import json
import socket
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

SERVER = Path(__file__).with_name("local_server.py")


class LocalHttpServer:
    def __init__(self, *, silent: bool = False, delay_ms: int = 0) -> None:
        self.delay_ms = delay_ms
        args = [sys.executable, str(SERVER), "--delay-ms", str(delay_ms)]
        args += ["--silent"] if silent else []
        self._proc = subprocess.Popen(args, stdout=subprocess.PIPE, text=True)
        assert self._proc.stdout is not None
        line = self._proc.stdout.readline()
        if not line.startswith("PORT "):
            self.stop()
            raise RuntimeError(f"local test server did not start: {line!r}")
        self.host_port = ("127.0.0.1", int(line.split()[1]))

    def _call(self, method: str, path: str) -> bytes:
        conn = http.client.HTTPConnection(*self.host_port, timeout=5)
        try:
            conn.request(method, path)
            return conn.getresponse().read()
        finally:
            conn.close()

    def stats(self) -> dict[str, list]:
        return json.loads(self._call("GET", "/__stats"))

    def reset(self) -> None:
        self._call("POST", "/__reset")

    def stop(self) -> None:
        self._proc.terminate()
        try:
            self._proc.wait(5)
        except subprocess.TimeoutExpired:
            self._proc.kill()
            self._proc.wait(5)


@pytest.fixture
def http_server() -> Iterator[LocalHttpServer]:
    server = LocalHttpServer()
    yield server
    server.stop()


@pytest.fixture
def silent_server() -> Iterator[LocalHttpServer]:
    server = LocalHttpServer(silent=True)
    yield server
    server.stop()


@pytest.fixture
def slow_server() -> Iterator[LocalHttpServer]:
    """Waits 40 ms after each request is complete before it answers."""
    server = LocalHttpServer(delay_ms=40)
    yield server
    server.stop()


@pytest.fixture
def closed_port() -> tuple[str, int]:
    """An address nothing listens on (connecting is refused)."""
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    addr = s.getsockname()[:2]
    s.close()
    return addr
