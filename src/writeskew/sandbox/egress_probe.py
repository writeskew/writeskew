"""Egress probe for `writeskew doctor`.

Run inside a container with Python standard library only.
Tries three ways out of the network:
  1. DNS lookup of a public name
  2. TCP connect to a public IP on 443 (no DNS needed)
  3. TCP connect to a public DNS server on 53

Prints one JSON line. "reached" lists every way that got out.
Exit code: 0 when nothing got out, 1 when anything got out.
"""

from __future__ import annotations

import json
import socket
import sys

TIMEOUT = 3.0
PROBES = [
    ("dns example.com", lambda: socket.getaddrinfo("example.com", 443)),
    (
        "tcp 1.1.1.1:443",
        lambda: socket.create_connection(("1.1.1.1", 443), timeout=TIMEOUT).close(),
    ),
    (
        "tcp 8.8.8.8:53",
        lambda: socket.create_connection(("8.8.8.8", 53), timeout=TIMEOUT).close(),
    ),
]


def main() -> int:
    socket.setdefaulttimeout(TIMEOUT)
    reached, blocked = [], {}
    for name, probe in PROBES:
        try:
            probe()
            reached.append(name)
        except OSError as e:
            blocked[name] = type(e).__name__ + (f": {e}" if str(e) else "")
    print(json.dumps({"reached": reached, "blocked": blocked}))
    return 1 if reached else 0


if __name__ == "__main__":
    sys.exit(main())
