"""Unit tests for DockerSandbox (no Docker daemon required)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from writeskew.core.interfaces import Sandbox
from writeskew.core.models import IdentityMode, SeedPlan
from writeskew.sandbox.compose import (
    DockerSandbox,
    compute_project_name,
    extract_dsn_from_compose_json,
    normalize_dsn,
)


def test_project_naming_format_and_determinism(tmp_path: Path) -> None:
    app_dir = tmp_path / "BookShopApp"
    app_dir.mkdir()

    name1 = compute_project_name(app_dir)
    name2 = compute_project_name(app_dir)
    assert name1 == name2, "Project name must be deterministic for the same path"

    # Must follow ws-<dirname>-<hash6> format
    assert name1.startswith("ws-bookshopapp-")
    match = re.match(r"^ws-[a-z0-9_-]+-([0-9a-f]{6})$", name1)
    assert match is not None, f"Expected 6 hex chars at end, got {name1}"

    # Different paths must produce different hashes
    other_dir = tmp_path / "OtherApp"
    other_dir.mkdir()
    name_other = compute_project_name(other_dir)
    assert name_other != name1


def test_dsn_normalization() -> None:
    cases = [
        (
            "postgresql+psycopg://bookshop:bookshop@db:5432/bookshop",
            "postgresql://bookshop:bookshop@db:5432/bookshop",
        ),
        (
            "postgresql+psycopg2://user:secret@localhost:5432/mydb",
            "postgresql://user:secret@localhost:5432/mydb",
        ),
        (
            "postgresql+asyncpg://app:app@postgres:5432/appdb",
            "postgresql://app:app@postgres:5432/appdb",
        ),
        (
            "postgresql://already:standard@db:5432/bookshop",
            "postgresql://already:standard@db:5432/bookshop",
        ),
    ]
    for raw, expected in cases:
        assert normalize_dsn(raw) == expected


def test_extract_dsn_from_compose_json() -> None:
    # Dict environment
    data_dict = {
        "services": {
            "api": {
                "environment": {
                    "DATABASE_URL": "postgresql+psycopg://u:p@db:5432/d",
                    "OTHER_VAR": "value",
                }
            }
        }
    }
    assert extract_dsn_from_compose_json(data_dict, "api") == "postgresql://u:p@db:5432/d"

    # List environment
    data_list = {
        "services": {
            "api": {
                "environment": [
                    "OTHER_VAR=value",
                    "DATABASE_URL=postgresql+psycopg://u:p@db:5432/d",
                ]
            }
        }
    }
    assert extract_dsn_from_compose_json(data_list, "api") == "postgresql://u:p@db:5432/d"


def test_missing_database_url_raises() -> None:
    # Missing service
    with pytest.raises(ValueError, match="Service 'web' not found"):
        extract_dsn_from_compose_json({"services": {"api": {}}}, "web")

    # Missing DATABASE_URL in environment dict
    with pytest.raises(ValueError, match="DATABASE_URL not found"):
        extract_dsn_from_compose_json({"services": {"api": {"environment": {"OTHER": "1"}}}}, "api")

    # Missing DATABASE_URL in environment list
    with pytest.raises(ValueError, match="DATABASE_URL not found"):
        extract_dsn_from_compose_json({"services": {"api": {"environment": ["OTHER=1"]}}}, "api")

    # None environment
    with pytest.raises(ValueError, match="DATABASE_URL not found"):
        extract_dsn_from_compose_json({"services": {"api": {"environment": None}}}, "api")


def test_sandbox_runtime_checkable() -> None:
    sandbox = DockerSandbox("racebench/apps/bookshop/planted")
    assert isinstance(sandbox, Sandbox), "DockerSandbox must satisfy Sandbox protocol"

    assert sandbox.base_url == "http://api:8000"
    assert sandbox.host_port == ("api", 8000)
    assert sandbox.trace_dir.name == "trace"

    assert callable(sandbox.snapshot)
    assert callable(sandbox.restore)

    with pytest.raises(NotImplementedError, match="S1-B-04"):
        sandbox.seed(SeedPlan())

    with pytest.raises(NotImplementedError, match="S1-B-04"):
        sandbox.identities(2, IdentityMode.SAME_USER)

    with pytest.raises(NotImplementedError, match="S3-B-01"):
        sandbox.stub_calls()


def test_detect_app_env_compose_pythonpath(tmp_path: Path) -> None:
    """Compose environment sets PYTHONPATH (dict and list forms); original entries kept."""
    # (a) Dict form
    app_dir1 = tmp_path / "app1"
    app_dir1.mkdir()
    compose_yaml1 = (
        "services:\n"
        "  api:\n"
        "    working_dir: /custom/work\n"
        "    environment:\n"
        "      PYTHONPATH: /app/custom:/extra/lib\n"
    )
    (app_dir1 / "docker-compose.yml").write_text(compose_yaml1, encoding="utf-8")
    sb1 = DockerSandbox(app_dir1)
    pp1, wd1 = sb1._detect_app_env()
    assert pp1 == "/app/custom:/extra/lib:/writeskew/agent"
    assert wd1 == "/custom/work"
    assert sb1._compose_env()["WS_APP_PYTHONPATH"] == "/app/custom:/extra/lib:/writeskew/agent"
    assert sb1._compose_env()["WS_APP_ROOT"] == "/custom/work"

    # List form
    app_dir2 = tmp_path / "app2"
    app_dir2.mkdir()
    compose_yaml2 = (
        "services:\n  api:\n    environment:\n      - PYTHONPATH=/list/path\n      - OTHER=1\n"
    )
    (app_dir2 / "docker-compose.yml").write_text(compose_yaml2, encoding="utf-8")
    sb2 = DockerSandbox(app_dir2)
    pp2, wd2 = sb2._detect_app_env()
    assert pp2 == "/list/path:/writeskew/agent"
    assert wd2 == "/app"


def test_detect_app_env_dockerfile_pythonpath(tmp_path: Path) -> None:
    """Dockerfile sets ENV PYTHONPATH; original entry kept and /writeskew/agent appended."""
    app_dir = tmp_path / "app_df"
    app_dir.mkdir()
    (app_dir / "docker-compose.yml").write_text(
        "services:\n  api:\n    build: .\n",
        encoding="utf-8",
    )
    (app_dir / "Dockerfile").write_text(
        "FROM python:3.12-slim\nWORKDIR /srv/myapp\nENV PYTHONPATH=/opt/mypkg\n",
        encoding="utf-8",
    )
    sb = DockerSandbox(app_dir)
    pp, wd = sb._detect_app_env()
    assert pp == "/opt/mypkg:/writeskew/agent"
    assert wd == "/srv/myapp"
    assert sb._compose_env()["WS_APP_PYTHONPATH"] == "/opt/mypkg:/writeskew/agent"
    assert sb._compose_env()["WS_APP_ROOT"] == "/srv/myapp"


def test_detect_app_env_no_pythonpath(tmp_path: Path) -> None:
    """App with no PYTHONPATH defaults to /writeskew/agent without replacing."""
    app_dir = tmp_path / "app_no_pp"
    app_dir.mkdir()
    (app_dir / "docker-compose.yml").write_text(
        "services:\n  api:\n    image: python:3.12-slim\n",
        encoding="utf-8",
    )
    sb = DockerSandbox(app_dir)
    pp, wd = sb._detect_app_env()
    assert pp == "/writeskew/agent"
    assert wd == "/app"
    assert sb._compose_env()["WS_APP_PYTHONPATH"] == "/writeskew/agent"
    assert sb._compose_env()["WS_APP_ROOT"] == "/app"


def test_detect_app_env_resilience(tmp_path: Path) -> None:
    """Malformed compose file or missing files never raise and return safe defaults."""
    # Malformed YAML compose file
    app_malformed = tmp_path / "app_malformed"
    app_malformed.mkdir()
    (app_malformed / "docker-compose.yml").write_text(
        "::: invalid unparseable yaml {{{",
        encoding="utf-8",
    )
    sb_mal = DockerSandbox(app_malformed)
    pp_mal, wd_mal = sb_mal._detect_app_env()
    assert pp_mal == "/writeskew/agent"
    assert wd_mal == "/app"
    assert sb_mal._compose_env()["WS_APP_PYTHONPATH"] == "/writeskew/agent"
    assert sb_mal._compose_env()["WS_APP_ROOT"] == "/app"

    # Completely missing compose file and missing Dockerfile
    app_empty = tmp_path / "app_empty"
    app_empty.mkdir()
    sb_empty = DockerSandbox(app_empty)
    pp_empty, wd_empty = sb_empty._detect_app_env()
    assert pp_empty == "/writeskew/agent"
    assert wd_empty == "/app"


def test_sandbox_allowed_hosts_and_connect_caching(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """allowed_hosts is computed once, cached, and reused by connect()."""
    import subprocess
    from unittest.mock import MagicMock

    import psycopg

    sandbox = DockerSandbox("racebench/apps/bookshop/planted")
    mock_compose_cfg = MagicMock(
        return_value={
            "networks": {"ws_sandbox": {"internal": True}},
            "services": {
                "api": {
                    "networks": ["ws_sandbox"],
                    "environment": ["DATABASE_URL=postgresql://u:p@db:5432/bookshop"],
                },
                "db": {"networks": ["ws_sandbox"]},
                "driver": {"networks": ["ws_sandbox"]},
                "10.0.0.5": {"networks": ["ws_sandbox"]},  # Should be excluded
            },
        }
    )
    monkeypatch.setattr(sandbox, "_compose_config", mock_compose_cfg)

    mock_psycopg_connect = MagicMock()
    monkeypatch.setattr(psycopg, "connect", mock_psycopg_connect)

    mock_subproc = MagicMock()
    monkeypatch.setattr(subprocess, "run", mock_subproc)

    # First call: computes and caches allowed_hosts
    hosts = sandbox.allowed_hosts
    assert hosts == frozenset({"api", "db", "driver"})
    assert mock_compose_cfg.call_count == 1

    # Second call uses cache
    assert sandbox.allowed_hosts is hosts
    assert mock_compose_cfg.call_count == 1

    # connect uses cached allowed_hosts and cached dsn
    sandbox.connect()
    count_after_first_connect = mock_compose_cfg.call_count
    assert count_after_first_connect <= 2

    # Subsequent connect calls make 0 further calls to _compose_config!
    sandbox.connect()
    sandbox.connect()
    assert mock_compose_cfg.call_count == count_after_first_connect
    mock_subproc.assert_not_called()


def test_sandbox_up_readiness_success(monkeypatch: pytest.MonkeyPatch) -> None:
    """up() executes compose up and polls driver readiness; succeeds when driver probe succeeds."""
    import subprocess
    from unittest.mock import MagicMock

    sandbox = DockerSandbox("racebench/apps/bookshop/planted", ready_timeout=5.0)
    assert sandbox.ready_timeout == 5.0

    mock_run = MagicMock()
    monkeypatch.setattr(subprocess, "run", mock_run)

    mock_driver_exec = MagicMock(
        return_value=subprocess.CompletedProcess(args=[], returncode=0, stdout="OK", stderr="")
    )
    monkeypatch.setattr(sandbox, "exec_in_driver", mock_driver_exec)

    sandbox.up()

    # compose up was executed
    assert mock_run.call_count >= 1
    # exec_in_driver was invoked with poll script checking readiness
    assert mock_driver_exec.call_count == 1
    poll_call = mock_driver_exec.call_args[0][0]
    assert "urllib.request" in poll_call[2]
    assert "http://api:8000/" in poll_call[2]


def test_sandbox_up_readiness_timeout_calls_down_and_raises(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """up() failure during driver readiness polling calls down() and raises."""
    import subprocess
    from unittest.mock import MagicMock

    sandbox = DockerSandbox("racebench/apps/bookshop/planted", ready_timeout=2.0)

    mock_run = MagicMock()
    monkeypatch.setattr(subprocess, "run", mock_run)

    mock_down = MagicMock()
    monkeypatch.setattr(sandbox, "down", mock_down)

    mock_driver_exec = MagicMock(
        return_value=subprocess.CompletedProcess(
            args=[],
            returncode=1,
            stdout="",
            stderr=(
                "Readiness timeout after 2.0s. "
                "Last error: ConnectionRefusedError: Connection refused\n"
            ),
        )
    )
    monkeypatch.setattr(sandbox, "exec_in_driver", mock_driver_exec)

    with pytest.raises(RuntimeError, match=r"failed to become ready.*Connection refused"):
        sandbox.up()

    # Must have cleaned up via down()
    mock_down.assert_called_once()
