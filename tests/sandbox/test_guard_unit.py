"""Unit tests for DSN sandbox guard (assert_inside_sandbox and connect).

Runs without Docker daemon (-m "not docker").
"""

from __future__ import annotations

from typing import Any

import pytest
import yaml

from writeskew.sandbox.guard import OutsideSandboxError, assert_inside_sandbox

MOCK_COMPOSE_CONFIG: dict[str, Any] = {
    "networks": {
        "ws_sandbox": {"internal": True},
        "external_net": {"internal": False},
    },
    "services": {
        "api": {"networks": ["ws_sandbox"]},
        "db": {"networks": ["ws_sandbox"]},
        "driver": {"networks": ["ws_sandbox"]},
        "outside_svc": {"networks": ["external_net"]},
    },
}


@pytest.mark.parametrize(
    "valid_dsn",
    [
        "postgresql://db/app",
        "postgresql://bookshop:secret@db:5432/bookshop",
        "postgresql+psycopg://bookshop:secret@db:5432/bookshop?sslmode=disable",
        "host=db port=5432 dbname=bookshop",
        "host=db user=bookshop password=secret dbname=bookshop sslmode=prefer",
        "host=db,db dbname=bookshop",
        "postgresql://db:5432/app",
    ],
)
def test_guard_accepts_valid_sandbox_dsn(valid_dsn: str) -> None:
    """Ensure internal sandbox service DSNs in URL and keyword forms are accepted."""
    assert_inside_sandbox(valid_dsn, MOCK_COMPOSE_CONFIG)


@pytest.mark.parametrize(
    ("invalid_dsn", "reason"),
    [
        ("postgresql://localhost/app", "localhost"),
        ("postgresql://127.0.0.1/app", "IPv4 loopback"),
        ("host=::1 dbname=app", "IPv6 loopback"),
        ("postgresql://[::1]/app", "IPv6 loopback brackets"),
        ("postgresql://db.example.com/app", "external domain"),
        ("postgresql://10.0.0.5/app", "private IP address"),
        ("postgresql:///app", "missing host in URL"),
        ("dbname=app", "missing host in keyword form"),
        ("postgresql://db/app?host=evil.com", "smuggled query host"),
        ("postgresql://evil.com/app?host=db", "smuggled netloc vs query host"),
        ("postgresql://db@evil.com/app", "userinfo trick with external host"),
        ("host=db hostaddr=10.0.0.1 dbname=app", "hostaddr parameter"),
        ("service=myservice dbname=app", "service parameter"),
        ("host=/var/run/postgresql dbname=app", "unix domain socket path"),
        ("host=db,evil.com dbname=app", "comma-separated with external host"),
        ("postgresql://outside_svc/app", "service not on internal network"),
        ("postgresql://DB/app", "uppercase service name variant"),
        ("postgresql://db./app", "trailing-dot variant"),
        ("not_a_valid_dsn :::", "malformed connection string"),
    ],
)
def test_guard_refuses_outside_dsn(invalid_dsn: str, reason: str) -> None:
    """Ensure any connection targeting outside the sandbox is refused with OutsideSandboxError."""
    with pytest.raises(OutsideSandboxError):
        assert_inside_sandbox(invalid_dsn, MOCK_COMPOSE_CONFIG)


def test_guard_against_real_planted_app_compose_config() -> None:
    """Verify guard accepts 'db' against the real compose config of bookshop/planted."""
    from writeskew.sandbox.compose import DockerSandbox

    sandbox = DockerSandbox("racebench/apps/bookshop/planted")
    compose_cfg: dict[str, Any]
    try:
        compose_cfg = sandbox._compose_config()
    except Exception:
        # Construct merged config from files if Docker daemon is not accessible
        class ResetLoader(yaml.SafeLoader):
            pass

        ResetLoader.add_constructor("!reset", lambda loader, node: loader.construct_sequence(node))

        with open("racebench/apps/bookshop/planted/docker-compose.yml", encoding="utf-8") as f:
            app_data = yaml.load(f, Loader=ResetLoader)
        with open("src/writeskew/sandbox/compose.writeskew.yml", encoding="utf-8") as f:
            override_data = yaml.load(f, Loader=ResetLoader)

        compose_cfg = {
            "networks": override_data.get("networks", {}),
            "services": {
                **app_data.get("services", {}),
                **override_data.get("services", {}),
            },
        }

    # Internal network must be present and 'db' must be accepted
    assert_inside_sandbox("postgresql://bookshop:bookshop@db:5432/bookshop", compose_cfg)
    assert_inside_sandbox("postgresql+psycopg://bookshop:bookshop@db:5432/bookshop", compose_cfg)

    # Refuse outside target with real compose config
    with pytest.raises(OutsideSandboxError):
        assert_inside_sandbox("postgresql://localhost:5432/bookshop", compose_cfg)


@pytest.mark.parametrize(
    "ip_or_numeric_host",
    [
        "10.0.0.5",
        "127.0.0.1",
        "localhost",
        "192.168.1.10",
        "2130706433",
        "0x7f000001",
        "127.1",
    ],
)
@pytest.mark.parametrize("form", ["url", "keyword"])
def test_guard_refuses_ip_or_numeric_services_even_if_in_compose(
    ip_or_numeric_host: str, form: str
) -> None:
    """Security test: guard must refuse IP, numeric, and localhost hosts even if

    a compose service on the internal sandbox network is named that way.
    """
    cfg: dict[str, Any] = {
        "networks": {"ws_sandbox": {"internal": True}},
        "services": {
            ip_or_numeric_host: {"networks": ["ws_sandbox"]},
        },
    }
    dsn = (
        f"postgresql://{ip_or_numeric_host}/app"
        if form == "url"
        else f"host={ip_or_numeric_host} dbname=app"
    )
    with pytest.raises(OutsideSandboxError):
        assert_inside_sandbox(dsn, cfg)


def test_assert_inside_sandbox_requires_exactly_one_arg() -> None:
    """Either compose_config or allowed_hosts must be given, never neither or both."""
    with pytest.raises(ValueError, match="Exactly one of compose_config or allowed_hosts"):
        assert_inside_sandbox("postgresql://db/app")

    with pytest.raises(ValueError, match="Exactly one of compose_config or allowed_hosts"):
        assert_inside_sandbox(
            "postgresql://db/app",
            compose_config=MOCK_COMPOSE_CONFIG,
            allowed_hosts=frozenset({"db"}),
        )


def test_allowed_services_excludes_ips_and_localhost() -> None:
    """allowed_services extracts internal services while stripping localhost and numeric/IP."""
    from writeskew.sandbox.guard import allowed_services

    cfg: dict[str, Any] = {
        "networks": {"ws_internal": {"internal": True}},
        "services": {
            "api": {"networks": ["ws_internal"]},
            "db": {"networks": ["ws_internal"]},
            "driver": {"networks": ["ws_internal"]},
            "localhost": {"networks": ["ws_internal"]},
            "10.0.0.5": {"networks": ["ws_internal"]},
            "127.1": {"networks": ["ws_internal"]},
            "0x7f000001": {"networks": ["ws_internal"]},
            "outside": {"networks": ["other_net"]},
        },
    }
    services = allowed_services(cfg)
    assert services == frozenset({"api", "db", "driver"})


def test_guard_with_allowed_hosts_acceptance_and_refusal() -> None:
    """allowed_hosts behaves identically to compose_config and still refuses IP/localhost."""
    # Acceptance
    assert_inside_sandbox("postgresql://db/app", allowed_hosts=frozenset({"db", "api"}))

    # Refusal of outside host
    with pytest.raises(OutsideSandboxError):
        assert_inside_sandbox("postgresql://external/app", allowed_hosts=frozenset({"db"}))

    # Refusal of IP, numeric, or localhost even if someone injected them into allowed_hosts
    dirty_allowed = frozenset({"db", "10.0.0.5", "127.0.0.1", "localhost", "127.1", "0x7f000001"})
    for bad_host in ["10.0.0.5", "127.0.0.1", "localhost", "127.1", "0x7f000001"]:
        with pytest.raises(OutsideSandboxError):
            assert_inside_sandbox(f"postgresql://{bad_host}/app", allowed_hosts=dirty_allowed)


def test_guard_connect_with_allowed_hosts_makes_no_subprocess_calls(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Calling connect(dsn, allowed_hosts=...) makes ZERO subprocess calls."""
    import subprocess
    from unittest.mock import MagicMock

    from writeskew.sandbox.guard import connect

    mock_run = MagicMock()
    monkeypatch.setattr(subprocess, "run", mock_run)

    mock_psycopg_connect = MagicMock()
    monkeypatch.setattr("psycopg.connect", mock_psycopg_connect)

    conn = connect("postgresql://db/app", allowed_hosts=frozenset({"db"}))
    assert conn == mock_psycopg_connect.return_value
    mock_run.assert_not_called()
    mock_psycopg_connect.assert_called_once()
