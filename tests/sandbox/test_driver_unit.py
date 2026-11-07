"""The sandbox seen from the driver container (writeskew.sandbox.driver). No Docker, no DB."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from writeskew.core.config import AuthSection, Config
from writeskew.core.interfaces import Sandbox
from writeskew.core.models import IdentityMode
from writeskew.sandbox.driver import (
    DRIVER_OUT_DIR,
    HANDOFF_FILE,
    DriverSandbox,
    write_handoff,
)
from writeskew.sandbox.guard import OutsideSandboxError

OVERRIDE = Path(__file__).parents[2] / "src/writeskew/sandbox/compose.writeskew.yml"


def host_sandbox(app_dir: Path, **changes: object) -> SimpleNamespace:
    """What write_handoff reads from a DockerSandbox that is up (values as for the bookshop)."""
    out_dir = app_dir / ".writeskew"
    values: dict[str, object] = {
        "out_dir": out_dir,
        "trace_dir": out_dir / "trace",
        "db_dsn": "postgresql+psycopg://bookshop:bookshop@db:5432/bookshop",
        "allowed_hosts": frozenset({"api", "db", "driver"}),
        "host_port": ("api", 8000),
        "base_url": "http://api:8000",
    }
    values.update(changes)
    return SimpleNamespace(**values)


def test_the_driver_reads_what_the_host_wrote(tmp_path: Path) -> None:
    path = write_handoff(host_sandbox(tmp_path))  # type: ignore[arg-type]
    assert path == tmp_path / ".writeskew" / HANDOFF_FILE

    # In the driver, <app>/.writeskew is mounted at DRIVER_OUT_DIR; here it is tmp_path.
    inner = DriverSandbox.from_handoff(tmp_path / ".writeskew")
    assert inner.db_dsn == "postgresql+psycopg://bookshop:bookshop@db:5432/bookshop"
    assert inner.host_port == ("api", 8000)
    assert inner.base_url == "http://api:8000"
    assert inner.trace_dir == tmp_path / ".writeskew" / "trace"
    assert inner.allowed_hosts == frozenset({"api", "db", "driver"})
    assert isinstance(inner, Sandbox)


@pytest.mark.parametrize(
    ("dsn", "allowed"),
    [
        pytest.param("postgresql://u:p@localhost:5432/app", ["db", "localhost"], id="localhost"),
        pytest.param("postgresql://u:p@10.0.0.5:5432/app", ["db", "10.0.0.5"], id="an IP"),
        pytest.param("postgresql://u:p@pg.example.com:5432/app", ["db"], id="outside name"),
    ],
)
def test_a_handoff_that_points_outside_the_sandbox_is_refused(
    tmp_path: Path, dsn: str, allowed: list[str]
) -> None:
    """The file sits in the app's folder, so the driver checks it again with the guard."""
    (tmp_path / HANDOFF_FILE).write_text(
        json.dumps(
            {
                "db_dsn": dsn,
                "allowed_hosts": allowed,
                "host_port": ["api", 8000],
                "base_url": "http://api:8000",
                "trace_dir": "trace",
            }
        )
    )
    with pytest.raises(OutsideSandboxError):
        DriverSandbox.from_handoff(tmp_path)


def test_a_trace_folder_the_driver_cannot_see_is_refused(tmp_path: Path) -> None:
    outside = host_sandbox(tmp_path, trace_dir=tmp_path / "elsewhere")
    with pytest.raises(ValueError, match="driver cannot see"):
        write_handoff(outside)  # type: ignore[arg-type]


def test_the_host_starts_and_stops_the_sandbox_not_the_driver(tmp_path: Path) -> None:
    write_handoff(host_sandbox(tmp_path))  # type: ignore[arg-type]
    inner = DriverSandbox.from_handoff(tmp_path / ".writeskew")
    with pytest.raises(RuntimeError, match="host"):
        inner.up()
    with pytest.raises(RuntimeError, match="host"):
        inner.down()


class _ComposeLoader(yaml.SafeLoader):
    """safe_load plus Compose's `!reset` tag (the override uses `ports: !reset []`)."""


_ComposeLoader.add_constructor("!reset", lambda loader, node: None)


def test_the_driver_out_folder_is_where_the_override_mounts_it() -> None:
    driver = yaml.load(OVERRIDE.read_text(), Loader=_ComposeLoader)["services"]["driver"]
    mount = next(v for v in driver["volumes"] if v["source"] == "${WS_OUT_DIR}")
    assert Path(mount["target"]) == DRIVER_OUT_DIR
    assert mount["read_only"] is False


def test_driver_sandbox_from_handoff_returns_auth_headers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC 1a: DriverSandbox built from a hand-off with auth returns Bearer user-<n> headers."""
    auth = AuthSection(
        header="Authorization: Bearer user-{id}",
        users="SELECT id FROM users ORDER BY id",
    )
    (tmp_path / HANDOFF_FILE).write_text(
        json.dumps(
            {
                "db_dsn": "postgresql://u:p@db:5432/app",
                "allowed_hosts": ["db"],
                "host_port": ["api", 8000],
                "base_url": "http://api:8000",
                "trace_dir": "trace",
                "auth": auth.model_dump(),
            }
        ),
        encoding="utf-8",
    )
    inner = DriverSandbox.from_handoff(tmp_path)
    assert inner.auth == auth

    # Mock fetch_users_list to return 3 users: 10, 20, 30
    monkeypatch.setattr(
        "writeskew.sandbox.identity.fetch_users_list",
        lambda sb, q: [10, 20, 30],
    )

    # same-user mode returns first user 3 times
    same = inner.identities(3, IdentityMode.SAME_USER)
    assert same == [{"Authorization": "Bearer user-10"}] * 3

    # many-users mode returns distinct users
    many = inner.identities(3, IdentityMode.MANY_USERS)
    assert many == [
        {"Authorization": "Bearer user-10"},
        {"Authorization": "Bearer user-20"},
        {"Authorization": "Bearer user-30"},
    ]


def test_handoff_roundtrip_preserves_auth(tmp_path: Path) -> None:
    """AC 1b: write_handoff -> from_handoff preserves the auth section."""
    auth = AuthSection(
        header="Authorization: Bearer user-{id}",
        users="SELECT id FROM users ORDER BY id",
    )
    cfg = Config(auth=auth)
    hs = host_sandbox(tmp_path, config=cfg)
    write_handoff(hs)  # type: ignore[arg-type]

    inner = DriverSandbox.from_handoff(tmp_path / ".writeskew")
    assert inner.auth == auth


def test_handoff_without_auth_loads_and_gives_empty_headers_and_warns(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """AC 1c: An old hand-off without auth loads, gives {} headers, and logs a warning."""
    (tmp_path / HANDOFF_FILE).write_text(
        json.dumps(
            {
                "db_dsn": "postgresql://u:p@db:5432/app",
                "allowed_hosts": ["db"],
                "host_port": ["api", 8000],
                "base_url": "http://api:8000",
                "trace_dir": "trace",
            }
        ),
        encoding="utf-8",
    )
    inner = DriverSandbox.from_handoff(tmp_path)
    assert inner.auth is None

    import logging

    with caplog.at_level(logging.WARNING, logger="writeskew.sandbox.identity"):
        headers = inner.identities(3, IdentityMode.SAME_USER)

    assert headers == [{}, {}, {}]
    assert "Sending request copies WITHOUT credentials" in caplog.text
    assert "[auth]" in caplog.text
