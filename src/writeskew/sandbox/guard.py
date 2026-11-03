"""DSN Sandbox Guard (FR-7, S1-B-03).

Ensures database connections only target services inside this Compose project
attached to the internal sandbox network. Refuses any connection to localhost,
IP addresses, external hostnames, unix sockets, or smuggled hosts.
"""

from __future__ import annotations

import ipaddress
import re
import urllib.parse
from typing import Any

import psycopg
import psycopg.conninfo


class OutsideSandboxError(ValueError):
    """Raised when a database connection string points outside the sandbox."""


def _get_allowed_sandbox_services(compose_config: dict[str, Any]) -> set[str]:
    """Find all service names in compose_config attached to an internal network."""
    internal_networks = {
        net_name
        for net_name, net_cfg in compose_config.get("networks", {}).items()
        if isinstance(net_cfg, dict) and net_cfg.get("internal") is True
    }
    allowed = set()
    for sname, sdata in compose_config.get("services", {}).items():
        s_nets = sdata.get("networks") or []
        net_names = set(s_nets.keys() if isinstance(s_nets, dict) else s_nets)
        if net_names & internal_networks:
            allowed.add(sname)
    return allowed


def _clean_dsn_scheme(dsn: str) -> str:
    """Strip +driver suffix from URI scheme (e.g. postgresql+psycopg:// -> postgresql://)."""
    return re.sub(r"^([a-zA-Z0-9_-]+)\+[a-zA-Z0-9_-]+://", r"\1://", dsn)


def assert_inside_sandbox(dsn: str, compose_config: dict[str, Any]) -> None:
    """Verify that a DSN points strictly to an internal sandbox service in compose_config.

    Raises OutsideSandboxError if:
      - host is missing or empty
      - host is localhost or an IP address (v4 or v6)
      - host is a unix domain socket path or contains '/'
      - hostaddr is specified
      - service= is specified
      - host has trailing dots or casing variations
      - query parameters smuggle a conflicting host (?host=...)
      - host is not an allowed service attached to an internal network in compose_config
      - DSN is malformed
    """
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

    allowed_services = _get_allowed_sandbox_services(compose_config)
    if not allowed_services:
        raise OutsideSandboxError("No internal sandbox services found in compose configuration")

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

        # IP addresses (v4 and v6)
        h_clean_ip = h.strip("[]")
        try:
            ipaddress.ip_address(h_clean_ip)
            raise OutsideSandboxError(
                f"IP address '{h}' is forbidden; only sandbox service names are allowed"
            )
        except ValueError:
            pass

        # Trailing dot
        if h.endswith("."):
            raise OutsideSandboxError(
                f"Host '{h}' has trailing dot; must be exact service name without trailing dots"
            )

        # Casing check (must match exactly)
        if h not in allowed_services:
            if h.lower() in allowed_services:
                raise OutsideSandboxError(
                    f"Host '{h}' has incorrect casing; must match exact service name '{h.lower()}'"
                )
            allowed_sorted = sorted(allowed_services)
            raise OutsideSandboxError(
                f"Host '{h}' is not an allowed service on the internal sandbox network "
                f"(allowed: {allowed_sorted})"
            )


def connect(dsn: str, compose_config: dict[str, Any], **kwargs: Any) -> psycopg.Connection:
    """Open a psycopg connection after asserting the DSN points inside the sandbox."""
    clean_dsn = _clean_dsn_scheme(dsn.strip())
    assert_inside_sandbox(clean_dsn, compose_config)
    return psycopg.connect(clean_dsn, **kwargs)
