"""Record a real terminal session as an asciicast v2 file (S5-E-01).

    uv run python design/demo/record/record.py out.cast --cwd <app> \
        --typed "writeskew scan ." -- writeskew scan .

Runs the command in a pseudo-terminal and writes every chunk of output with the time it
arrived, in the asciinema format (https://docs.asciinema.org/manual/asciicast/v2/). Only the
output is recorded. The typed command line is added by the renderer, as `vhs` does, and is
marked as typed in the cast header.
"""

from __future__ import annotations

import argparse
import json
import os
import pty
import select
import subprocess
import sys
import time
from pathlib import Path


def record(command: list[str], cwd: Path, cols: int, rows: int) -> tuple[list[list], int, float]:
    master, slave = pty.openpty()
    env = {**os.environ, "COLUMNS": str(cols), "LINES": str(rows), "TERM": "xterm-256color"}
    start = time.monotonic()
    proc = subprocess.Popen(command, cwd=cwd, stdin=slave, stdout=slave, stderr=slave, env=env)
    os.close(slave)
    events: list[list] = []
    while True:
        ready, _, _ = select.select([master], [], [], 0.1)
        if ready:
            try:
                data = os.read(master, 4096)
            except OSError:
                break
            if not data:
                break
            text = data.decode("utf-8", "replace")
            events.append([round(time.monotonic() - start, 4), "o", text])
        elif proc.poll() is not None:
            break
    code = proc.wait()
    os.close(master)
    return events, code, round(time.monotonic() - start, 3)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--cwd", type=Path, default=Path("."))
    parser.add_argument("--cols", type=int, default=100)
    parser.add_argument("--rows", type=int, default=28)
    parser.add_argument("--typed", help="the command line to show as typed (default: the command)")
    argv = sys.argv[1:]
    if "--" not in argv:
        parser.error("put the command after --")
    cut = argv.index("--")
    args = parser.parse_args(argv[:cut])
    command = argv[cut + 1 :]
    events, code, duration = record(command, args.cwd, args.cols, args.rows)
    header = {
        "version": 2,
        "width": args.cols,
        "height": args.rows,
        "timestamp": int(time.time()),
        "title": args.typed or " ".join(command),
        "env": {"TERM": "xterm-256color"},
        "writeskew": {"exit_code": code, "duration_s": duration, "typed": args.typed},
    }
    lines = [json.dumps(header)] + [json.dumps(e, ensure_ascii=False) for e in events]
    args.out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{args.out}: {len(events)} chunks, {duration} s, exit {code}")


if __name__ == "__main__":
    main()
