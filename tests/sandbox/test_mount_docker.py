"""Integration tests for SQL hook mounting, trace sharing, and driver access.

Requires Docker daemon (@pytest.mark.docker).
Selected with: uv run pytest tests/sandbox -q -m docker
"""

from __future__ import annotations

import shutil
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
def test_mount_hook_and_share_trace(tmp_path: Path) -> None:
    """Verify:

    1. Agent directory mounted at /writeskew/agent read-only (write fails)
    2. sitecustomize.py in agent directory runs on interpreter startup
    3. Host directory <app>/.writeskew/trace is created and mounted at /writeskew/trace
    4. Marker/trace file written by app appears on host in <app>/.writeskew/trace
    5. PYTHONPATH contains /writeskew/agent (and preserves any app entries)
    6. Driver container can read /writeskew/out/trace and write to /writeskew/out
    7. down() leaves no containers, networks, or volumes
    """
    app_dir = Path("racebench/apps/bookshop/planted").resolve()

    # 1. Prepare mock agent with sitecustomize.py
    tmp_agent = tmp_path / "mock_agent"
    tmp_agent.mkdir()
    sitecustomize_code = (
        "import os, pathlib\n"
        "trace_dir = os.environ.get('WRITESKEW_TRACE_DIR')\n"
        "if trace_dir:\n"
        "    pathlib.Path(trace_dir, 'marker.txt').write_text('AGENT_HOOK_LOADED\\n')\n"
    )
    (tmp_agent / "sitecustomize.py").write_text(sitecustomize_code, encoding="utf-8")

    sandbox = DockerSandbox(app_dir, agent_dir=tmp_agent)

    # Clean any stale previous state
    sandbox.down()
    shutil.rmtree(sandbox.out_dir, ignore_errors=True)

    try:
        # Start sandbox under override
        sandbox.up()

        # Contract paths
        assert sandbox.trace_dir == sandbox.out_dir / "trace"
        assert sandbox.trace_dir.is_dir()

        # 2. Send request from driver to trigger app activity
        probe_cmd = (
            "import urllib.request, json, time\n"
            "deadline = time.time() + 30\n"
            "while time.time() < deadline:\n"
            "    try:\n"
            "        resp = urllib.request.urlopen('http://api:8000/health')\n"
            "        assert resp.status == 200\n"
            "        print('REQUEST_OK')\n"
            "        break\n"
            "    except Exception:\n"
            "        time.sleep(0.5)\n"
            "else:\n"
            "    raise TimeoutError('health endpoint not responsive')\n"
        )
        proc = sandbox.exec_in_driver(["python", "-c", probe_cmd])
        assert proc.returncode == 0
        assert "REQUEST_OK" in proc.stdout

        # 3. Assert marker/trace file appears on host in <app>/.writeskew/trace/
        marker_path = sandbox.trace_dir / "marker.txt"
        assert marker_path.exists(), f"Marker file missing on host: {marker_path}"
        assert marker_path.read_text(encoding="utf-8").strip() == "AGENT_HOOK_LOADED"

        # 4. Assert PYTHONPATH contains /writeskew/agent
        py_proc = sandbox.exec_in_service(
            "api",
            ["python", "-c", "import os; print(os.environ.get('PYTHONPATH', ''))"],
        )
        assert py_proc.returncode == 0
        container_pp = py_proc.stdout.strip()
        assert "/writeskew/agent" in container_pp

        # Assert WRITESKEW_APP_ROOT inside api equals container's real working directory (pwd)
        pwd_proc = sandbox.exec_in_service("api", ["pwd"])
        assert pwd_proc.returncode == 0
        container_pwd = pwd_proc.stdout.strip()

        env_root_proc = sandbox.exec_in_service(
            "api",
            ["python", "-c", "import os; print(os.environ.get('WRITESKEW_APP_ROOT', ''))"],
        )
        assert env_root_proc.returncode == 0
        container_app_root = env_root_proc.stdout.strip()

        assert container_app_root == container_pwd, (
            f"WRITESKEW_APP_ROOT '{container_app_root}' != pwd '{container_pwd}'"
        )

        # 5. Assert the agent directory is mounted read-only (write attempt fails)
        write_proc = sandbox.exec_in_service(
            "api",
            ["touch", "/writeskew/agent/test_write.txt"],
            check=False,
        )
        assert write_proc.returncode != 0

        # 6. Assert driver can read the trace and write to /writeskew/out
        driver_read = sandbox.exec_in_driver(["cat", "/writeskew/out/trace/marker.txt"])
        assert driver_read.returncode == 0
        assert "AGENT_HOOK_LOADED" in driver_read.stdout

        driver_write = sandbox.exec_in_driver(
            ["sh", "-c", "echo 'REPORT_OK' > /writeskew/out/report.txt"]
        )
        assert driver_write.returncode == 0

        host_report = sandbox.out_dir / "report.txt"
        assert host_report.exists()
        assert host_report.read_text(encoding="utf-8").strip() == "REPORT_OK"

    finally:
        sandbox.down()
        shutil.rmtree(sandbox.out_dir, ignore_errors=True)

    # 7. Assert down() leaves nothing behind
    assert _docker_list("ps", sandbox.project_name) == []
    assert _docker_list("network", sandbox.project_name) == []
    assert _docker_list("volume", sandbox.project_name) == []
