"""A local HTTP/1.1 server for the burst tests. Standard library only; runs as its own process.

    python tests/execution/local_server.py [--status 201] [--delay-ms 0] [--silent]

Prints "PORT <n>" once it listens on 127.0.0.1. For each request it records when the first
byte arrived and when the request was complete (headers plus Content-Length body), using
this process's perf_counter_ns. It runs in a separate process from the test on purpose: in
the same process the server thread competes with the burst for the GIL and stretches the
release loop, which would measure the test, not the burst.

Control paths (not recorded): GET /__stats returns the records as JSON; POST /__reset
clears them. A request to /status/<n> is answered with status n instead of --status.
With --delay-ms the server waits that long after a request is complete before it answers.
With --silent the server reads each request and never answers.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import time

RECORDS: dict[str, list] = {"first_byte_ns": [], "complete_ns": [], "requests": [], "peers": []}


def content_length(head: bytes) -> int:
    for line in head.split(b"\r\n")[1:]:
        name, _, value = line.partition(b":")
        if name.strip().lower() == b"content-length":
            return int(value.strip())
    return 0


def reply(writer: asyncio.StreamWriter, status: int, body: bytes) -> None:
    head = f"HTTP/1.1 {status} X\r\nContent-Length: {len(body)}\r\nConnection: close\r\n\r\n"
    writer.write(head.encode() + body)


def status_for(path: bytes, default: int) -> int:
    prefix = b"/status/"
    if path.startswith(prefix) and path[len(prefix) :].isdigit():
        return int(path[len(prefix) :])
    return default


async def handle(
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
    status: int,
    delay_ms: int,
    silent: bool,
) -> None:
    try:
        first = await reader.read(1)
        if not first:
            return
        t_first = time.perf_counter_ns()
        head = first + await reader.readuntil(b"\r\n\r\n")
        body = await reader.readexactly(content_length(head))
        t_done = time.perf_counter_ns()
        path = head.split(b" ", 2)[1]
        if path == b"/__stats":
            reply(writer, 200, json.dumps(RECORDS).encode())
        elif path == b"/__reset":
            for v in RECORDS.values():
                v.clear()
            reply(writer, 204, b"")
        else:
            RECORDS["first_byte_ns"].append(t_first)
            RECORDS["complete_ns"].append(t_done)
            RECORDS["requests"].append((head + body).decode("latin-1"))
            RECORDS["peers"].append(writer.get_extra_info("peername")[1])
            if silent:
                await asyncio.Event().wait()  # never answer; the test ends the process
            await asyncio.sleep(delay_ms / 1000)
            reply(writer, status_for(path, status), b"ok")
        await writer.drain()
    except (asyncio.IncompleteReadError, ConnectionError):
        return
    finally:
        writer.close()


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--status", type=int, default=201)
    ap.add_argument("--delay-ms", type=int, default=0)
    ap.add_argument("--silent", action="store_true")
    a = ap.parse_args()
    server = await asyncio.start_server(
        lambda r, w: handle(r, w, a.status, a.delay_ms, a.silent), "127.0.0.1", 0
    )
    print(f"PORT {server.sockets[0].getsockname()[1]}", flush=True)
    await server.serve_forever()


if __name__ == "__main__":
    asyncio.run(main())
