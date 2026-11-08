"""`writeskew doctor` checks (Lane B, FR-7, FR-8).

Verifies prerequisites before running scans:
  1. Docker daemon is reachable.
  2. Docker Compose v2 is present.
  3. App egress is blocked in the sandbox, with a positive control container on the
     default bridge proving the probe works (if the control fails, status is NOT_PROVEN).
  4. App server runs at least 4 worker processes.
"""

from __future__ import annotations

import contextlib
import importlib.resources
import json
import re
import subprocess
from collections.abc import Callable
from enum import StrEnum
from pathlib import Path
from typing import Any

from writeskew.core.config import Config
from writeskew.sandbox.compose import DockerSandbox

Runner = Callable[..., subprocess.CompletedProcess[str]]


class DoctorStatus(StrEnum):
    PASS = "PASS"
    FAIL = "FAIL"
    WARN = "WARN"
    NOT_PROVEN = "NOT_PROVEN"


class DoctorResult:
    """Result of a single doctor check.

    Unpacks as (name, status, detail) for backward compatibility, while also
    exposing `.sublines` for detailed probe outputs.
    """

    def __init__(
        self,
        name: str,
        status: DoctorStatus,
        detail: str,
        sublines: list[str] | tuple[str, ...] | None = None,
    ) -> None:
        self.name = name
        self.status = status
        self.detail = detail
        self.sublines: tuple[str, ...] = tuple(sublines or ())

    def __iter__(self):
        return iter((self.name, self.status, self.detail))

    def __len__(self) -> int:
        return 3

    def __getitem__(self, index: int) -> Any:
        return (self.name, self.status, self.detail)[index]

    def __repr__(self) -> str:
        return f"DoctorResult(name={self.name!r}, status={self.status!r}, detail={self.detail!r})"

    def __eq__(self, other: Any) -> bool:
        if isinstance(other, DoctorResult):
            return (self.name, self.status, self.detail, self.sublines) == (
                other.name,
                other.status,
                other.detail,
                other.sublines,
            )
        if isinstance(other, tuple) and len(other) == 3:
            return (self.name, self.status, self.detail) == other
        return False


def _extract_json_object(text: str) -> tuple[dict[str, Any], str]:
    """Extract first single-line or multi-line JSON object from command output."""
    for line in text.splitlines():
        line_clean = line.strip()
        if line_clean.startswith("{") and line_clean.endswith("}"):
            try:
                data = json.loads(line_clean)
                if isinstance(data, dict):
                    return data, line_clean
            except json.JSONDecodeError:
                continue
    # Try parsing whole text if formatted
    trimmed = text.strip()
    if trimmed.startswith("{") and trimmed.endswith("}"):
        try:
            data = json.loads(trimmed)
            if isinstance(data, dict):
                return data, trimmed
        except json.JSONDecodeError:
            pass
    return {}, ""


def check_docker(runner: Runner = subprocess.run) -> DoctorResult:
    """Check that the Docker daemon is running and reachable."""
    try:
        proc = runner(
            ["docker", "info"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15.0,
        )
        if proc.returncode == 0:
            return DoctorResult("docker", DoctorStatus.PASS, "Docker daemon reachable")
        err = (proc.stderr or proc.stdout or "").strip()
        return DoctorResult(
            "docker",
            DoctorStatus.FAIL,
            f"Docker daemon not reachable: {err}" if err else "Docker daemon not reachable",
        )
    except Exception as exc:
        return DoctorResult("docker", DoctorStatus.FAIL, f"Docker daemon not reachable: {exc}")


def check_compose(runner: Runner = subprocess.run) -> DoctorResult:
    """Check that Docker Compose v2 is installed."""
    try:
        proc = runner(
            ["docker", "compose", "version", "--short"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15.0,
        )
        output = proc.stdout.strip()
        if proc.returncode != 0 or not output:
            proc = runner(
                ["docker", "compose", "version"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=15.0,
            )
            output = proc.stdout.strip()

        if proc.returncode != 0:
            return DoctorResult("compose", DoctorStatus.FAIL, "Docker Compose v2 missing")

        match = re.search(r"v?(\d+)\.(\d+)(?:\.(\d+))?", output)
        if not match:
            return DoctorResult("compose", DoctorStatus.FAIL, "Docker Compose v2 missing")

        major = int(match.group(1))
        version_str = match.group(0).lstrip("v")
        if major >= 2:
            return DoctorResult("compose", DoctorStatus.PASS, f"Docker Compose v2 ({version_str})")
        return DoctorResult(
            "compose",
            DoctorStatus.FAIL,
            f"Docker Compose v2 required, found {version_str}",
        )
    except Exception:
        return DoctorResult("compose", DoctorStatus.FAIL, "Docker Compose v2 missing")


WORKER_COUNT_SCRIPT = """
import os
n = 0
for p in os.listdir("/proc"):
    if p.isdigit():
        try:
            c = open(f"/proc/{p}/cmdline", "rb").read()
        except OSError:
            continue
        n += b"multiprocessing.spawn" in c
print(n)
""".strip()


def check_workers(sandbox: DockerSandbox, runner: Runner = subprocess.run) -> DoctorResult:
    """Count uvicorn worker processes inside the app container (FR-8)."""
    cmd = [
        *sandbox._base_compose_cmd(),
        "exec",
        "-T",
        sandbox.config.app.service,
        "python",
        "-c",
        WORKER_COUNT_SCRIPT,
    ]
    try:
        proc = runner(
            cmd,
            env=sandbox._compose_env(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20.0,
        )
        if proc.returncode == 0:
            for line in proc.stdout.splitlines():
                line_clean = line.strip()
                if line_clean.isdigit():
                    count = int(line_clean)
                    if count >= 4:
                        return DoctorResult(
                            "workers",
                            DoctorStatus.PASS,
                            f"app server runs {count} worker processes",
                        )
                    return DoctorResult(
                        "workers",
                        DoctorStatus.FAIL,
                        (
                            f"app server worker count is '{count}' "
                            "(need >= 4; is the api container up?)"
                        ),
                    )
        return DoctorResult(
            "workers",
            DoctorStatus.FAIL,
            "app server worker count is '?' (need >= 4; is the api container up?)",
        )
    except Exception:
        return DoctorResult(
            "workers",
            DoctorStatus.FAIL,
            "app server worker count is '?' (need >= 4; is the api container up?)",
        )


def _load_probe_code() -> str:
    resource = importlib.resources.files("writeskew.sandbox").joinpath("egress_probe.py")
    return resource.read_text(encoding="utf-8")


def check_egress(
    sandbox: DockerSandbox,
    runner: Runner = subprocess.run,
    probe_code: str | None = None,
) -> DoctorResult:
    """Probe network egress from sandbox and test positive control on default bridge."""
    if probe_code is None:
        probe_code = _load_probe_code()

    # 1. Egress from inside sandbox network using app image
    sandbox_cmd = [
        *sandbox._base_compose_cmd(),
        "run",
        "--rm",
        "--no-deps",
        "-T",
        "--entrypoint",
        "python",
        sandbox.config.app.service,
        "-",
    ]
    try:
        sandbox_proc = runner(
            sandbox_cmd,
            input=probe_code,
            env=sandbox._compose_env(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30.0,
        )
        sandbox_data, sandbox_raw = _extract_json_object(sandbox_proc.stdout)
    except Exception as exc:
        return DoctorResult(
            "egress",
            DoctorStatus.FAIL,
            f"egress probe failed to run in sandbox: {exc}",
        )

    if not sandbox_raw and sandbox_proc.returncode != 0:
        err = (sandbox_proc.stderr or sandbox_proc.stdout or "").strip()
        return DoctorResult(
            "egress",
            DoctorStatus.FAIL,
            f"egress probe failed to run in sandbox: {err}",
        )

    # 2. Find image ID for positive control container
    image_id = ""
    try:
        img_cmd = [*sandbox._base_compose_cmd(), "images", "-q", sandbox.config.app.service]
        img_proc = runner(
            img_cmd,
            env=sandbox._compose_env(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15.0,
        )
        for line in (img_proc.stdout or "").splitlines():
            line_clean = line.strip()
            if line_clean:
                image_id = line_clean
                break

        if not image_id:
            ps_cmd = [*sandbox._base_compose_cmd(), "ps", "-q", sandbox.config.app.service]
            ps_proc = runner(
                ps_cmd,
                env=sandbox._compose_env(),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=15.0,
            )
            cid = ps_proc.stdout.strip().splitlines()[0] if ps_proc.stdout.strip() else ""
            if cid:
                insp_proc = runner(
                    ["docker", "inspect", "--format", "{{.Image}}", cid],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=15.0,
                )
                image_id = insp_proc.stdout.strip()
    except Exception:
        image_id = ""

    # 3. Negative/positive control on default bridge network
    control_data: dict[str, Any] = {}
    control_raw = ""
    if image_id:
        ctrl_cmd = [
            "docker",
            "run",
            "--rm",
            "-i",
            "--network",
            "bridge",
            "--entrypoint",
            "python",
            image_id,
            "-",
        ]
        try:
            ctrl_proc = runner(
                ctrl_cmd,
                input=probe_code,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=20.0,
            )
            control_data, control_raw = _extract_json_object(ctrl_proc.stdout)
        except Exception:
            pass

    sublines = []
    if sandbox_raw:
        sublines.append(f"        sandbox  {sandbox_raw}")
    if control_raw:
        sublines.append(f"        control  {control_raw}")

    sandbox_reached = sandbox_data.get("reached", [])
    control_reached = control_data.get("reached", [])

    if sandbox_reached:
        return DoctorResult(
            "egress",
            DoctorStatus.FAIL,
            f"egress NOT blocked from the sandbox: {sandbox_raw}",
            sublines=sublines,
        )

    if control_reached:
        return DoctorResult(
            "egress",
            DoctorStatus.PASS,
            (
                "egress blocked: the sandbox got out 0 ways; "
                "the control container got out (proof the probe works)"
            ),
            sublines=sublines,
        )

    return DoctorResult(
        "egress",
        DoctorStatus.NOT_PROVEN,
        (
            "egress looks blocked, but the control container could not get out either: "
            "host has no internet, block not proven"
        ),
        sublines=sublines,
    )


def run_doctor(
    app_dir: str | Path | None = None,
    config: Config | None = None,
    *,
    sandbox: DockerSandbox | None = None,
    override_file: Path | None = None,
    runner: Runner = subprocess.run,
) -> list[DoctorResult]:
    """Execute all writeskew doctor checks in order."""
    results: list[DoctorResult] = []

    # 1. Docker daemon
    d_res = check_docker(runner=runner)
    results.append(d_res)
    if d_res.status != DoctorStatus.PASS:
        return results

    # 2. Docker Compose v2
    c_res = check_compose(runner=runner)
    results.append(c_res)
    if c_res.status != DoctorStatus.PASS:
        return results

    # 3. Prepare sandbox
    sb = sandbox
    if sb is None:
        target_dir = Path(app_dir).resolve() if app_dir is not None else Path(".").resolve()
        try:
            sb = DockerSandbox(target_dir, config=config, override_file=override_file)
        except Exception as exc:
            results.append(DoctorResult("sandbox", DoctorStatus.FAIL, f"Sandbox init error: {exc}"))
            return results

    # Check if app container is already running
    already_running = False
    try:
        ps_cmd = [*sb._base_compose_cmd(), "ps", "--services", "--filter", "status=running"]
        ps_proc = runner(
            ps_cmd,
            env=sb._compose_env(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15.0,
        )
        if ps_proc.returncode == 0 and sb.config.app.service in ps_proc.stdout.split():
            already_running = True
    except Exception:
        already_running = False

    try:
        if not already_running:
            sb.up()

        # 4. Egress check
        egress_res = check_egress(sb, runner=runner)
        results.append(egress_res)

        # 5. Workers check
        workers_res = check_workers(sb, runner=runner)
        results.append(workers_res)
    except Exception as exc:
        results.append(DoctorResult("sandbox", DoctorStatus.FAIL, f"Sandbox error: {exc}"))
    finally:
        if not already_running and sb is not None:
            with contextlib.suppress(Exception):
                sb.down()

    return results
