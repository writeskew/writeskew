"""DSN Sandbox Guard (FR-7, S1-B-03).

Ensures database connections only target services inside this Compose project
attached to the internal sandbox network. Refuses any connection to localhost,
IP addresses, external hostnames, unix sockets, or smuggled hosts.
"""

from __future__ import annotations

import ipaddress
import re
import socket
import urllib.parse
from collections.abc import Iterable
from typing import Any

import psycopg
import psycopg.conninfo


class OutsideSandboxError(ValueError):
    """Raised when a database connection string points outside the sandbox."""


def _is_ip_or_numeric_host(host: str) -> bool:
    """Check if host is an IPv4/IPv6 address or numeric form that libc could resolve as IP.

    Covers:
      - Standard IPv4 / IPv6 addresses via ipaddress.ip_address
      - Legacy inet_aton forms (shorthand 127.1, octal, hex 0x7f000001, integer 2130706433)
      - Purely numeric / hex strings
    """
    h_clean = host.strip("[]")
    if not h_clean:
        return False

    # Standard IP address parsing
    try:
        ipaddress.ip_address(h_clean)
        return True
    except ValueError:
        pass

    # socket.inet_aton parses legacy libc numeric IPv4 formats (127.1, 2130706433, 0x7f000001)
    try:
        socket.inet_aton(h_clean)
        return True
    except (OSError, ValueError):
        pass

    # Pure integer or hex numbers
    return bool(re.fullmatch(r"(?:0x[0-9a-fA-F]+|\d+)", h_clean))


def allowed_services(compose_config: dict[str, Any]) -> frozenset[str]:
    """Find all service names in compose_config attached to an internal network.

    Services with IP-like, numeric, or 'localhost' names are excluded even if
    present in the compose file.

    In the driver container (S1-D-01), Docker is not available. The host computes
    this allowed_hosts set using `sandbox.allowed_hosts` and passes it to the driver
    environment (e.g. serialized as JSON in an environment variable). The driver
    passes `allowed_hosts` to `connect()` or `assert_inside_sandbox()` without needing
    the Docker CLI.
    """
    internal_networks = {
        net_name
        for net_name, net_cfg in compose_config.get("networks", {}).items()
        if isinstance(net_cfg, dict) and net_cfg.get("internal") is True
    }
    allowed: set[str] = set()
    for sname, sdata in compose_config.get("services", {}).items():
        if not isinstance(sdata, dict):
            continue
        s_nets = sdata.get("networks") or []
        net_names = set(s_nets.keys() if isinstance(s_nets, dict) else s_nets)
        if net_names & internal_networks:
            # Exclude localhost and IP-like names
            if sname.lower() == "localhost" or _is_ip_or_numeric_host(sname):
                continue
            allowed.add(sname)
    return frozenset(allowed)


def _clean_dsn_scheme(dsn: str) -> str:
    """Strip +driver suffix from URI scheme (e.g. postgresql+psycopg:// -> postgresql://)."""
    return re.sub(r"^([a-zA-Z0-9_-]+)\+[a-zA-Z0-9_-]+://", r"\1://", dsn)


def assert_inside_sandbox(
    dsn: str,
    compose_config: dict[str, Any] | None = None,
    *,
    allowed_hosts: Iterable[str] | frozenset[str] | None = None,
) -> None:
    """Verify that a DSN points strictly to an internal sandbox service.

    Exactly one of compose_config or allowed_hosts must be given.

    In the driver container (S1-D-01), where Docker is not installed, the host passes
    the precomputed allowed_hosts (via DockerSandbox.allowed_hosts) to the driver
    process. This avoids invoking `docker compose config` inside the container.
    Even when allowed_hosts is supplied directly, IP addresses, numeric hosts,
    and 'localhost' are strictly refused.

    Raises OutsideSandboxError if:
      - host is missing or empty
      - host is localhost or an IP address (v4 or v6, or libc numeric form)
      - host is a unix domain socket path or contains '/'
      - hostaddr is specified
      - service= is specified
      - host has trailing dots or casing variations
      - query parameters smuggle a conflicting host (?host=...)
      - host is not an allowed service on the internal sandbox network
      - DSN is malformed
    """
    if (compose_config is None and allowed_hosts is None) or (
        compose_config is not None and allowed_hosts is not None
    ):
        raise ValueError("Exactly one of compose_config or allowed_hosts must be provided")

    if not isinstance(dsn, str) or not dsn.strip():
        raise OutsideSandboxError("Database connection string cannot be empty")

    # Check for service= keyword or parameter (refuse external pg_service definitions)
    if re.search(r"(?:^|[&?;\s])service\s*=", dsn, re.IGNORECASE):
        raise OutsideSandboxError(
            "service= is forbidden: external service definitions are not allowed"
        )

    clean_dsn = _clean_dsn_scheme(dsn.strip())

    # Check for URL scheme validity if URL form
    if "://" in clean_dsn:
        parsed_url = urllib.parse.urlsplit(clean_dsn)
        if parsed_url.scheme.lower() not in {"postgresql", "postgres"}:
            raise OutsideSandboxError(f"Unsupported database scheme: {parsed_url.scheme}")

        # Check for host smuggling via query params (?host=...)
        q_params = urllib.parse.parse_qs(parsed_url.query)
        if "host" in q_params:
            for q_h in q_params["host"]:
                if parsed_url.hostname and q_h != parsed_url.hostname:
                    raise OutsideSandboxError(
                        f"Host smuggling detected: query host '{q_h}' "
                        f"conflicts with netloc host '{parsed_url.hostname}'"
                    )

    # Parse DSN using libpq's rules via psycopg.conninfo
    try:
        conninfo = psycopg.conninfo.conninfo_to_dict(clean_dsn)
    except Exception as err:
        raise OutsideSandboxError(f"Malformed database connection string: {err}") from err

    if "service" in conninfo:
        raise OutsideSandboxError(
            "service= is forbidden: external service definitions are not allowed"
        )

    if "hostaddr" in conninfo:
        raise OutsideSandboxError("hostaddr is forbidden: direct IP routing is not allowed")

    raw_host = conninfo.get("host")
    if not raw_host or not raw_host.strip():
        raise OutsideSandboxError(
            "Database connection string has no host specified (fallback to localhost is forbidden)"
        )

    if compose_config is not None:
        allowed = allowed_services(compose_config)
    else:
        assert allowed_hosts is not None
        allowed = frozenset(allowed_hosts)

    if not allowed:
        raise OutsideSandboxError("No internal sandbox services found or allowed")

    # Handle multiple / comma-separated hosts (all must be allowed)
    hosts = [h.strip() for h in raw_host.split(",")]
    for h in hosts:
        if not h:
            raise OutsideSandboxError("Empty host component in database connection string")

        # Unix domain socket
        if h.startswith(("/", ".")) or "/" in h:
            raise OutsideSandboxError(f"Unix domain socket host '{h}' is outside the sandbox")

        # Localhost
        if h.lower() == "localhost":
            raise OutsideSandboxError("Host 'localhost' is outside the sandbox network")

        # IP addresses (v4 and v6) and numeric addresses
        if _is_ip_or_numeric_host(h):
            raise OutsideSandboxError(
                f"IP address or numeric host '{h}' is forbidden; "
                "only sandbox service names are allowed"
            )

        # Trailing dot
        if h.endswith("."):
            raise OutsideSandboxError(
                f"Host '{h}' has trailing dot; must be exact service name without trailing dots"
            )

        # Casing check (must match exactly)
        if h not in allowed:
            if h.lower() in allowed:
                raise OutsideSandboxError(
                    f"Host '{h}' has incorrect casing; must match exact service name '{h.lower()}'"
                )
            allowed_sorted = sorted(allowed)
            raise OutsideSandboxError(
                f"Host '{h}' is not an allowed service on the internal sandbox network "
                f"(allowed: {allowed_sorted})"
            )


def connect(
    dsn: str,
    compose_config: dict[str, Any] | None = None,
    *,
    allowed_hosts: Iterable[str] | frozenset[str] | None = None,
    **kwargs: Any,
) -> psycopg.Connection:
    """Open a psycopg connection after asserting the DSN points inside the sandbox.

    Exactly one of compose_config or allowed_hosts must be given.

    In the driver container (S1-D-01), the host computes sandbox.allowed_hosts and
    passes it into the driver container, allowing the driver to establish safe database
    connections without requiring Docker CLI access.
    """
    clean_dsn = _clean_dsn_scheme(dsn.strip())
    assert_inside_sandbox(clean_dsn, compose_config=compose_config, allowed_hosts=allowed_hosts)
    return psycopg.connect(clean_dsn, **kwargs)
