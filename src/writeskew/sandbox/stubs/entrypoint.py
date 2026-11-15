"""Container entrypoint for the writeskew third-party stub server (S3-B-01).

Generates ephemeral sandbox-only CA and leaf certificates using OpenSSL CLI,
writes trusted bundles to the shared CA volume atomically, and starts the
HTTPS stub listener (port 443) and control HTTP listener (port 9000).
"""

from __future__ import annotations

import contextlib
import os
import secrets
import signal
import ssl
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

try:
    from .server import (
        StubState,
        make_control_server,
        make_main_server,
    )
except (ImportError, ValueError):
    from server import (  # type: ignore[no-redef]
        StubState,
        make_control_server,
        make_main_server,
    )

_DOMAINS = "DNS:api.stripe.com, DNS:api.razorpay.com, DNS:api.sendgrid.com, DNS:api.twilio.com"
LEAF_EXT_CONTENT = (
    "basicConstraints = critical, CA:FALSE\n"
    "keyUsage = critical, digitalSignature, keyEncipherment\n"
    "extendedKeyUsage = serverAuth\n"
    "subjectKeyIdentifier = hash\n"
    "authorityKeyIdentifier = keyid, issuer\n"
    f"subjectAltName = {_DOMAINS}\n"
)


def build_ca_cmd(key_path: str, crt_path: str, cn: str, days: int = 2) -> list[str]:
    """Build openssl command list for generating sandbox CA."""
    return [
        "openssl",
        "req",
        "-x509",
        "-new",
        "-newkey",
        "ec",
        "-pkeyopt",
        "ec_paramgen_curve:prime256v1",
        "-nodes",
        "-keyout",
        key_path,
        "-out",
        crt_path,
        "-days",
        str(days),
        "-subj",
        f"/CN={cn}",
        "-addext",
        "basicConstraints=critical,CA:TRUE,pathlen:0",
        "-addext",
        "keyUsage=critical,keyCertSign,cRLSign",
        "-addext",
        "subjectKeyIdentifier=hash",
        "-addext",
        (
            "nameConstraints=critical,"
            "permitted;DNS:api.stripe.com,"
            "permitted;DNS:api.razorpay.com,"
            "permitted;DNS:api.sendgrid.com,"
            "permitted;DNS:api.twilio.com"
        ),
    ]


def build_leaf_csr_cmd(key_path: str, csr_path: str, cn: str = "api.stripe.com") -> list[str]:
    """Build openssl command list for generating leaf key and CSR."""
    return [
        "openssl",
        "req",
        "-new",
        "-newkey",
        "ec",
        "-pkeyopt",
        "ec_paramgen_curve:prime256v1",
        "-nodes",
        "-keyout",
        key_path,
        "-out",
        csr_path,
        "-subj",
        f"/CN={cn}",
    ]


def build_leaf_sign_cmd(
    csr_path: str,
    ca_crt_path: str,
    ca_key_path: str,
    leaf_crt_path: str,
    ext_path: str,
    days: int = 2,
) -> list[str]:
    """Build openssl command list for signing leaf certificate with sandbox CA."""
    return [
        "openssl",
        "x509",
        "-req",
        "-in",
        csr_path,
        "-CA",
        ca_crt_path,
        "-CAkey",
        ca_key_path,
        "-CAcreateserial",
        "-out",
        leaf_crt_path,
        "-days",
        str(days),
        "-extfile",
        ext_path,
    ]


def atomic_write(target_path: Path, data: bytes, mode: int = 0o644) -> None:
    """Atomically write data to target_path with the specified file mode."""
    target_path = Path(target_path)
    target_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target_path.with_name(f".{target_path.name}.tmp.{secrets.token_hex(4)}")
    try:
        tmp_path.write_bytes(data)
        if hasattr(os, "chmod"):
            with contextlib.suppress(OSError):
                tmp_path.chmod(mode)
        tmp_path.replace(target_path)
    finally:
        if tmp_path.exists():
            with contextlib.suppress(OSError):
                tmp_path.unlink()


def prepare_certificates(
    work_dir: Path,
    ca_dir: Path,
    system_bundle_path: Path = Path("/etc/ssl/certs/ca-certificates.crt"),
    runner: Any = subprocess.run,
) -> tuple[Path, Path]:
    """Generate CA and leaf certs in work_dir, write ca.crt and ca-bundle.crt to ca_dir.

    Returns (leaf_crt_path, leaf_key_path).
    """
    work_dir.mkdir(parents=True, exist_ok=True)
    ca_dir.mkdir(parents=True, exist_ok=True)
    if hasattr(os, "chmod"):
        with contextlib.suppress(OSError):
            ca_dir.chmod(0o755)

    ca_key = work_dir / "ca.key"
    ca_crt = work_dir / "ca.crt"
    cn = f"Writeskew Sandbox CA {secrets.token_hex(4)}"

    # 1. Generate sandbox CA
    runner(build_ca_cmd(str(ca_key), str(ca_crt), cn), check=True, capture_output=True)

    # 2. Generate leaf CSR and key
    leaf_key = work_dir / "leaf.key"
    leaf_csr = work_dir / "leaf.csr"
    runner(build_leaf_csr_cmd(str(leaf_key), str(leaf_csr)), check=True, capture_output=True)

    # 3. Write leaf extensions file
    leaf_ext = work_dir / "leaf.ext"
    leaf_ext.write_text(LEAF_EXT_CONTENT, encoding="utf-8")

    # 4. Sign leaf certificate with sandbox CA
    leaf_crt = work_dir / "leaf.crt"
    runner(
        build_leaf_sign_cmd(str(leaf_csr), str(ca_crt), str(ca_key), str(leaf_crt), str(leaf_ext)),
        check=True,
        capture_output=True,
    )

    # 5. Build combined ca-bundle.crt (system CAs + sandbox CA)
    ca_bytes = ca_crt.read_bytes()
    if system_bundle_path.is_file():
        system_bytes = system_bundle_path.read_bytes()
        combined_bundle = system_bytes.rstrip(b"\n") + b"\n\n" + ca_bytes
    else:
        combined_bundle = ca_bytes

    # 6. Atomically write ONLY ca.crt and ca-bundle.crt to ca_dir with mode 0644
    atomic_write(ca_dir / "ca.crt", ca_bytes, mode=0o644)
    atomic_write(ca_dir / "ca-bundle.crt", combined_bundle, mode=0o644)

    return leaf_crt, leaf_key


def main() -> None:
    token = os.environ.get("WS_STUB_TOKEN")
    if not token or not token.strip():
        sys.stderr.write("ERROR: WS_STUB_TOKEN environment variable is required\n")
        sys.exit(1)

    work_dir = Path("/tmp/keys")
    ca_dir = Path("/ca")
    sys_bundle = Path("/etc/ssl/certs/ca-certificates.crt")

    leaf_crt, leaf_key = prepare_certificates(work_dir, ca_dir, sys_bundle)

    tls_context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    tls_context.load_cert_chain(certfile=str(leaf_crt), keyfile=str(leaf_key))

    state = StubState()
    main_server = make_main_server("0.0.0.0", 443, state, tls_context=tls_context)
    control_server = make_control_server("0.0.0.0", 9000, state, token=token.strip())

    stop_event = threading.Event()

    def shutdown(signum: int, frame: Any) -> None:
        stop_event.set()
        threading.Thread(target=main_server.shutdown, daemon=True).start()
        threading.Thread(target=control_server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)

    control_thread = threading.Thread(target=control_server.serve_forever, daemon=True)
    control_thread.start()

    sys.stdout.write("writeskew stubs server ready (443 HTTPS, 9000 Control)\n")
    sys.stdout.flush()

    try:
        main_server.serve_forever()
    finally:
        control_server.server_close()
        main_server.server_close()


if __name__ == "__main__":
    main()
