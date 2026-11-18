"""`writeskew doctor` checks (Lane B, FR-7, FR-8).

Verifies prerequisites before running scans:
  1. Docker daemon is reachable.
  2. Docker Compose v2 is present.
  3. App egress is blocked in the sandbox, with a positive control container on the
     default bridge proving the probe works (if the control fails, status is NOT_PROVEN).
  4. Server concurrency: measures real request overlap using trace start/end lines;
     FAIL when serial (max 1), WARN when max 2, PASS when max >= 3 (FR-8).
  5. Worker count (informational): reports uvicorn worker process count.
"""

from __future__ import annotations

import contextlib
import importlib.resources
import json
import re
import subprocess
import time
import uuid
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

from writeskew.core.config import Config
from writeskew.sandbox.compose import DockerSandbox

Runner = Callable[..., subprocess.CompletedProcess[str]]


class DoctorStatus(StrEnum):
    PASS = "PASS"
    FAIL = "FAIL"
    WARN = "WARN"
    NOT_PROVEN = "NOT_PROVEN"


class DoctorResult:
    """Result of a single doctor check.

    Unpacks as (name, status, detail) for backward compatibility, while also
    exposing `.sublines` for detailed probe outputs.
    """

    def __init__(
        self,
        name: str,
        status: DoctorStatus,
        detail: str,
        sublines: list[str] | tuple[str, ...] | None = None,
    ) -> None:
        self.name = name
        self.status = status
        self.detail = detail
        self.sublines: tuple[str, ...] = tuple(sublines or ())

    def __iter__(self):
        return iter((self.name, self.status, self.detail))

    def __len__(self) -> int:
        return 3

    def __getitem__(self, index: int) -> Any:
        return (self.name, self.status, self.detail)[index]

    def __repr__(self) -> str:
        return f"DoctorResult(name={self.name!r}, status={self.status!r}, detail={self.detail!r})"

    def __eq__(self, other: Any) -> bool:
        if isinstance(other, DoctorResult):
            return (self.name, self.status, self.detail, self.sublines) == (
                other.name,
                other.status,
                other.detail,
                other.sublines,
            )
        if isinstance(other, tuple) and len(other) == 3:
            return (self.name, self.status, self.detail) == other
        return False


@dataclass(frozen=True)
class RequestEvent:
    """One request boundary event recorded by the in-app hook (S3-B-03)."""

    request_id: str
    event_type: str  # "start" or "end"
    ts_ns: int
    pid: int = 0


@dataclass
class ConcurrencyResult:
    """Outcome of real request concurrency measurement."""

    max_overlap: int
    bursts: int
    route: str | None
    status: DoctorStatus
    message: str


def parse_request_events(lines: Iterable[str | dict[str, Any]] | str) -> list[RequestEvent]:
    """Parse trace lines into RequestEvent objects, ignoring events without request ID."""
    if isinstance(lines, str):
        lines = lines.splitlines()

    events: list[RequestEvent] = []
    for item in lines:
        if isinstance(item, str):
            item_str = item.strip()
            if not item_str:
                continue
            try:
                data = json.loads(item_str)
            except Exception:
                continue
        elif isinstance(item, dict):
            data = item
        else:
            continue

        req_id = data.get("request_id")
        if not req_id:
            continue

        stmt = data.get("statement", "")
        ev_type = data.get("event_type")
        if stmt == "-- request start" or ev_type == "start":
            ev_type = "start"
        elif stmt == "-- request end" or ev_type == "end":
            ev_type = "end"
        else:
            continue

        ts_ns = data.get("ts_ns")
        if ts_ns is None:
            continue

        events.append(
            RequestEvent(
                request_id=str(req_id),
                event_type=ev_type,
                ts_ns=int(ts_ns),
                pid=int(data.get("pid", 0)),
            )
        )
    return events


def max_in_progress(events: Sequence[RequestEvent | dict[str, Any]]) -> int:
    """Compute maximum concurrent requests in progress via sweep line (FR-8).

    Rules:
      - Ties: process ENDS before STARTS so consecutive requests do not overlap.
      - A start without an end counts as in progress until the last timestamp seen.
      - Ignore events without a request ID.
    """
    parsed: list[tuple[str, str, int]] = []
    for e in events:
        if isinstance(e, dict):
            req_id = e.get("request_id")
            stmt = e.get("statement", "")
            ev_type = e.get("event_type")
            ts = e.get("ts_ns")
            if not req_id or ts is None:
                continue
            if stmt == "-- request start" or ev_type == "start":
                parsed.append((str(req_id), "start", int(ts)))
            elif stmt == "-- request end" or ev_type == "end":
                parsed.append((str(req_id), "end", int(ts)))
        elif hasattr(e, "request_id") and hasattr(e, "event_type") and hasattr(e, "ts_ns"):
            if e.request_id and e.event_type in ("start", "end") and e.ts_ns is not None:
                parsed.append((str(e.request_id), str(e.event_type), int(e.ts_ns)))

    if not parsed:
        return 0

    last_ts = max(p[2] for p in parsed)

    req_starts: dict[str, list[int]] = {}
    req_ends: dict[str, list[int]] = {}
    for req_id, ev_type, ts in sorted(parsed, key=lambda x: x[2]):
        if ev_type == "start":
            req_starts.setdefault(req_id, []).append(ts)
        elif ev_type == "end":
            req_ends.setdefault(req_id, []).append(ts)

    intervals: list[tuple[int, int]] = []
    for req_id, starts in req_starts.items():
        ends = req_ends.get(req_id, [])
        for i, s_ts in enumerate(starts):
            if i < len(ends):
                intervals.append((s_ts, ends[i]))
            else:
                intervals.append((s_ts, last_ts))

    if not intervals:
        return 0

    # Sweep line: point is (timestamp, 0 if end else 1)
    points: list[tuple[int, int]] = []
    for s_ts, e_ts in intervals:
        points.append((s_ts, 1))  # start
        points.append((e_ts, 0))  # end

    points.sort(key=lambda x: (x[0], x[1]))

    current = 0
    max_active = 0
    for _ts, pt_type in points:
        if pt_type == 0:
            current -= 1
        else:
            current += 1
            if current > max_active:
                max_active = current

    return max_active


def verdict(max_n: int) -> tuple[DoctorStatus, str]:
    """Return doctor status and message based on maximum measured concurrency."""
    if max_n <= 0:
        return (DoctorStatus.NOT_PROVEN, "no concurrent requests measured")
    if max_n == 1:
        return (
            DoctorStatus.FAIL,
            "your server handled one request at a time; "
            "races that production would show are hidden",
        )
    if max_n == 2:
        return (
            DoctorStatus.WARN,
            "your server overlapped at most 2 requests; some races may be hidden",
        )
    return (DoctorStatus.PASS, f"requests overlap (up to {max_n} at the same time)")


def concurrency_scan_warning(result: ConcurrencyResult | DoctorResult | Any) -> str | None:
    """Return FR-8 scan warning text if concurrency is FAIL or WARN, else None."""
    status = getattr(result, "status", None)
    if status == DoctorStatus.FAIL:
        return (
            "your server handled one request at a time; races that production would show are hidden"
        )
    if status == DoctorStatus.WARN:
        return "your server overlapped at most 2 requests; some races may be hidden"
    return None


def _extract_json_object(text: str) -> tuple[dict[str, Any], str]:
    """Extract first single-line or multi-line JSON object from command output."""
    for line in text.splitlines():
        line_clean = line.strip()
        if line_clean.startswith("{") and line_clean.endswith("}"):
            try:
                data = json.loads(line_clean)
                if isinstance(data, dict):
                    return data, line_clean
            except json.JSONDecodeError:
                continue
    trimmed = text.strip()
    if trimmed.startswith("{") and trimmed.endswith("}"):
        try:
            data = json.loads(trimmed)
            if isinstance(data, dict):
                return data, trimmed
        except json.JSONDecodeError:
            pass
    return {}, ""


def check_docker(runner: Runner = subprocess.run) -> DoctorResult:
    """Check that the Docker daemon is running and reachable."""
    try:
        proc = runner(
            ["docker", "info"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15.0,
        )
        if proc.returncode == 0:
            return DoctorResult("docker", DoctorStatus.PASS, "Docker daemon reachable")
        err = (proc.stderr or proc.stdout or "").strip()
        return DoctorResult(
            "docker",
            DoctorStatus.FAIL,
            f"Docker daemon not reachable: {err}" if err else "Docker daemon not reachable",
        )
    except Exception as exc:
        return DoctorResult("docker", DoctorStatus.FAIL, f"Docker daemon not reachable: {exc}")


def check_compose(runner: Runner = subprocess.run) -> DoctorResult:
    """Check that Docker Compose v2 is installed."""
    try:
        proc = runner(
            ["docker", "compose", "version", "--short"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15.0,
        )
        output = proc.stdout.strip()
        if proc.returncode != 0 or not output:
            proc = runner(
                ["docker", "compose", "version"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=15.0,
            )
            output = proc.stdout.strip()

        if proc.returncode != 0:
            return DoctorResult("compose", DoctorStatus.FAIL, "Docker Compose v2 missing")

        match = re.search(r"v?(\d+)\.(\d+)(?:\.(\d+))?", output)
        if not match:
            return DoctorResult("compose", DoctorStatus.FAIL, "Docker Compose v2 missing")

        major = int(match.group(1))
        version_str = match.group(0).lstrip("v")
        if major >= 2:
            return DoctorResult("compose", DoctorStatus.PASS, f"Docker Compose v2 ({version_str})")
        return DoctorResult(
            "compose",
            DoctorStatus.FAIL,
            f"Docker Compose v2 required, found {version_str}",
        )
    except Exception:
        return DoctorResult("compose", DoctorStatus.FAIL, "Docker Compose v2 missing")


WORKER_COUNT_SCRIPT = """
import os
n = 0
for p in os.listdir("/proc"):
    if p.isdigit():
        try:
            c = open(f"/proc/{p}/cmdline", "rb").read()
        except OSError:
            continue
        n += b"multiprocessing.spawn" in c
print(n)
""".strip()


def check_workers(sandbox: DockerSandbox, runner: Runner = subprocess.run) -> DoctorResult:
    """Report uvicorn worker process count as an informational check (FR-8, S3-B-03)."""
    cmd = [
        *sandbox._base_compose_cmd(),
        "exec",
        "-T",
        sandbox.config.app.service,
        "python",
        "-c",
        WORKER_COUNT_SCRIPT,
    ]
    try:
        proc = runner(
            cmd,
            env=sandbox._compose_env(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20.0,
        )
        if proc.returncode == 0:
            for line in proc.stdout.splitlines():
                line_clean = line.strip()
                if line_clean.isdigit():
                    count = int(line_clean)
                    return DoctorResult(
                        "workers",
                        DoctorStatus.PASS,
                        f"info: app server runs {count} worker processes "
                        "(not used for the verdict)",
                    )
        return DoctorResult(
            "workers",
            DoctorStatus.PASS,
            "info: worker count unknown",
        )
    except Exception:
        return DoctorResult(
            "workers",
            DoctorStatus.PASS,
            "info: worker count unknown",
        )


def _load_probe_code() -> str:
    resource = importlib.resources.files("writeskew.sandbox").joinpath("egress_probe.py")
    return resource.read_text(encoding="utf-8")


def check_egress(
    sandbox: DockerSandbox,
    runner: Runner = subprocess.run,
    probe_code: str | None = None,
) -> DoctorResult:
    """Probe network egress from sandbox and test positive control on default bridge."""
    if probe_code is None:
        probe_code = _load_probe_code()

    # 1. Egress from inside sandbox network using app image
    sandbox_cmd = [
        *sandbox._base_compose_cmd(),
        "run",
        "--rm",
        "--no-deps",
        "-T",
        "--entrypoint",
        "python",
        sandbox.config.app.service,
        "-",
    ]
    try:
        sandbox_proc = runner(
            sandbox_cmd,
            input=probe_code,
            env=sandbox._compose_env(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30.0,
        )
        sandbox_data, sandbox_raw = _extract_json_object(sandbox_proc.stdout)
    except Exception as exc:
        return DoctorResult(
            "egress",
            DoctorStatus.FAIL,
            f"egress probe failed to run in sandbox: {exc}",
        )

    if not sandbox_raw and sandbox_proc.returncode != 0:
        err = (sandbox_proc.stderr or sandbox_proc.stdout or "").strip()
        return DoctorResult(
            "egress",
            DoctorStatus.FAIL,
            f"egress probe failed to run in sandbox: {err}",
        )

    # 2. Find image ID for positive control container
    image_id = ""
    try:
        img_cmd = [*sandbox._base_compose_cmd(), "images", "-q", sandbox.config.app.service]
        img_proc = runner(
            img_cmd,
            env=sandbox._compose_env(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15.0,
        )
        for line in (img_proc.stdout or "").splitlines():
            line_clean = line.strip()
            if line_clean:
                image_id = line_clean
                break

        if not image_id:
            ps_cmd = [*sandbox._base_compose_cmd(), "ps", "-q", sandbox.config.app.service]
            ps_proc = runner(
                ps_cmd,
                env=sandbox._compose_env(),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=15.0,
            )
            cid = ps_proc.stdout.strip().splitlines()[0] if ps_proc.stdout.strip() else ""
            if cid:
                insp_proc = runner(
                    ["docker", "inspect", "--format", "{{.Image}}", cid],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=15.0,
                )
                image_id = insp_proc.stdout.strip()
    except Exception:
        image_id = ""

    # 3. Negative/positive control on default bridge network
    control_data: dict[str, Any] = {}
    control_raw = ""
    if image_id:
        ctrl_cmd = [
            "docker",
            "run",
            "--rm",
            "-i",
            "--network",
            "bridge",
            "--entrypoint",
            "python",
            image_id,
            "-",
        ]
        try:
            ctrl_proc = runner(
                ctrl_cmd,
                input=probe_code,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=20.0,
            )
            control_data, control_raw = _extract_json_object(ctrl_proc.stdout)
        except Exception:
            pass

    sublines = []
    if sandbox_raw:
        sublines.append(f"        sandbox  {sandbox_raw}")
    if control_raw:
        sublines.append(f"        control  {control_raw}")

    sandbox_reached = sandbox_data.get("reached", [])
    control_reached = control_data.get("reached", [])

    if sandbox_reached:
        return DoctorResult(
            "egress",
            DoctorStatus.FAIL,
            f"egress NOT blocked from the sandbox: {sandbox_raw}",
            sublines=sublines,
        )

    if control_reached:
        return DoctorResult(
            "egress",
            DoctorStatus.PASS,
            (
                "egress blocked: the sandbox got out 0 ways; "
                "the control container got out (proof the probe works)"
            ),
            sublines=sublines,
        )

    return DoctorResult(
        "egress",
        DoctorStatus.NOT_PROVEN,
        (
            "egress looks blocked, but the control container could not get out either: "
            "host has no internet, block not proven"
        ),
        sublines=sublines,
    )


# Stdlib probe scripts executed inside the driver container
DRIVER_SINGLE_PROBE_SCRIPT = """
import json
import socket
import sys

def probe():
    raw_in = sys.stdin.read()
    data = json.loads(raw_in)
    host, port_str = data.get("target", "api:8000").split(":")
    port = int(port_str)
    method = data.get("method", "GET")
    path = data["path"]
    headers = data.get("headers", {})

    h_lines = [f"{method} {path} HTTP/1.1", f"Host: {host}:{port}"]
    for k, v in headers.items():
        h_lines.append(f"{k}: {v}")
    h_lines.append("Content-Length: 0")
    h_lines.append("Connection: close")
    crlf = chr(13) + chr(10)
    req_bytes = (crlf.join(h_lines) + crlf + crlf).encode("utf-8")

    s = socket.create_connection((host, port), timeout=5)
    s.sendall(req_bytes)
    resp = b""
    while True:
        try:
            chunk = s.recv(4096)
            if not chunk:
                break
            resp += chunk
        except Exception:
            break
    s.close()

    status = 0
    if b" " in resp:
        parts = resp.split(b" ", 2)
        if len(parts) >= 2 and parts[1].isdigit():
            status = int(parts[1])
    print(json.dumps({"status": status}))

if __name__ == "__main__":
    probe()
""".strip()

DRIVER_BURST_SCRIPT = """
import json
import selectors
import socket
import sys
import time

def run():
    raw_in = sys.stdin.read()
    data = json.loads(raw_in)
    host, port_str = data.get("target", "api:8000").split(":")
    port = int(port_str)
    settle_ms = data.get("settle_ms", 100)
    requests = data["requests"]

    payloads = []
    for req in requests:
        method = req["method"]
        path = req["path"]
        raw_b = req.get("body", "")
        body = raw_b.encode("utf-8") if isinstance(raw_b, str) else raw_b
        headers = req.get("headers", {})
        h_lines = [f"{method} {path} HTTP/1.1", f"Host: {host}:{port}"]
        for k, v in headers.items():
            h_lines.append(f"{k}: {v}")
        h_lines.append(f"Content-Length: {len(body)}")
        h_lines.append("Connection: close")
        crlf = chr(13) + chr(10)
        head = crlf.join(h_lines) + crlf + crlf
        payloads.append(head.encode("utf-8") + body)

    socks = []
    for _ in payloads:
        s = socket.create_connection((host, port), timeout=10)
        s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        socks.append(s)

    for s, p in zip(socks, payloads):
        s.sendall(p[:-1])

    time.sleep(settle_ms / 1000.0)

    last = [p[-1:] for p in payloads]
    for s, b in zip(socks, last):
        s.send(b)

    sel = selectors.DefaultSelector()
    bufs = {}
    for i, s in enumerate(socks):
        s.setblocking(False)
        sel.register(s, selectors.EVENT_READ, i)
        bufs[i] = bytearray()

    open_count = len(socks)
    deadline = time.monotonic() + 10.0
    while open_count and time.monotonic() < deadline:
        for key, _ in sel.select(timeout=max(0.0, deadline - time.monotonic())):
            s, i = key.fileobj, key.data
            try:
                chunk = s.recv(65536)
            except Exception:
                chunk = b""
            if chunk:
                bufs[i] += chunk
            else:
                sel.unregister(s)
                s.close()
                open_count -= 1

    for s in socks:
        try:
            s.close()
        except Exception:
            pass

    statuses = []
    for i in range(len(requests)):
        buf = bytes(bufs.get(i, b""))
        status = 0
        if b" " in buf:
            parts = buf.split(b" ", 2)
            if len(parts) >= 2 and parts[1].isdigit():
                status = int(parts[1])
        statuses.append(status)

    print(json.dumps({"statuses": statuses}))

if __name__ == "__main__":
    run()
""".strip()


def find_candidate_routes(openapi_spec: dict[str, Any]) -> list[str]:
    """Pick up to 5 candidate GET routes from OpenAPI spec.

    Prefers GET routes without required parameters, else routes with resolvable path parameters.
    Never chooses non-GET routes.
    """
    paths = openapi_spec.get("paths", {})
    cat1_routes: list[str] = []
    cat2_routes: list[str] = []

    for path_template, path_item in paths.items():
        if not isinstance(path_item, dict) or "get" not in path_item:
            continue
        get_op = path_item["get"]
        if not isinstance(get_op, dict):
            continue

        params = list(path_item.get("parameters", [])) + list(get_op.get("parameters", []))

        has_required_non_path = False
        path_params: list[str] = []
        for p in params:
            if not isinstance(p, dict):
                continue
            p_in = p.get("in")
            p_req = p.get("required", False)
            if p_in == "path":
                path_params.append(p.get("name", ""))
            elif p_req:
                has_required_non_path = True
                break

        if has_required_non_path:
            continue

        if "{" not in path_template:
            cat1_routes.append(path_template)
            continue

        resolved = path_template
        can_fill = True
        for p_name in path_params:
            p_obj = next((p for p in params if isinstance(p, dict) and p.get("name") == p_name), {})
            schema = p_obj.get("schema", {}) if isinstance(p_obj, dict) else {}
            val = None
            if "example" in p_obj:
                val = p_obj["example"]
            elif "example" in schema:
                val = schema["example"]
            elif "default" in schema:
                val = schema["default"]
            elif schema.get("enum"):
                val = schema["enum"][0]
            elif (
                p_name.lower() in ("id", "pk")
                or p_name.lower().endswith("_id")
                or schema.get("type") in ("integer", "number")
            ):
                val = "1"
            else:
                try:
                    from writeskew.core.models import Route
                    from writeskew.discovery.inputs import build_path_params

                    filled = build_path_params(Route(path=path_template, method="GET"))
                    if p_name in filled:
                        val = filled[p_name]
                except Exception:
                    pass

            if val is None:
                can_fill = False
                break
            resolved = resolved.replace(f"{{{p_name}}}", str(val))

        if can_fill and "{" not in resolved:
            cat2_routes.append(resolved)
            # Also try alternative seed IDs (e.g. bookshop uses 3, 7, 11)
            if len(path_params) == 1 and val == "1":
                for alt_id in ("3", "7", "2"):
                    alt_res = path_template.replace(f"{{{path_params[0]}}}", alt_id)
                    if alt_res not in cat2_routes:
                        cat2_routes.append(alt_res)

    return (cat1_routes + cat2_routes)[:5]


def _get_trace_offsets(trace_dir: Path | None) -> dict[Path, int]:
    offsets: dict[Path, int] = {}
    if trace_dir is not None and trace_dir.exists():
        for f in trace_dir.glob("*.jsonl"):
            try:
                offsets[f] = f.stat().st_size
            except OSError:
                offsets[f] = 0
    return offsets


def _read_new_trace_lines(trace_dir: Path | None, offsets: dict[Path, int]) -> list[str]:
    lines: list[str] = []
    if trace_dir is not None and trace_dir.exists():
        for f in trace_dir.glob("*.jsonl"):
            start = offsets.get(f, 0)
            try:
                with open(f, encoding="utf-8", errors="replace") as fp:
                    fp.seek(start)
                    for line in fp:
                        clean = line.strip()
                        if clean:
                            lines.append(clean)
            except OSError:
                pass
    return lines


def _probe_candidate(
    sandbox: DockerSandbox,
    candidate_path: str,
    runner: Runner,
) -> bool:
    """Send a single probe request from driver to candidate_path.

    Returns True only if response is 2xx AND trace shows >= 1 non-'other' SQL event.
    """
    req_id = f"doctor-probe-{uuid.uuid4().hex[:8]}"
    offsets = _get_trace_offsets(sandbox.trace_dir)

    payload = json.dumps(
        {
            "target": "api:8000",
            "method": "GET",
            "path": candidate_path,
            "headers": {"X-Writeskew-Request": req_id},
        }
    )
    cmd = [
        *sandbox._base_compose_cmd(),
        "exec",
        "-T",
        "driver",
        "python",
        "-c",
        DRIVER_SINGLE_PROBE_SCRIPT,
    ]
    try:
        proc = runner(
            cmd,
            input=payload,
            env=sandbox._compose_env(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10.0,
        )
        if proc.returncode != 0:
            return False
        res_data, _ = _extract_json_object(proc.stdout)
        status = res_data.get("status", 0)
        if not (200 <= status < 300):
            return False
    except Exception:
        return False

    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline:
        lines = _read_new_trace_lines(sandbox.trace_dir, offsets)
        for line in lines:
            try:
                data = json.loads(line)
                if data.get("request_id") == req_id:
                    kind = data.get("kind")
                    if kind in ("select", "insert", "update", "delete"):
                        return True
            except Exception:
                continue
        time.sleep(0.05)
    return False


def measure_concurrency(
    sandbox: DockerSandbox,
    runner: Runner = subprocess.run,
    route: str | None = None,
) -> ConcurrencyResult:
    """Measure real server request concurrency via trace request start/end lines (FR-8)."""
    target_route = route
    if target_route is not None:
        if target_route.startswith("GET "):
            target_route = target_route[4:].strip()
    else:
        fetch_script = (
            "import urllib.request\n"
            "resp = urllib.request.urlopen('http://api:8000/openapi.json', timeout=10)\n"
            "print(resp.read().decode('utf-8'))\n"
        )
        cmd = [
            *sandbox._base_compose_cmd(),
            "exec",
            "-T",
            "driver",
            "python",
            "-c",
            fetch_script,
        ]
        try:
            proc = runner(
                cmd,
                env=sandbox._compose_env(),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=15.0,
            )
            if proc.returncode != 0:
                return ConcurrencyResult(
                    max_overlap=0,
                    bursts=0,
                    route=None,
                    status=DoctorStatus.NOT_PROVEN,
                    message="could not fetch /openapi.json from driver",
                )
            spec_data, _ = _extract_json_object(proc.stdout)
            if not spec_data:
                return ConcurrencyResult(
                    max_overlap=0,
                    bursts=0,
                    route=None,
                    status=DoctorStatus.NOT_PROVEN,
                    message="/openapi.json is not valid JSON",
                )
        except Exception as exc:
            return ConcurrencyResult(
                max_overlap=0,
                bursts=0,
                route=None,
                status=DoctorStatus.NOT_PROVEN,
                message=f"error fetching /openapi.json: {exc}",
            )

        candidates = find_candidate_routes(spec_data)
        if not candidates:
            return ConcurrencyResult(
                max_overlap=0,
                bursts=0,
                route=None,
                status=DoctorStatus.NOT_PROVEN,
                message="no candidate GET routes found in OpenAPI spec",
            )

        for c in candidates:
            if _probe_candidate(sandbox, c, runner):
                target_route = c
                break

        if target_route is None:
            return ConcurrencyResult(
                max_overlap=0,
                bursts=0,
                route=None,
                status=DoctorStatus.NOT_PROVEN,
                message=(
                    "no candidate GET route returned 2xx and touched database "
                    f"({len(candidates)} checked)"
                ),
            )

    max_overlap = 0
    bursts_used = 0

    for b in range(1, 7):
        bursts_used = b
        req_ids = [f"doctor-burst-b{b}-c{c}" for c in range(4)]
        offsets = _get_trace_offsets(sandbox.trace_dir)

        payload = json.dumps(
            {
                "target": "api:8000",
                "settle_ms": 100,
                "requests": [
                    {
                        "method": "GET",
                        "path": target_route,
                        "headers": {"X-Writeskew-Request": rid},
                    }
                    for rid in req_ids
                ],
            }
        )

        burst_cmd = [
            *sandbox._base_compose_cmd(),
            "exec",
            "-T",
            "driver",
            "python",
            "-c",
            DRIVER_BURST_SCRIPT,
        ]
        try:
            b_proc = runner(
                burst_cmd,
                input=payload,
                env=sandbox._compose_env(),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=15.0,
            )
            if b_proc.returncode != 0:
                return ConcurrencyResult(
                    max_overlap=max_overlap,
                    bursts=bursts_used,
                    route=target_route,
                    status=DoctorStatus.NOT_PROVEN,
                    message=f"burst {b} execution failed inside driver container",
                )
        except Exception as exc:
            return ConcurrencyResult(
                max_overlap=max_overlap,
                bursts=bursts_used,
                route=target_route,
                status=DoctorStatus.NOT_PROVEN,
                message=f"burst {b} error: {exc}",
            )

        deadline = time.monotonic() + 3.0
        burst_lines: list[str] = []
        end_count = 0
        while time.monotonic() < deadline:
            burst_lines = _read_new_trace_lines(sandbox.trace_dir, offsets)
            ended = set()
            for line in burst_lines:
                try:
                    data = json.loads(line)
                    if (
                        data.get("request_id") in req_ids
                        and data.get("statement") == "-- request end"
                    ):
                        ended.add(data.get("request_id"))
                except Exception:
                    continue
            end_count = len(ended)
            if end_count >= 4:
                break
            time.sleep(0.05)

        if end_count < 4:
            return ConcurrencyResult(
                max_overlap=max_overlap,
                bursts=bursts_used,
                route=target_route,
                status=DoctorStatus.NOT_PROVEN,
                message=(
                    f"timed out waiting for 4 request end lines in burst {b} (got {end_count}/4)"
                ),
            )

        events = parse_request_events(burst_lines)
        overlap = max_in_progress([e for e in events if e.request_id in req_ids])
        if overlap > max_overlap:
            max_overlap = overlap

        if max_overlap >= 3:
            break

    status, message = verdict(max_overlap)
    return ConcurrencyResult(
        max_overlap=max_overlap,
        bursts=bursts_used,
        route=target_route,
        status=status,
        message=message,
    )


def check_concurrency(
    sandbox: DockerSandbox,
    runner: Runner = subprocess.run,
    route: str | None = None,
) -> DoctorResult:
    """Measure server request concurrency (Lane B, FR-8)."""
    res = measure_concurrency(sandbox, runner=runner, route=route)
    if res.status == DoctorStatus.PASS:
        b_str = f"{res.bursts} burst" if res.bursts == 1 else f"{res.bursts} bursts"
        detail = f"{res.message} [{res.max_overlap}/4 across {b_str} on {res.route}]"
    elif res.status in (DoctorStatus.FAIL, DoctorStatus.WARN):
        b_str = f"{res.bursts} burst" if res.bursts == 1 else f"{res.bursts} bursts"
        detail = f"{res.message} (max overlap {res.max_overlap}/4 across {b_str} on {res.route})"
    else:
        detail = res.message
    return DoctorResult("concurrency", res.status, detail)


def run_doctor(
    app_dir: str | Path | None = None,
    config: Config | None = None,
    *,
    sandbox: DockerSandbox | None = None,
    override_file: Path | None = None,
    runner: Runner = subprocess.run,
    concurrency_route: str | None = None,
) -> list[DoctorResult]:
    """Execute all writeskew doctor checks in order."""
    results: list[DoctorResult] = []

    # 1. Docker daemon
    d_res = check_docker(runner=runner)
    results.append(d_res)
    if d_res.status != DoctorStatus.PASS:
        return results

    # 2. Docker Compose v2
    c_res = check_compose(runner=runner)
    results.append(c_res)
    if c_res.status != DoctorStatus.PASS:
        return results

    # 3. Prepare sandbox
    sb = sandbox
    if sb is None:
        target_dir = Path(app_dir).resolve() if app_dir is not None else Path(".").resolve()
        try:
            sb = DockerSandbox(target_dir, config=config, override_file=override_file)
        except Exception as exc:
            results.append(DoctorResult("sandbox", DoctorStatus.FAIL, f"Sandbox init error: {exc}"))
            return results

    # Check if app container is already running
    already_running = False
    try:
        ps_cmd = [*sb._base_compose_cmd(), "ps", "--services", "--filter", "status=running"]
        ps_proc = runner(
            ps_cmd,
            env=sb._compose_env(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15.0,
        )
        if ps_proc.returncode == 0 and sb.config.app.service in ps_proc.stdout.split():
            already_running = True
    except Exception:
        already_running = False

    try:
        if not already_running:
            sb.up()

        # 4. Egress check
        egress_res = check_egress(sb, runner=runner)
        results.append(egress_res)

        # 5. Concurrency check (FR-8)
        concurrency_res = check_concurrency(sb, runner=runner, route=concurrency_route)
        results.append(concurrency_res)

        # 6. Workers check (informational)
        workers_res = check_workers(sb, runner=runner)
        results.append(workers_res)
    except Exception as exc:
        results.append(DoctorResult("sandbox", DoctorStatus.FAIL, f"Sandbox error: {exc}"))
    finally:
        if not already_running and sb is not None:
            with contextlib.suppress(Exception):
                sb.down()

    return results


__all__ = [
    "ConcurrencyResult",
    "DoctorResult",
    "DoctorStatus",
    "RequestEvent",
    "check_compose",
    "check_concurrency",
    "check_docker",
    "check_egress",
    "check_workers",
    "concurrency_scan_warning",
    "find_candidate_routes",
    "max_in_progress",
    "measure_concurrency",
    "parse_request_events",
    "run_doctor",
    "verdict",
]
