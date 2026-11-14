"""Unit tests for third-party stub server, entrypoint helpers, and wiring (S3-B-01).

No Docker daemon required.
"""

from __future__ import annotations

import ast
import concurrent.futures
import http.client
import json
import os
import sys
import threading
from pathlib import Path
from typing import Any

import pytest
import yaml

from writeskew.sandbox.compose import DockerSandbox
from writeskew.sandbox.stubs import (
    StubState,
    make_control_server,
    make_main_server,
    parse_and_validate_counts,
    parse_and_validate_records,
    service_from_host,
)
from writeskew.sandbox.stubs.entrypoint import (
    atomic_write,
    build_ca_cmd,
    build_leaf_csr_cmd,
    build_leaf_sign_cmd,
    prepare_certificates,
)

STUBS_DIR = Path(__file__).parents[2] / "src" / "writeskew" / "sandbox" / "stubs"
COMPOSE_OVERRIDE = (
    Path(__file__).parents[2] / "src" / "writeskew" / "sandbox" / "compose.writeskew.yml"
)


# ---------------------------------------------------------------------------
# 1. Host-to-service mapping
# ---------------------------------------------------------------------------


def test_service_from_host_mapping() -> None:
    """Verify Host header parsing: port stripping, case insensitivity, canonical mapping."""
    cases = [
        ("api.stripe.com", "stripe"),
        ("api.stripe.com:443", "stripe"),
        ("API.STRIPE.COM", "stripe"),
        ("  api.stripe.com  ", "stripe"),
        ("api.razorpay.com", "razorpay"),
        ("api.razorpay.com:8443", "razorpay"),
        ("api.sendgrid.com", "sendgrid"),
        ("api.twilio.com", "twilio"),
        ("api.twilio.com:443", "twilio"),
        ("api.unknown.com", "other"),
        ("localhost", "other"),
        ("", "other"),
        (None, "other"),
    ]
    for host, expected in cases:
        assert service_from_host(host) == expected, f"Failed for host: {host!r}"


# ---------------------------------------------------------------------------
# 2. Canned answers and status codes
# ---------------------------------------------------------------------------


@pytest.fixture
def running_main_server():
    """Start an ephemeral main stub server on loopback without TLS."""
    state = StubState()
    server = make_main_server("127.0.0.1", 0, state, tls_context=None)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield port, state
    server.shutdown()
    server.server_close()


def test_canned_answers_stripe(running_main_server: tuple[int, StubState]) -> None:
    port, _state = running_main_server

    # POST /v1/charges
    conn = http.client.HTTPConnection("127.0.0.1", port)
    body = json.dumps({"amount": 2500, "currency": "eur"})
    conn.request(
        "POST",
        "/v1/charges",
        body=body,
        headers={"Host": "api.stripe.com", "Content-Type": "application/json"},
    )
    resp = conn.getresponse()
    assert resp.status == 200
    data = json.loads(resp.read().decode("utf-8"))
    assert data["object"] == "charge"
    assert data["id"].startswith("ch_ws_")
    assert data["amount"] == 2500
    assert data["currency"] == "eur"
    assert data["status"] == "succeeded"
    assert data["paid"] is True

    # POST /v1/payment_intents
    conn.request(
        "POST",
        "/v1/payment_intents",
        body="amount=1500&currency=gbp",
        headers={"Host": "api.stripe.com", "Content-Type": "application/x-www-form-urlencoded"},
    )
    resp = conn.getresponse()
    assert resp.status == 200
    data = json.loads(resp.read().decode("utf-8"))
    assert data["object"] == "payment_intent"
    assert data["id"].startswith("pi_ws_")
    assert data["amount"] == 1500
    assert data["currency"] == "gbp"
    assert data["status"] == "succeeded"


def test_canned_answers_razorpay_sendgrid_twilio(
    running_main_server: tuple[int, StubState],
) -> None:
    port, _state = running_main_server
    conn = http.client.HTTPConnection("127.0.0.1", port)

    # Razorpay POST /v1/payments
    conn.request(
        "POST",
        "/v1/payments",
        body=json.dumps({"amount": 5000, "currency": "inr"}),
        headers={"Host": "api.razorpay.com", "Content-Type": "application/json"},
    )
    resp = conn.getresponse()
    assert resp.status == 200
    data = json.loads(resp.read().decode("utf-8"))
    assert data["entity"] == "payment"
    assert data["id"].startswith("pay_ws_")
    assert data["status"] == "captured"
    assert data["amount"] == 5000

    # SendGrid POST /v3/mail/send -> 202
    conn.request(
        "POST",
        "/v3/mail/send",
        body=json.dumps({"personalizations": []}),
        headers={"Host": "api.sendgrid.com", "Content-Type": "application/json"},
    )
    resp = conn.getresponse()
    assert resp.status == 202
    data = json.loads(resp.read().decode("utf-8"))
    assert data == {}

    # Twilio POST /2010-04-01/Accounts/{AccountSid}/Messages.json -> 201
    conn.request(
        "POST",
        "/2010-04-01/Accounts/AC1234567890abcdef/Messages.json",
        body="To=%2B1234567890&Body=Hello",
        headers={"Host": "api.twilio.com", "Content-Type": "application/x-www-form-urlencoded"},
    )
    resp = conn.getresponse()
    assert resp.status == 201
    data = json.loads(resp.read().decode("utf-8"))
    assert data["sid"].startswith("SM_ws_")
    assert data["status"] == "queued"


def test_unknown_paths_and_methods(running_main_server: tuple[int, StubState]) -> None:
    port, _state = running_main_server
    conn = http.client.HTTPConnection("127.0.0.1", port)

    # Unknown path on known host -> 200 {}
    conn.request("GET", "/v1/unknown_resource", headers={"Host": "api.stripe.com"})
    resp = conn.getresponse()
    assert resp.status == 200
    assert json.loads(resp.read().decode("utf-8")) == {}

    # Unknown host -> 200 {}
    conn.request("POST", "/custom/hook", body=b"{}", headers={"Host": "hooks.slack.com"})
    resp = conn.getresponse()
    assert resp.status == 200
    assert json.loads(resp.read().decode("utf-8")) == {}


# ---------------------------------------------------------------------------
# 3. Request counting, metadata recording, and reset
# ---------------------------------------------------------------------------


def test_counting_and_reset(running_main_server: tuple[int, StubState]) -> None:
    port, state = running_main_server
    conn = http.client.HTTPConnection("127.0.0.1", port)

    # Initially zero
    snap = state.get_data()
    assert snap["counts"] == {"stripe": 0, "razorpay": 0, "sendgrid": 0, "twilio": 0, "other": 0}
    assert snap["calls"] == []

    # Send requests to different services
    conn.request("POST", "/v1/charges", body=b"{}", headers={"Host": "api.stripe.com"})
    conn.getresponse().read()
    conn.request("POST", "/v1/charges", body=b"{}", headers={"Host": "api.stripe.com"})
    conn.getresponse().read()
    conn.request("POST", "/v1/payments", body=b"{}", headers={"Host": "api.razorpay.com"})
    conn.getresponse().read()
    conn.request("GET", "/api/foo", headers={"Host": "external.service.com"})
    conn.getresponse().read()

    snap = state.get_data()
    assert snap["counts"]["stripe"] == 2
    assert snap["counts"]["razorpay"] == 1
    assert snap["counts"]["sendgrid"] == 0
    assert snap["counts"]["twilio"] == 0
    assert snap["counts"]["other"] == 1
    assert len(snap["calls"]) == 4

    # Reset
    reset_res = state.reset()
    assert reset_res["status"] == "ok"
    assert reset_res["counts"] == {
        "stripe": 0,
        "razorpay": 0,
        "sendgrid": 0,
        "twilio": 0,
        "other": 0,
    }
    assert state.get_data()["calls"] == []


def test_recorded_entry_fields_and_security(running_main_server: tuple[int, StubState]) -> None:
    port, state = running_main_server
    conn = http.client.HTTPConnection("127.0.0.1", port)

    conn.request(
        "POST",
        "/v1/charges?query_param=sensitive_value",
        body=b'{"secret_card": "1234"}',
        headers={
            "Host": "api.stripe.com",
            "Authorization": "Bearer sk_test_secret_token",
            "Cookie": "session=secret_session",
            "Idempotency-Key": "idemp-key-abc-123",
            "Content-Type": "application/json",
        },
    )
    conn.getresponse().read()

    snap = state.get_data()
    assert len(snap["calls"]) == 1
    entry = snap["calls"][0]

    # Required fields
    assert entry["seq"] == 1
    assert entry["service"] == "stripe"
    assert entry["method"] == "POST"
    assert entry["path"] == "/v1/charges"  # Query params stripped!
    assert "query_param" not in entry["path"]
    assert isinstance(entry["time"], float)
    assert entry["content_length"] == len(b'{"secret_card": "1234"}')
    assert entry["idempotency_key"] == "idemp-key-abc-123"

    # Security: forbidden fields MUST NOT be present
    forbidden = {"body", "authorization", "cookie", "headers", "secret_card", "sk_test"}
    for k in entry:
        assert k.lower() not in forbidden
    entry_str = json.dumps(entry).lower()
    assert "sk_test" not in entry_str
    assert "secret_card" not in entry_str
    assert "secret_session" not in entry_str


def test_1000_entry_cap(running_main_server: tuple[int, StubState]) -> None:
    """State keeps at most the last 1000 call records while total counts keep increasing."""
    _, state = running_main_server
    for _i in range(1050):
        state.record("stripe", "POST", "/v1/charges", 10, None)

    data = state.get_data()
    assert state.seq == 1050
    assert data["counts"]["stripe"] == 1050
    assert len(data["calls"]) == 1000
    # FIFO: First call in list should be seq 51
    assert data["calls"][0]["seq"] == 51
    assert data["calls"][-1]["seq"] == 1050


# ---------------------------------------------------------------------------
# 4. Control listener, tokens, and port separation
# ---------------------------------------------------------------------------


@pytest.fixture
def running_control_server():
    """Start an ephemeral control HTTP server on loopback."""
    state = StubState()
    token = "secret-test-token-12345"
    server = make_control_server("127.0.0.1", 0, state, token=token)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield port, state, token
    server.shutdown()
    server.server_close()


def test_control_auth_and_endpoints(
    running_control_server: tuple[int, StubState, str],
) -> None:
    port, state, token = running_control_server
    conn = http.client.HTTPConnection("127.0.0.1", port)

    # 1. Missing token -> 403
    conn.request("GET", "/__writeskew/calls")
    resp = conn.getresponse()
    assert resp.status == 403
    resp.read()

    # 2. Wrong token -> 403
    conn.request("GET", "/__writeskew/calls", headers={"X-WS-Token": "wrong-token"})
    resp = conn.getresponse()
    assert resp.status == 403
    resp.read()

    # 3. Valid token -> 200
    conn.request("GET", "/__writeskew/calls", headers={"X-WS-Token": token})
    resp = conn.getresponse()
    assert resp.status == 200
    body = json.loads(resp.read().decode("utf-8"))
    assert "counts" in body
    assert "calls" in body

    # 4. POST /__writeskew/reset without token -> 403
    conn.request("POST", "/__writeskew/reset")
    resp = conn.getresponse()
    assert resp.status == 403
    resp.read()

    # 5. POST /__writeskew/reset with token -> 200
    state.record("stripe", "POST", "/v1/charges", 10, None)
    assert state.counts["stripe"] == 1
    conn.request("POST", "/__writeskew/reset", body=b"", headers={"X-WS-Token": token})
    resp = conn.getresponse()
    assert resp.status == 200
    res_data = json.loads(resp.read().decode("utf-8"))
    assert res_data["status"] == "ok"
    assert res_data["counts"]["stripe"] == 0
    assert state.counts["stripe"] == 0

    # 6. Unknown path on control port -> 404
    conn.request("GET", "/some/other/path", headers={"X-WS-Token": token})
    resp = conn.getresponse()
    assert resp.status == 404
    resp.read()


def test_control_paths_on_main_port_are_ordinary_calls(
    running_main_server: tuple[int, StubState],
) -> None:
    """On the main traffic port (443), /__writeskew/* paths are NOT control endpoints."""
    port, state = running_main_server
    conn = http.client.HTTPConnection("127.0.0.1", port)

    conn.request("GET", "/__writeskew/calls", headers={"Host": "api.stripe.com"})
    resp = conn.getresponse()
    assert resp.status == 200
    assert json.loads(resp.read().decode("utf-8")) == {}
    # Counted as ordinary request under 'stripe'
    assert state.counts["stripe"] == 1

    conn.request("POST", "/__writeskew/reset", body=b"", headers={"Host": "api.example.com"})
    resp = conn.getresponse()
    assert resp.status == 200
    assert json.loads(resp.read().decode("utf-8")) == {}
    # Counted under 'other'
    assert state.counts["other"] == 1
    assert state.counts["stripe"] == 1  # Not reset!


def test_make_control_server_refuses_empty_token() -> None:
    state = StubState()
    with pytest.raises(ValueError, match="WS_STUB_TOKEN is required"):
        make_control_server("127.0.0.1", 0, state, token="")


# ---------------------------------------------------------------------------
# 5. Concurrency & Robustness
# ---------------------------------------------------------------------------


def test_thread_safety_200_concurrent_requests(
    running_main_server: tuple[int, StubState],
) -> None:
    """200 concurrent requests across threads yield exact counts."""
    port, state = running_main_server

    def send_one(svc_host: str) -> int:
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        c.request("POST", "/v1/charges", body=b"{}", headers={"Host": svc_host})
        status = c.getresponse().status
        c.close()
        return status

    with concurrent.futures.ThreadPoolExecutor(max_workers=32) as executor:
        futures = [
            executor.submit(send_one, "api.stripe.com" if i % 2 == 0 else "api.razorpay.com")
            for i in range(200)
        ]
        statuses = [f.result() for f in futures]

    assert all(s == 200 for s in statuses)
    data = state.get_data()
    assert data["counts"]["stripe"] == 100
    assert data["counts"]["razorpay"] == 100
    assert state.seq == 200
    assert len(data["calls"]) == 200


def test_simultaneous_burst_with_barrier(
    running_main_server: tuple[int, StubState],
) -> None:
    """A simultaneous burst of 64 requests synchronized via Barrier succeeds without drops."""
    port, state = running_main_server
    total = 64
    barrier = threading.Barrier(total)

    def worker(svc_host: str) -> int:
        barrier.wait(timeout=5)
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        c.request("POST", "/v1/charges", body=b"{}", headers={"Host": svc_host})
        status = c.getresponse().status
        c.close()
        return status

    with concurrent.futures.ThreadPoolExecutor(max_workers=total) as executor:
        futures = [
            executor.submit(worker, "api.stripe.com" if i % 2 == 0 else "api.razorpay.com")
            for i in range(total)
        ]
        statuses = [f.result() for f in futures]

    assert all(s == 200 for s in statuses)
    data = state.get_data()
    assert data["counts"]["stripe"] == total // 2
    assert data["counts"]["razorpay"] == total // 2
    assert state.seq == total
    assert len(data["calls"]) == total


def test_garbage_and_large_bodies(running_main_server: tuple[int, StubState]) -> None:
    """Large or invalid bodies do not crash the server and are drained safely."""
    port, _state = running_main_server
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)

    # 1. Non-UTF8 binary garbage
    conn.request(
        "POST",
        "/v1/charges",
        body=b"\x80\xff\xfe\x00\x01\x02",
        headers={"Host": "api.stripe.com", "Content-Type": "application/octet-stream"},
    )
    resp = conn.getresponse()
    assert resp.status == 200
    data = json.loads(resp.read().decode("utf-8"))
    assert data["id"].startswith("ch_ws_")

    # 2. Large body (1.5 MiB)
    large_payload = b"x" * (1536 * 1024)
    conn.request(
        "POST",
        "/v1/charges",
        body=large_payload,
        headers={"Host": "api.stripe.com", "Content-Type": "text/plain"},
    )
    resp = conn.getresponse()
    assert resp.status == 200
    resp.read()

    # Connection remains healthy for subsequent calls
    conn.request("GET", "/test", headers={"Host": "api.stripe.com"})
    resp = conn.getresponse()
    assert resp.status == 200


# ---------------------------------------------------------------------------
# 6. AST test: stdlib only
# ---------------------------------------------------------------------------


def imported_top_level_modules(path: Path) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.add(node.module.split(".")[0])
    return names


def test_stubs_modules_stdlib_only() -> None:
    """AST check: server.py and entrypoint.py use only standard library modules."""
    server_py = STUBS_DIR / "server.py"
    entrypoint_py = STUBS_DIR / "entrypoint.py"
    assert server_py.is_file()
    assert entrypoint_py.is_file()

    server_imports = imported_top_level_modules(server_py)
    non_stdlib_server = server_imports - set(sys.stdlib_module_names)
    assert not non_stdlib_server, f"server.py imports non-stdlib modules: {non_stdlib_server}"

    entrypoint_imports = imported_top_level_modules(entrypoint_py)
    # entrypoint may import local 'server' module as intra-package fallback
    allowed_entrypoint = set(sys.stdlib_module_names) | {"server"}
    non_stdlib_entrypoint = entrypoint_imports - allowed_entrypoint
    assert not non_stdlib_entrypoint, (
        f"entrypoint.py imports non-stdlib modules: {non_stdlib_entrypoint}"
    )


# ---------------------------------------------------------------------------
# 7. Entrypoint helpers and certificate command specs
# ---------------------------------------------------------------------------


def test_build_ca_cmd_spec() -> None:
    cmd = build_ca_cmd("/tmp/ca.key", "/tmp/ca.crt", "Test CA", days=2)
    assert cmd[0] == "openssl"
    assert "-x509" in cmd
    assert "-newkey" in cmd
    assert "prime256v1" in " ".join(cmd)
    assert "-days" in cmd
    assert "2" in cmd
    assert "/CN=Test CA" in cmd

    # Verify critical name constraints
    joined = " ".join(cmd)
    assert "basicConstraints=critical,CA:TRUE,pathlen:0" in joined
    assert "keyUsage=critical,keyCertSign,cRLSign" in joined
    assert "nameConstraints=critical" in joined
    assert "permitted;DNS:api.stripe.com" in joined
    assert "permitted;DNS:api.razorpay.com" in joined
    assert "permitted;DNS:api.sendgrid.com" in joined
    assert "permitted;DNS:api.twilio.com" in joined


def test_build_leaf_cmds_spec() -> None:
    csr_cmd = build_leaf_csr_cmd("/tmp/leaf.key", "/tmp/leaf.csr")
    assert csr_cmd[0] == "openssl"
    assert "-newkey" in csr_cmd
    assert "prime256v1" in " ".join(csr_cmd)

    sign_cmd = build_leaf_sign_cmd(
        "/tmp/leaf.csr",
        "/tmp/ca.crt",
        "/tmp/ca.key",
        "/tmp/leaf.crt",
        "/tmp/leaf.ext",
        days=2,
    )
    assert sign_cmd[0] == "openssl"
    assert "-CA" in sign_cmd
    assert "-CAcreateserial" in sign_cmd
    assert "/tmp/leaf.ext" in sign_cmd


def test_atomic_write_creates_file_and_permissions(tmp_path: Path) -> None:
    target = tmp_path / "subdir" / "test.txt"
    data = b"hello atomic write\n"
    atomic_write(target, data, mode=0o644)

    assert target.is_file()
    assert target.read_bytes() == data
    if os.name == "posix":
        assert (target.stat().st_mode & 0o777) == 0o644


def test_prepare_certificates_with_fake_runner(tmp_path: Path) -> None:
    work_dir = tmp_path / "work"
    ca_dir = tmp_path / "ca"
    sys_bundle = tmp_path / "sys.crt"
    sys_bundle.write_bytes(b"--- SYSTEM ROOT ---\n")

    executed_cmds: list[list[str]] = []

    def fake_runner(cmd: list[str], **kwargs: Any) -> None:
        executed_cmds.append(cmd)
        # Mock creation of ca.crt, ca.key, leaf.crt, leaf.key
        if "-keyout" in cmd and "-out" in cmd:
            k_idx = cmd.index("-keyout") + 1
            o_idx = cmd.index("-out") + 1
            Path(cmd[k_idx]).write_bytes(b"FAKE KEY")
            Path(cmd[o_idx]).write_bytes(b"--- FAKE CERT ---")

    leaf_crt, leaf_key = prepare_certificates(
        work_dir, ca_dir, system_bundle_path=sys_bundle, runner=fake_runner
    )

    assert leaf_crt == work_dir / "leaf.crt"
    assert leaf_key == work_dir / "leaf.key"
    assert len(executed_cmds) == 3

    # Only ca.crt and ca-bundle.crt in ca_dir
    ca_files = sorted(p.name for p in ca_dir.iterdir())
    assert ca_files == ["ca-bundle.crt", "ca.crt"]
    assert b"SYSTEM ROOT" in (ca_dir / "ca-bundle.crt").read_bytes()
    assert b"FAKE CERT" in (ca_dir / "ca-bundle.crt").read_bytes()
    assert not (ca_dir / "ca.key").exists()
    assert not (ca_dir / "leaf.key").exists()


# ---------------------------------------------------------------------------
# 8. Parsing and validation helpers
# ---------------------------------------------------------------------------


def test_parse_and_validate_counts() -> None:
    valid_payload = {
        "counts": {
            "stripe": 5,
            "razorpay": 0,
            "sendgrid": 2,
            "twilio": 0,
            "other": 0,
        },
        "calls": [],
    }
    result = parse_and_validate_counts(valid_payload)
    assert result == {"stripe": 5, "razorpay": 0, "sendgrid": 2, "twilio": 0}
    assert "other" not in result

    # When other > 0, other is included
    valid_payload["counts"]["other"] = 3
    result_other = parse_and_validate_counts(valid_payload)
    assert result_other == {"stripe": 5, "razorpay": 0, "sendgrid": 2, "twilio": 0, "other": 3}

    # JSON string input
    res_str = parse_and_validate_counts(json.dumps(valid_payload))
    assert res_str == result_other


def test_parse_and_validate_counts_errors() -> None:
    # Missing canonical key
    with pytest.raises(ValueError, match="Missing or invalid integer count for service 'stripe'"):
        parse_and_validate_counts({"counts": {"razorpay": 0, "sendgrid": 0, "twilio": 0}})

    # Non-integer value
    with pytest.raises(ValueError, match="Missing or invalid integer count for service 'stripe'"):
        parse_and_validate_counts(
            {"counts": {"stripe": "five", "razorpay": 0, "sendgrid": 0, "twilio": 0}}
        )

    # Boolean count
    with pytest.raises(ValueError, match="Missing or invalid integer count for service 'stripe'"):
        parse_and_validate_counts(
            {"counts": {"stripe": True, "razorpay": 0, "sendgrid": 0, "twilio": 0}}
        )

    # Negative count
    with pytest.raises(ValueError, match="Missing or invalid integer count for service 'stripe'"):
        parse_and_validate_counts(
            {"counts": {"stripe": -1, "razorpay": 0, "sendgrid": 0, "twilio": 0}}
        )

    # Unexpected service key
    with pytest.raises(ValueError, match="Unexpected service keys"):
        parse_and_validate_counts(
            {
                "counts": {
                    "stripe": 0,
                    "razorpay": 0,
                    "sendgrid": 0,
                    "twilio": 0,
                    "other": 0,
                    "bogus": 1,
                }
            }
        )

    # Invalid JSON
    with pytest.raises(ValueError, match="Invalid JSON"):
        parse_and_validate_counts(b"not json")


def test_parse_and_validate_records() -> None:
    payload = {
        "counts": {"stripe": 1, "razorpay": 0, "sendgrid": 0, "twilio": 0, "other": 0},
        "calls": [{"seq": 1, "service": "stripe", "method": "POST", "path": "/v1/charges"}],
    }
    records = parse_and_validate_records(payload)
    assert len(records) == 1
    assert records[0]["service"] == "stripe"

    with pytest.raises(ValueError, match="Missing or invalid 'calls' list"):
        parse_and_validate_records({"counts": {}})


# ---------------------------------------------------------------------------
# 9. DockerSandbox & DriverSandbox integration logic
# ---------------------------------------------------------------------------


def test_docker_sandbox_compose_env_and_token(tmp_path: Path) -> None:
    sandbox1 = DockerSandbox("racebench/apps/bookshop/planted")
    sandbox2 = DockerSandbox("racebench/apps/bookshop/planted")

    env1 = sandbox1._compose_env()
    env2 = sandbox2._compose_env()

    assert "WS_STUBS_DIR" in env1
    assert Path(env1["WS_STUBS_DIR"]).name == "stubs"
    assert "WS_STUB_TOKEN" in env1

    # Tokens differ per instance and are 32 hex chars
    assert len(env1["WS_STUB_TOKEN"]) == 32
    assert env1["WS_STUB_TOKEN"] != env2["WS_STUB_TOKEN"]

    # Security: Token is never printed in repr or str
    assert env1["WS_STUB_TOKEN"] not in repr(sandbox1)
    assert env1["WS_STUB_TOKEN"] not in str(sandbox1)


def test_docker_sandbox_restore_calls_reset(monkeypatch: pytest.MonkeyPatch) -> None:
    sandbox = DockerSandbox("racebench/apps/bookshop/planted")
    db_restored = False
    stub_reset = False

    def fake_restore_db(sb: Any, state: Any) -> None:
        nonlocal db_restored
        db_restored = True

    def fake_reset_stubs() -> None:
        nonlocal stub_reset
        # Verify db restore happened before stub reset
        assert db_restored, "DB restore must happen before stub reset"
        stub_reset = True

    monkeypatch.setattr("writeskew.sandbox.snapshot.restore_database", fake_restore_db)
    monkeypatch.setattr(sandbox, "_reset_stubs", fake_reset_stubs)

    sandbox.restore()
    assert db_restored
    assert stub_reset


def test_docker_sandbox_reset_raises_on_non_zero(monkeypatch: pytest.MonkeyPatch) -> None:
    sandbox = DockerSandbox("racebench/apps/bookshop/planted")

    def fake_restore_db(sb: Any, state: Any) -> None:
        pass

    def fail_reset_stubs() -> None:
        raise RuntimeError("Failed to reset stub counters: stubs not reachable")

    monkeypatch.setattr("writeskew.sandbox.snapshot.restore_database", fake_restore_db)
    monkeypatch.setattr(sandbox, "_reset_stubs", fail_reset_stubs)

    with pytest.raises(RuntimeError, match="Failed to reset stub counters"):
        sandbox.restore()


def test_compose_override_spec() -> None:
    """Verify compose.writeskew.yml structure and security constraints."""

    class ResetLoader(yaml.SafeLoader):
        pass

    ResetLoader.add_constructor("!reset", lambda loader, node: loader.construct_sequence(node))

    with open(COMPOSE_OVERRIDE, encoding="utf-8") as f:
        data = yaml.load(f, Loader=ResetLoader)

    # 1. Networks
    assert data["networks"]["ws_sandbox"]["internal"] is True

    # 2. Volumes
    assert "ws_stub_ca" in data.get("volumes", {})

    services = data.get("services", {})
    assert "stubs" in services
    stubs = services["stubs"]

    # 3. Stubs service
    assert stubs["networks"]["ws_sandbox"]["aliases"] == [
        "api.stripe.com",
        "api.razorpay.com",
        "api.sendgrid.com",
        "api.twilio.com",
    ]
    assert stubs.get("read_only") is True
    assert stubs.get("sysctls", {}).get("net.ipv4.ip_unprivileged_port_start") == "0"
    assert stubs.get("cap_drop") == ["ALL"]
    assert stubs.get("security_opt") == ["no-new-privileges:true"]
    assert "ws_stub_ca" in [v["source"] for v in stubs["volumes"]]

    # 4. App service mounts ws_stub_ca read-only and defines CA env vars
    api = services["api"]
    api_volumes = [v for v in api["volumes"] if v.get("source") == "ws_stub_ca"]
    assert len(api_volumes) == 1
    assert api_volumes[0]["read_only"] is True
    assert api_volumes[0]["target"] == "/writeskew/stubs/ca"

    api_env = api.get("environment", {})
    assert api_env.get("SSL_CERT_FILE") == "/writeskew/stubs/ca/ca-bundle.crt"
    assert api_env.get("REQUESTS_CA_BUNDLE") == "/writeskew/stubs/ca/ca-bundle.crt"
    assert api_env.get("HTTPX_CA_BUNDLE") == "/writeskew/stubs/ca/ca-bundle.crt"
    assert api_env.get("CURL_CA_BUNDLE") == "/writeskew/stubs/ca/ca-bundle.crt"
    assert api_env.get("NODE_EXTRA_CA_CERTS") == "/writeskew/stubs/ca/ca.crt"
    assert api["depends_on"]["stubs"]["condition"] == "service_healthy"

    # 5. Driver service depends on stubs and passes token
    driver = services["driver"]
    assert driver["depends_on"]["stubs"]["condition"] == "service_healthy"
    assert "WS_STUB_TOKEN" in driver["environment"]
    assert driver["environment"]["WS_STUB_CONTROL_URL"] == "http://stubs:9000"
