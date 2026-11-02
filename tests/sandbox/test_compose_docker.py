"""Integration tests for DockerSandbox requiring Docker daemon."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from writeskew.sandbox.compose import DockerSandbox


def _docker_list(subcmd: str, project: str) -> list[str]:
    """List container, network or volume IDs filtered by compose project label."""
    if subcmd == "ps":
        cmd = [
            "docker",
            "ps",
            "-a",
            "--filter",
            f"label=com.docker.compose.project={project}",
            "-q",
        ]
    else:
        cmd = [
            "docker",
            subcmd,
            "ls",
            "--filter",
            f"label=com.docker.compose.project={project}",
            "-q",
        ]
    res = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    return [line.strip() for line in res.stdout.splitlines() if line.strip()]


@pytest.mark.docker
def test_docker_sandbox_lifecycle() -> None:
    app_dir = Path("racebench/apps/bookshop/planted").resolve()
    sandbox = DockerSandbox(app_dir)

    # Ensure clean starting state
    sandbox.down()

    try:
        sandbox.up()

        # Contract properties
        assert sandbox.base_url == "http://api:8000"
        assert sandbox.host_port == ("api", 8000)
        assert sandbox.db_dsn == "postgresql://bookshop:bookshop@db:5432/bookshop"

        # exec_in_driver: verify health endpoint from driver container inside network
        probe_code = (
            "import urllib.request, json, time\n"
            "deadline = time.time() + 30\n"
            "while time.time() < deadline:\n"
            "    try:\n"
            "        resp = urllib.request.urlopen('http://api:8000/health')\n"
            "        data = json.loads(resp.read())\n"
            "        assert data == {'ok': True}\n"
            "        print('DRIVER_HEALTH_OK')\n"
            "        break\n"
            "    except Exception:\n"
            "        time.sleep(0.5)\n"
            "else:\n"
            "    raise TimeoutError('api:8000/health not healthy after 30s')\n"
        )
        proc = sandbox.exec_in_driver(["python", "-c", probe_code])
        assert proc.returncode == 0
        assert "DRIVER_HEALTH_OK" in proc.stdout

        # Assert no published ports on host via docker compose config
        config_proc = subprocess.run(
            [*sandbox._base_compose_cmd(), "config", "--format", "json"],
            env=sandbox._compose_env(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=True,
        )
        compose_cfg = json.loads(config_proc.stdout)

        # Every service must have no published ports
        for sname, sdata in compose_cfg.get("services", {}).items():
            ports = sdata.get("ports") or []
            for p in ports:
                published = p.get("published")
                assert not published, f"Service '{sname}' published host port: {p}"

        # Sandbox network must be internal
        networks = compose_cfg.get("networks", {})
        assert "ws_sandbox" in networks
        assert networks["ws_sandbox"].get("internal") is True

    finally:
        sandbox.down()

    # Confirm containers, networks, and volumes are completely removed
    assert _docker_list("ps", sandbox.project_name) == []
    assert _docker_list("network", sandbox.project_name) == []
    assert _docker_list("volume", sandbox.project_name) == []


@pytest.mark.docker
def test_docker_sandbox_down_cleans_up_on_failed_up(tmp_path: Path) -> None:
    # Set up an app that deliberately fails during startup
    app_dir = tmp_path / "failing_app"
    app_dir.mkdir()

    compose_file = app_dir / "docker-compose.yml"
    compose_file.write_text(
        """services:
  db:
    image: postgres:16-alpine
    environment:
      POSTGRES_USER: bookshop
      POSTGRES_PASSWORD: bookshop
      POSTGRES_DB: bookshop
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U bookshop -d bookshop"]
      interval: 1s
      timeout: 2s
      retries: 5
  api:
    image: python:3.12-slim
    environment:
      DATABASE_URL: postgresql+psycopg://bookshop:bookshop@db:5432/bookshop
    command: ["sh", "-c", "exit 1"]
    depends_on:
      db:
        condition: service_healthy
"""
    )

    sandbox = DockerSandbox(app_dir)

    with pytest.raises(RuntimeError):
        sandbox.up()

    # Verify that failed up() triggered down() and left no leftovers
    assert _docker_list("ps", sandbox.project_name) == []
    assert _docker_list("network", sandbox.project_name) == []
    assert _docker_list("volume", sandbox.project_name) == []
