"""Docker integration tests for third-party service stubs (S3-B-01, FR-7, FR-16).

Verifies:
  1. Stubs container starts healthy, provides CA and TLS certs for Stripe, Razorpay,
     SendGrid, and Twilio.
  2. App container connects to stub endpoints over HTTPS using SSL_CERT_FILE.
  3. Canned responses match known API paths, unknown paths return 200 {}.
  4. Calls are counted per service; sandbox.stub_calls() returns canonical keys.
  5. restore() resets stub counters and records to zero.
  6. DriverSandbox inside driver container reads stub calls and resets correctly.
  7. Strict TLS validation passes; keys stay in tmpfs; CA volume is read-only in app.
  8. Non-alias egress remains blocked.
  9. Control port (9000) rejects requests from app without X-WS-Token (403).
  10. writeskew doctor passes with all 4 checks green.
  11. teardown cleans up all containers, networks, and named volumes (no repo leaks).
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Generator
from pathlib import Path

import pytest

from writeskew.sandbox.compose import DockerSandbox
from writeskew.sandbox.doctor import DoctorStatus, run_doctor
from writeskew.sandbox.driver import write_handoff

pytestmark = pytest.mark.docker

REPO_ROOT = Path(__file__).resolve().parents[2]
BOOKSHOP_PLANTED_DIR = REPO_ROOT / "racebench" / "apps" / "bookshop" / "planted"


def _assert_no_leftovers(project: str) -> None:
    """Verify no leftover containers, networks, or volumes exist for the project."""
    for subcmd, kind in [
        ("ps -a", "containers"),
        ("network ls", "networks"),
        ("volume ls", "volumes"),
    ]:
        parts = subcmd.split()
        res = subprocess.run(
            ["docker", *parts, "-q", "--filter", f"label=com.docker.compose.project={project}"],
            capture_output=True,
            text=True,
            check=True,
        )
        leftovers = res.stdout.strip()
        assert leftovers == "", f"Leftover {kind} for {project}: {leftovers}"


@pytest.fixture(scope="module")
def stub_sandbox() -> Generator[DockerSandbox, None, None]:
    """Module-scoped sandbox fixture running against bookshop planted."""
    sandbox = DockerSandbox(BOOKSHOP_PLANTED_DIR)
    sandbox.down()
    sandbox.up()
    try:
        yield sandbox
    finally:
        sandbox.down()
        _assert_no_leftovers(sandbox.project_name)


def test_stub_calls_counted_per_service(stub_sandbox: DockerSandbox) -> None:
    """AC: Payment, email and SMS calls reach stub, canned responses return, calls counted."""
    # Reset first to ensure clean state
    stub_sandbox._reset_stubs()
    initial_counts = stub_sandbox.stub_calls()
    assert initial_counts == {"stripe": 0, "razorpay": 0, "sendgrid": 0, "twilio": 0}

    # Python test runner script executed inside the app container
    script = """
import json
import urllib.parse
import urllib.request

results = {}

# 1. Stripe POST /v1/charges
data = urllib.parse.urlencode({"amount": "1000", "currency": "usd"}).encode()
req = urllib.request.Request("https://api.stripe.com/v1/charges", data=data)
with urllib.request.urlopen(req, timeout=5) as resp:
    results["stripe_charges"] = {
        "status": resp.status,
        "body": json.loads(resp.read().decode()),
    }

# 2. Stripe POST /v1/payment_intents
data = urllib.parse.urlencode({"amount": "2000", "currency": "eur"}).encode()
req = urllib.request.Request("https://api.stripe.com/v1/payment_intents", data=data)
with urllib.request.urlopen(req, timeout=5) as resp:
    results["stripe_pi"] = {
        "status": resp.status,
        "body": json.loads(resp.read().decode()),
    }

# 3. Razorpay POST /v1/payments
data = urllib.parse.urlencode({"amount": "5000", "currency": "INR"}).encode()
req = urllib.request.Request("https://api.razorpay.com/v1/payments", data=data)
with urllib.request.urlopen(req, timeout=5) as resp:
    results["razorpay_pay"] = {
        "status": resp.status,
        "body": json.loads(resp.read().decode()),
    }

# 4. SendGrid POST /v3/mail/send
data = b'{"personalizations": []}'
req = urllib.request.Request(
    "https://api.sendgrid.com/v3/mail/send",
    data=data,
    headers={"Content-Type": "application/json"},
)
with urllib.request.urlopen(req, timeout=5) as resp:
    results["sendgrid_send"] = {
        "status": resp.status,
        "body": json.loads(resp.read().decode()),
    }

# 5. Twilio POST /2010-04-01/Accounts/.../Messages.json
data = urllib.parse.urlencode({"To": "+1234567890", "Body": "Hello"}).encode()
req = urllib.request.Request(
    "https://api.twilio.com/2010-04-01/Accounts/ACmock123/Messages.json",
    data=data,
)
with urllib.request.urlopen(req, timeout=5) as resp:
    results["twilio_msg"] = {
        "status": resp.status,
        "body": json.loads(resp.read().decode()),
    }

# 6. Unknown path on known service -> 200 {}
req = urllib.request.Request("https://api.stripe.com/v1/other_endpoint", data=b"")
with urllib.request.urlopen(req, timeout=5) as resp:
    results["stripe_other"] = {
        "status": resp.status,
        "body": json.loads(resp.read().decode()),
    }

print(json.dumps(results))
"""
    proc = stub_sandbox.exec_in_service("api", ["python", "-c", script])
    assert proc.returncode == 0, f"App script failed: {proc.stderr}"
    res = json.loads(proc.stdout.strip())

    # Check Stripe charges
    assert res["stripe_charges"]["status"] == 200
    assert res["stripe_charges"]["body"]["id"].startswith("ch_")
    assert res["stripe_charges"]["body"]["status"] == "succeeded"
    assert res["stripe_charges"]["body"]["amount"] == 1000
    assert res["stripe_charges"]["body"]["currency"] == "usd"

    # Check Stripe payment intents
    assert res["stripe_pi"]["status"] == 200
    assert res["stripe_pi"]["body"]["id"].startswith("pi_")
    assert res["stripe_pi"]["body"]["status"] == "succeeded"
    assert res["stripe_pi"]["body"]["amount"] == 2000

    # Check Razorpay payments
    assert res["razorpay_pay"]["status"] == 200
    assert res["razorpay_pay"]["body"]["id"].startswith("pay_")
    assert res["razorpay_pay"]["body"]["status"] == "captured"
    assert res["razorpay_pay"]["body"]["amount"] == 5000

    # Check SendGrid mail
    assert res["sendgrid_send"]["status"] == 202
    assert res["sendgrid_send"]["body"] == {}

    # Check Twilio messages
    assert res["twilio_msg"]["status"] == 201
    assert res["twilio_msg"]["body"]["sid"].startswith("SM")
    assert res["twilio_msg"]["body"]["status"] == "queued"

    # Check unknown path
    assert res["stripe_other"]["status"] == 200
    assert res["stripe_other"]["body"] == {}

    # Verify counts per service
    counts = stub_sandbox.stub_calls()
    assert counts["stripe"] == 3
    assert counts["razorpay"] == 1
    assert counts["sendgrid"] == 1
    assert counts["twilio"] == 1
    assert "other" not in counts

    # Verify records
    records = stub_sandbox.stub_call_records()
    assert len(records) == 6
    services = [r["service"] for r in records]
    assert services.count("stripe") == 3
    assert services.count("razorpay") == 1
    assert services.count("sendgrid") == 1
    assert services.count("twilio") == 1


def test_stub_restore_resets_counters_and_records(stub_sandbox: DockerSandbox) -> None:
    """AC: Sandbox.stub_calls() and reset on restore()."""
    # 1. Take a snapshot
    stub_sandbox.snapshot()

    # 2. Make a call to increment counters
    script = """
import urllib.request
req = urllib.request.Request("https://api.stripe.com/v1/charges", data=b"amount=500")
urllib.request.urlopen(req, timeout=5)
"""
    stub_sandbox.exec_in_service("api", ["python", "-c", script])
    counts_before = stub_sandbox.stub_calls()
    assert counts_before["stripe"] >= 1

    # 3. Call restore()
    stub_sandbox.restore()

    # 4. Verify all counts are back to 0
    counts_after = stub_sandbox.stub_calls()
    assert counts_after == {"stripe": 0, "razorpay": 0, "sendgrid": 0, "twilio": 0}
    assert stub_sandbox.stub_call_records() == []

    # 5. Also verify DriverSandbox inside the driver container sees 0s
    write_handoff(stub_sandbox)
    driver_script = """
import json
from writeskew.sandbox.driver import DriverSandbox
ds = DriverSandbox.from_handoff()
print(json.dumps(ds.stub_calls()))
"""
    driver_proc = stub_sandbox.exec_in_driver(["python", "-c", driver_script])
    assert driver_proc.returncode == 0
    driver_counts = json.loads(driver_proc.stdout.strip())
    assert driver_counts == {"stripe": 0, "razorpay": 0, "sendgrid": 0, "twilio": 0}


def test_stub_tls_validation_and_strict_check(stub_sandbox: DockerSandbox) -> None:
    """AC: TLS certificate validation with name constraints and strict verification."""
    # Strict OpenSSL verification inside stubs container
    verify_cmd = [
        "openssl",
        "verify",
        "-x509_strict",
        "-CAfile",
        "/ca/ca.crt",
        "/tmp/keys/leaf.crt",
    ]
    proc = stub_sandbox.exec_in_service("stubs", verify_cmd)
    assert proc.returncode == 0, f"OpenSSL strict verify failed: {proc.stderr}"
    assert "OK" in proc.stdout

    # Python SSL context verification inside app container
    py_ssl_script = """
import ssl
import urllib.request

ctx = ssl.create_default_context()
if hasattr(ssl, "VERIFY_X509_STRICT"):
    ctx.verify_flags |= ssl.VERIFY_X509_STRICT

req = urllib.request.Request("https://api.stripe.com/v1/charges", data=b"amount=100")
with urllib.request.urlopen(req, context=ctx, timeout=5) as resp:
    assert resp.status == 200
print("STRICT_TLS_OK")
"""
    py_proc = stub_sandbox.exec_in_service("api", ["python", "-c", py_ssl_script])
    assert py_proc.returncode == 0, f"App strict TLS verify failed: {py_proc.stderr}"
    assert "STRICT_TLS_OK" in py_proc.stdout


def test_stub_egress_non_alias_host_blocked(stub_sandbox: DockerSandbox) -> None:
    """AC: Egress to external domains remains blocked in sandbox."""
    probe_script = """
import urllib.error
import urllib.request

try:
    urllib.request.urlopen("https://example.com", timeout=2)
    print("UNEXPECTED_SUCCESS")
except (urllib.error.URLError, TimeoutError, OSError) as err:
    print(f"BLOCKED:{type(err).__name__}")
"""
    proc = stub_sandbox.exec_in_service("api", ["python", "-c", probe_script])
    assert proc.returncode == 0
    assert "BLOCKED:" in proc.stdout
    assert "UNEXPECTED_SUCCESS" not in proc.stdout


def test_stub_control_endpoint_unauthorized_from_app(stub_sandbox: DockerSandbox) -> None:
    """AC: Control port (9000) rejects requests from app without X-WS-Token."""
    script = """
import json
import urllib.error
import urllib.request

results = {}

# 1. GET /__writeskew/calls without token -> 403
try:
    urllib.request.urlopen("http://stubs:9000/__writeskew/calls", timeout=3)
    results["get_calls"] = "UNEXPECTED_200"
except urllib.error.HTTPError as err:
    results["get_calls"] = err.code

# 2. POST /__writeskew/reset without token -> 403
try:
    req = urllib.request.Request("http://stubs:9000/__writeskew/reset", data=b"")
    urllib.request.urlopen(req, timeout=3)
    results["post_reset"] = "UNEXPECTED_200"
except urllib.error.HTTPError as err:
    results["post_reset"] = err.code

# 3. GET on main port (443) for /__writeskew/calls -> treated as unknown route (200 {})
req_443 = urllib.request.Request("https://api.stripe.com/__writeskew/calls")
with urllib.request.urlopen(req_443, timeout=3) as resp:
    results["main_443_control"] = {
        "status": resp.status,
        "body": json.loads(resp.read().decode()),
    }

print(json.dumps(results))
"""
    proc = stub_sandbox.exec_in_service("api", ["python", "-c", script])
    assert proc.returncode == 0
    res = json.loads(proc.stdout.strip())
    assert res["get_calls"] == 403
    assert res["post_reset"] == 403
    assert res["main_443_control"]["status"] == 200
    assert res["main_443_control"]["body"] == {}


def test_stub_ca_isolation_and_no_host_leak(stub_sandbox: DockerSandbox) -> None:
    """AC: CA exists only in volume, private keys in tmpfs, no files in user's repo."""
    # 1. App container mount check: /writeskew/stubs/ca is read-only
    ro_check_script = """
import os
import pathlib

ca_dir = pathlib.Path("/writeskew/stubs/ca")
files = sorted(f.name for f in ca_dir.iterdir())
print(f"FILES:{','.join(files)}")

# Check read-only
try:
    (ca_dir / "test.txt").write_text("leak")
    print("WRITE_SUCCEEDED")
except OSError:
    print("WRITE_BLOCKED")
"""
    proc = stub_sandbox.exec_in_service("api", ["python", "-c", ro_check_script])
    assert proc.returncode == 0
    assert "FILES:ca-bundle.crt,ca.crt" in proc.stdout
    assert "WRITE_BLOCKED" in proc.stdout

    # 2. Check no private keys exist in /writeskew/stubs/ca
    assert "ca.key" not in proc.stdout
    assert "leaf.key" not in proc.stdout

    # 3. Host filesystem check: no certs or keys created in repo
    host_certs = list(BOOKSHOP_PLANTED_DIR.rglob("*.crt")) + list(
        BOOKSHOP_PLANTED_DIR.rglob("*.key")
    )
    assert host_certs == [], f"Found leaked certs on host: {host_certs}"


def test_stub_client_libraries_handling(stub_sandbox: DockerSandbox) -> None:
    """Check handling of popular HTTP libraries (httpx / requests) if present."""
    script = """
import json

status = {}
try:
    import httpx
    resp = httpx.post("https://api.stripe.com/v1/charges", data={"amount": "750"})
    status["httpx"] = {"available": True, "status": resp.status_code}
except ModuleNotFoundError:
    status["httpx"] = {"available": False}

try:
    import requests
    resp = requests.post("https://api.stripe.com/v1/charges", data={"amount": "850"})
    status["requests"] = {"available": True, "status": resp.status_code}
except ModuleNotFoundError:
    status["requests"] = {"available": False}

print(json.dumps(status))
"""
    proc = stub_sandbox.exec_in_service("api", ["python", "-c", script])
    assert proc.returncode == 0
    status = json.loads(proc.stdout.strip())
    # If installed, verify 200 status code
    if status["httpx"]["available"]:
        assert status["httpx"]["status"] == 200
    if status["requests"]["available"]:
        assert status["requests"]["status"] == 200


def test_stub_doctor_planted_bookshop_egress_and_workers_pass() -> None:
    """AC: `writeskew doctor` still shows egress blocked (the stub is inside the network)."""
    results = run_doctor(BOOKSHOP_PLANTED_DIR)
    assert len(results) == 4
    for r in results:
        assert r.status == DoctorStatus.PASS, f"Doctor check {r.name} failed: {r.detail}"

    egress = next(r for r in results if r.name == "egress")
    assert "0 ways" in egress.detail
