"""Third-party service stub server for writeskew (FR-7, FR-16).

This module implements an in-memory HTTP/HTTPS stub server and control interface
for payment, email, and SMS providers during race condition and retry testing.

Architecture & Design:
1. What is stubbed:
   - Stripe: POST /v1/charges (200, charge object), POST /v1/payment_intents (200, payment_intent)
   - Razorpay: POST /v1/payments (200, captured payment)
   - SendGrid: POST /v3/mail/send (202, empty body ok)
   - Twilio: POST /2010-04-01/Accounts/*/Messages.json (201, queued message)
   - Any other route / method: 200 {}
   - Every request arriving on the main port is counted per service (derived from Host header).
   - Deterministic sequential IDs (e.g. ch_ws_000001), echoes amount/currency when present.
   - Fault-tolerant body parser: reads up to 1 MiB, drains excess without socket truncation.

2. Control Port & Token Security:
   - Port 9000 serves control endpoints: GET /__writeskew/calls and POST /__writeskew/reset.
   - Protected with constant-time token comparison (X-WS-Token header == WS_STUB_TOKEN).
   - On the main listener (port 443), /__writeskew/* paths are treated as unknown app paths
     (returning 200 {} and counted under 'other'), preventing app container leakage.

3. CA Design & TLS Trust:
   - Sandbox-only CA generated dynamically at container start (EC P-256, 2-day validity).
   - Name constraints: CRITICAL X.509 constraint restricted strictly to:
     DNS:api.stripe.com, api.razorpay.com, api.sendgrid.com, api.twilio.com.
   - CA private key and leaf private key remain in tmpfs within the stub container;
     they are NEVER written to disk or the shared volume.
   - The public CA bundle (system CA bundle + sandbox CA) is written to named volume
     'ws_stub_ca' and mounted read-only into the app container at /writeskew/stubs/ca/.
   - Environment variables (SSL_CERT_FILE, REQUESTS_CA_BUNDLE, HTTPX_CA_BUNDLE, CURL_CA_BUNDLE,
     NODE_EXTRA_CA_CERTS) configure standard HTTP client libraries to trust the sandbox CA.
   - 'docker compose down -v' cleans up the named volume and containers; no cert files
     ever touch the host repository workspace.

4. What is not covered:
   - Application-level certificate pinning (HPKP or hardcoded leaf hashes).
   - Non-standard client trust stores that bypass OS / environment variable CA bundles.

5. Consequences:
   - Eliminates all external internet network dependencies.
   - Exposes retry duplication races in check-then-charge workflows deterministically.
"""

from __future__ import annotations

import hmac
import http.server
import json
import re
import threading
import time
import urllib.parse
import urllib.request
from typing import Any

CANONICAL_SERVICES = ("stripe", "razorpay", "sendgrid", "twilio")

HOST_MAP = {
    "api.stripe.com": "stripe",
    "api.razorpay.com": "razorpay",
    "api.sendgrid.com": "sendgrid",
    "api.twilio.com": "twilio",
}

TWILIO_PATH_RE = re.compile(r"^/2010-04-01/Accounts/[^/]+/Messages(?:\.json)?$")


def service_from_host(host_header: str | None) -> str:
    """Extract canonical service name from Host header."""
    if not host_header:
        return "other"
    cleaned = host_header.strip().lower()
    # Strip port if present
    if ":" in cleaned:
        cleaned = cleaned.split(":", 1)[0]
    return HOST_MAP.get(cleaned, "other")


def _extract_amount_currency(body_bytes: bytes, default_currency: str = "usd") -> tuple[int, str]:
    """Safely extract amount and currency from JSON or form-encoded request body."""
    if not body_bytes:
        return 1000, default_currency
    text = body_bytes.decode("utf-8", errors="replace")
    # Try JSON
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            amt = data.get("amount")
            curr = data.get("currency")
            amt_val = int(amt) if amt is not None and str(amt).isdigit() else 1000
            curr_val = str(curr).lower() if curr else default_currency
            return amt_val, curr_val
    except Exception:
        pass
    # Try form-urlencoded
    try:
        parsed = urllib.parse.parse_qs(text)
        amt = parsed.get("amount", [None])[0]
        curr = parsed.get("currency", [None])[0]
        amt_val = int(amt) if amt is not None and str(amt).isdigit() else 1000
        curr_val = str(curr).lower() if curr else default_currency
        return amt_val, curr_val
    except Exception:
        pass
    return 1000, default_currency


class StubState:
    """Thread-safe store for stub call records and counters."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.counts: dict[str, int] = {
            "stripe": 0,
            "razorpay": 0,
            "sendgrid": 0,
            "twilio": 0,
            "other": 0,
        }
        self.calls: list[dict[str, Any]] = []
        self.seq: int = 0

    def record(
        self,
        service: str,
        method: str,
        path: str,
        content_length: int,
        idempotency_key: str | None,
    ) -> int:
        """Record a call, increment counters, and return the new sequence ID."""
        with self._lock:
            self.seq += 1
            seq = self.seq
            self.counts[service] = self.counts.get(service, 0) + 1
            entry: dict[str, Any] = {
                "seq": seq,
                "service": service,
                "method": method,
                "path": path,
                "time": round(time.time(), 3),
                "content_length": content_length,
                "idempotency_key": idempotency_key,
            }
            if len(self.calls) >= 1000:
                self.calls.pop(0)
            self.calls.append(entry)
            return seq

    def get_data(self) -> dict[str, Any]:
        """Return counts and recorded calls snapshot."""
        with self._lock:
            return {
                "counts": dict(self.counts),
                "calls": list(self.calls),
            }

    def reset(self) -> dict[str, Any]:
        """Reset sequence, counters, and call history."""
        with self._lock:
            self.seq = 0
            self.counts = {
                "stripe": 0,
                "razorpay": 0,
                "sendgrid": 0,
                "twilio": 0,
                "other": 0,
            }
            self.calls.clear()
            return {
                "status": "ok",
                "counts": dict(self.counts),
            }


class MainStubHandler(http.server.BaseHTTPRequestHandler):
    """Handler for main stub traffic (port 443)."""

    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        """Silence default stderr request logging."""

    def handle_request(self) -> None:
        service = service_from_host(self.headers.get("Host"))
        clean_path = urllib.parse.urlsplit(self.path).path

        # Drain request body up to 1 MiB (and discard any remaining bytes)
        content_length_hdr = self.headers.get("Content-Length")
        transfer_encoding = self.headers.get("Transfer-Encoding", "").lower()
        content_length = 0
        body = b""
        if content_length_hdr and content_length_hdr.isdigit():
            content_length = int(content_length_hdr)
            to_read = min(content_length, 1024 * 1024)
            body = self.rfile.read(to_read)
            remaining = content_length - len(body)
            while remaining > 0:
                chunk = self.rfile.read(min(remaining, 65536))
                if not chunk:
                    break
                remaining -= len(chunk)
        elif "chunked" in transfer_encoding:
            chunks: list[bytes] = []
            total_read = 0
            while True:
                line = self.rfile.readline(65537)
                chunk_len_str = line.split(b";")[0].strip()
                try:
                    chunk_len = int(chunk_len_str, 16)
                except ValueError:
                    break
                if chunk_len == 0:
                    self.rfile.readline(65537)
                    break
                part = self.rfile.read(chunk_len)
                self.rfile.readline(65537)
                if total_read < 1024 * 1024:
                    chunks.append(part)
                    total_read += len(part)
            body = b"".join(chunks)[: 1024 * 1024]
            content_length = total_read

        # Determine connection persistence (close by default to prevent keep-alive
        # desync on high-concurrency bursts unless client explicitly requested keep-alive).
        conn_header = self.headers.get("Connection", "").lower()
        if "keep-alive" in conn_header:
            self.close_connection = False
            resp_conn = "keep-alive"
        else:
            self.close_connection = True
            resp_conn = "close"

        idempotency_key = self.headers.get("Idempotency-Key")
        state: StubState = self.server.state
        seq = state.record(service, self.command, clean_path, content_length, idempotency_key)

        # Canned responses
        status_code = 200
        resp_data: dict[str, Any] = {}

        if self.command == "POST":
            if service == "stripe":
                if clean_path == "/v1/charges":
                    amt, curr = _extract_amount_currency(body, "usd")
                    status_code = 200
                    resp_data = {
                        "id": f"ch_ws_{seq:06d}",
                        "object": "charge",
                        "amount": amt,
                        "currency": curr,
                        "paid": True,
                        "status": "succeeded",
                    }
                elif clean_path == "/v1/payment_intents":
                    amt, curr = _extract_amount_currency(body, "usd")
                    status_code = 200
                    resp_data = {
                        "id": f"pi_ws_{seq:06d}",
                        "object": "payment_intent",
                        "amount": amt,
                        "currency": curr,
                        "status": "succeeded",
                    }
            elif service == "razorpay" and clean_path == "/v1/payments":
                amt, curr = _extract_amount_currency(body, "inr")
                status_code = 200
                resp_data = {
                    "id": f"pay_ws_{seq:06d}",
                    "entity": "payment",
                    "amount": amt,
                    "currency": curr,
                    "status": "captured",
                }
            elif service == "sendgrid" and clean_path == "/v3/mail/send":
                status_code = 202
                resp_data = {}
            elif service == "twilio" and TWILIO_PATH_RE.match(clean_path):
                status_code = 201
                resp_data = {
                    "sid": f"SM_ws_{seq:06d}",
                    "status": "queued",
                }

        payload = json.dumps(resp_data).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Connection", resp_conn)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(payload)

    do_GET = handle_request
    do_POST = handle_request
    do_PUT = handle_request
    do_DELETE = handle_request
    do_PATCH = handle_request
    do_HEAD = handle_request
    do_OPTIONS = handle_request


class ControlStubHandler(http.server.BaseHTTPRequestHandler):
    """Handler for private control endpoints (port 9000)."""

    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        """Silence default stderr request logging."""

    def _check_auth(self) -> bool:
        token = getattr(self.server, "token", "")
        provided = self.headers.get("X-WS-Token", "")
        if not provided or not token:
            return False
        return hmac.compare_digest(provided, token)

    def _send_json(self, status: int, data: dict[str, Any]) -> None:
        conn_header = self.headers.get("Connection", "").lower()
        if "keep-alive" in conn_header:
            self.close_connection = False
            resp_conn = "keep-alive"
        else:
            self.close_connection = True
            resp_conn = "close"

        payload = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Connection", resp_conn)
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self) -> None:
        clean_path = urllib.parse.urlsplit(self.path).path
        if clean_path == "/__writeskew/calls":
            if not self._check_auth():
                self._send_json(403, {"error": "unauthorized"})
                return
            state: StubState = self.server.state
            self._send_json(200, state.get_data())
        else:
            self._send_json(404, {"error": "not found"})

    def do_POST(self) -> None:
        clean_path = urllib.parse.urlsplit(self.path).path
        content_length_hdr = self.headers.get("Content-Length")
        if content_length_hdr and content_length_hdr.isdigit():
            content_length = int(content_length_hdr)
            to_read = min(content_length, 1024 * 1024)
            _ = self.rfile.read(to_read)
            remaining = content_length - to_read
            while remaining > 0:
                chunk = self.rfile.read(min(remaining, 65536))
                if not chunk:
                    break
                remaining -= len(chunk)

        if clean_path == "/__writeskew/reset":
            if not self._check_auth():
                self._send_json(403, {"error": "unauthorized"})
                return
            state: StubState = self.server.state
            self._send_json(200, state.reset())
        else:
            self._send_json(404, {"error": "not found"})


# Backlog queue size for listen(); 1024 is generous for concurrent burst tests.
# Note that the Linux kernel caps the backlog at net.core.somaxconn (commonly 4096).
DEFAULT_REQUEST_QUEUE_SIZE = 1024


class MainServer(http.server.ThreadingHTTPServer):
    request_queue_size = DEFAULT_REQUEST_QUEUE_SIZE
    daemon_threads = True
    state: StubState


class ControlServer(http.server.ThreadingHTTPServer):
    request_queue_size = DEFAULT_REQUEST_QUEUE_SIZE
    daemon_threads = True
    state: StubState
    token: str


def make_main_server(
    host: str,
    port: int,
    state: StubState,
    tls_context: Any = None,
) -> MainServer:
    """Create threaded HTTPS/HTTP server for main traffic."""
    server = MainServer((host, port), MainStubHandler)
    server.state = state
    server.daemon_threads = True
    if tls_context is not None:
        server.socket = tls_context.wrap_socket(server.socket, server_side=True)
    return server


def make_control_server(
    host: str,
    port: int,
    state: StubState,
    token: str,
) -> ControlServer:
    """Create threaded HTTP server for control endpoints."""
    if not token or not token.strip():
        raise ValueError("WS_STUB_TOKEN is required and cannot be empty")
    server = ControlServer((host, port), ControlStubHandler)
    server.state = state
    server.token = token.strip()
    server.daemon_threads = True
    return server


def parse_and_validate_counts(raw: str | bytes | dict[str, Any]) -> dict[str, int]:
    """Parse and validate counts returned by the stub control endpoint.

    Ensures the 4 canonical keys ('stripe', 'razorpay', 'sendgrid', 'twilio')
    are always present with non-negative integer values. 'other' is included
    only when > 0.
    """
    if isinstance(raw, (str, bytes)):
        try:
            payload = json.loads(raw)
        except Exception as err:
            raise ValueError(f"Invalid JSON in stub counts response: {err}") from err
    elif isinstance(raw, dict):
        payload = raw
    else:
        raise ValueError(f"Expected dict or JSON string/bytes, got {type(raw).__name__}")

    if not isinstance(payload, dict):
        raise ValueError(f"Expected JSON object, got {type(payload).__name__}")

    counts = payload.get("counts")
    if not isinstance(counts, dict):
        raise ValueError("Missing or invalid 'counts' dict in stub response")

    result: dict[str, int] = {}
    for svc in CANONICAL_SERVICES:
        val = counts.get(svc)
        if val is None or not isinstance(val, int) or isinstance(val, bool) or val < 0:
            raise ValueError(f"Missing or invalid integer count for service '{svc}': {val!r}")
        result[svc] = val

    other_val = counts.get("other", 0)
    if not isinstance(other_val, int) or isinstance(other_val, bool) or other_val < 0:
        raise ValueError(f"Invalid integer count for 'other': {other_val!r}")
    if other_val > 0:
        result["other"] = other_val

    known_keys = set(CANONICAL_SERVICES) | {"other"}
    unknown_keys = set(counts.keys()) - known_keys
    if unknown_keys:
        raise ValueError(f"Unexpected service keys in stub response: {unknown_keys}")

    return result


def parse_and_validate_records(raw: str | bytes | dict[str, Any]) -> list[dict[str, Any]]:
    """Parse and validate recorded call entries from stub control endpoint."""
    if isinstance(raw, (str, bytes)):
        try:
            payload = json.loads(raw)
        except Exception as err:
            raise ValueError(f"Invalid JSON in stub calls response: {err}") from err
    elif isinstance(raw, dict):
        payload = raw
    else:
        raise ValueError(f"Expected dict or JSON string/bytes, got {type(raw).__name__}")

    if not isinstance(payload, dict):
        raise ValueError(f"Expected JSON object, got {type(payload).__name__}")

    calls = payload.get("calls")
    if not isinstance(calls, list):
        raise ValueError("Missing or invalid 'calls' list in stub response")
    return calls


def fetch_stub_calls(control_url: str, token: str, timeout: float = 5.0) -> dict[str, Any]:
    """Fetch calls payload directly from the stub control endpoint."""
    url = f"{control_url.rstrip('/')}/__writeskew/calls"
    req = urllib.request.Request(url, headers={"X-WS-Token": token})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = resp.read()
            return json.loads(data.decode("utf-8"))
    except Exception as err:
        raise RuntimeError(f"Failed to fetch stub calls from {url}: {err}") from err


def reset_stub_calls(control_url: str, token: str, timeout: float = 5.0) -> dict[str, Any]:
    """Send reset request directly to the stub control endpoint."""
    url = f"{control_url.rstrip('/')}/__writeskew/reset"
    req = urllib.request.Request(url, data=b"", headers={"X-WS-Token": token})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = resp.read()
            return json.loads(data.decode("utf-8"))
    except Exception as err:
        raise RuntimeError(f"Failed to reset stub calls at {url}: {err}") from err
