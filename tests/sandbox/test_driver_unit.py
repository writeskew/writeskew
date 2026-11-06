"""The sandbox seen from the driver container (writeskew.sandbox.driver). No Docker, no DB."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from writeskew.core.interfaces import Sandbox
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
