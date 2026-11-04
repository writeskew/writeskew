"""DockerSandbox: starts and manages the app under writeskew's Compose override (FR-7).

Satisfies core.interfaces.Sandbox.
"""

from __future__ import annotations

import contextlib
import hashlib
import importlib.resources
import json
import os
import subprocess
from pathlib import Path
from typing import Any

from writeskew.core.config import Config, load
from writeskew.core.models import IdentityMode, SeedPlan


def compute_project_name(app_dir: str | Path) -> str:
    """Compute deterministic Compose project name: ws-<dirname>-<hash6 of path>."""
    resolved = Path(app_dir).resolve()
    hash6 = hashlib.sha256(str(resolved).encode("utf-8")).hexdigest()[:6]
    return f"ws-{resolved.name.lower()}-{hash6}"


def normalize_dsn(raw: str) -> str:
    """Normalize a database URL to a psycopg-compatible DSN.

    E.g. postgresql+psycopg://user:pass@host:5432/db -> postgresql://user:pass@host:5432/db
    """
    if raw.startswith("postgresql+"):
        _, rest = raw.split("://", 1)
        return f"postgresql://{rest}"
    return raw


def extract_dsn_from_compose_json(data: dict[str, Any], service_name: str) -> str:
    """Extract and normalize DATABASE_URL for service_name from compose config json."""
    services = data.get("services", {})
    if service_name not in services:
        raise ValueError(f"Service '{service_name}' not found in compose configuration")
    service_info = services[service_name]
    env = service_info.get("environment") or {}
    raw_url: str | None = None
    if isinstance(env, dict):
        raw_url = env.get("DATABASE_URL")
    elif isinstance(env, list):
        for item in env:
            if isinstance(item, str) and item.startswith("DATABASE_URL="):
                raw_url = item.split("=", 1)[1]
                break
    if not raw_url:
        raise ValueError(f"DATABASE_URL not found in environment for service '{service_name}'")
    return normalize_dsn(raw_url)


class DockerSandbox:
    """Docker sandbox orchestrating app containers under writeskew's override."""

    def __init__(
        self,
        app_dir: str | Path,
        config: Config | None = None,
        trace_dir: Path | None = None,
    ) -> None:
        self.app_dir = Path(app_dir).resolve()
        self.config = config if config is not None else load(self.app_dir)
        self.project_name = compute_project_name(self.app_dir)
        self.app_compose_file = self.app_dir / self.config.app.compose

        override_resource = importlib.resources.files("writeskew.sandbox").joinpath(
            "compose.writeskew.yml"
        )
        self.override_file = Path(str(override_resource))

        driver_dockerfile_env = os.environ.get("WS_DRIVER_DOCKERFILE")
        if driver_dockerfile_env:
            self.driver_dockerfile = Path(driver_dockerfile_env).resolve()
        else:
            dockerfile_resource = importlib.resources.files("writeskew.sandbox").joinpath(
                "Dockerfile"
            )
            self.driver_dockerfile = Path(str(dockerfile_resource))

        repo_root_env = os.environ.get("WS_REPO_ROOT")
        if repo_root_env:
            self.repo_root = Path(repo_root_env).resolve()
        else:
            self.repo_root = Path(__file__).resolve().parents[3]

        self.trace_dir = trace_dir or (self.app_dir / ".writeskew" / "traces")
        self.base_url = f"http://{self.config.app.service}:8000"
        self.host_port = (self.config.app.service, 8000)
        self._cached_dsn: str | None = None
        self._snapshot_state: Any = None
        self._last_restore_in_db_ms: float | None = None

    def _base_compose_cmd(self) -> list[str]:
        return [
            "docker",
            "compose",
            "-p",
            self.project_name,
            "-f",
            str(self.app_compose_file),
            "-f",
            str(self.override_file),
        ]

    def _compose_env(self) -> dict[str, str]:
        env = os.environ.copy()
        env["WS_REPO_ROOT"] = self.repo_root.as_posix()
        env["WS_DRIVER_DOCKERFILE"] = self.driver_dockerfile.as_posix()
        return env

    @property
    def db_dsn(self) -> str:
        if self._cached_dsn is None:
            cmd = [*self._base_compose_cmd(), "config", "--format", "json"]
            proc = subprocess.run(
                cmd,
                env=self._compose_env(),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=True,
            )
            data = json.loads(proc.stdout)
            self._cached_dsn = extract_dsn_from_compose_json(data, self.config.app.service)
        return self._cached_dsn

    def up(self) -> None:
        """Start the sandbox services in detached mode and wait until healthy."""
        cmd = [*self._base_compose_cmd(), "up", "-d", "--build", "--wait"]
        try:
            subprocess.run(
                cmd,
                env=self._compose_env(),
                check=True,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
        except subprocess.CalledProcessError as err:
            with contextlib.suppress(Exception):
                self.down()
            msg = f"docker compose up failed:\nSTDOUT:\n{err.stdout}\nSTDERR:\n{err.stderr}"
            raise RuntimeError(msg) from err
        except Exception:
            with contextlib.suppress(Exception):
                self.down()
            raise

    def down(self) -> None:
        """Stop and remove sandbox containers, networks, and volumes."""
        cmd = [*self._base_compose_cmd(), "down", "-v", "--remove-orphans"]
        proc = subprocess.run(
            cmd,
            env=self._compose_env(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if proc.returncode != 0:
            err = (proc.stderr or "") + (proc.stdout or "")
            err_lower = err.lower()
            if any(
                ign in err_lower for ign in ["no such project", "not found", "no container found"]
            ):
                return
            raise RuntimeError(f"docker compose down failed (code {proc.returncode}):\n{err}")

    def exec_in_service(
        self,
        service: str,
        cmd: list[str] | str,
        check: bool = True,
        capture_output: bool = True,
        input_data: str | None = None,
    ) -> subprocess.CompletedProcess[str]:
        """Execute a command inside a specified service container."""
        cmd_args = ["sh", "-c", cmd] if isinstance(cmd, str) else list(cmd)
        full_cmd = [*self._base_compose_cmd(), "exec", "-T", service, *cmd_args]
        try:
            return subprocess.run(
                full_cmd,
                input=input_data,
                env=self._compose_env(),
                check=check,
                capture_output=capture_output,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
        except subprocess.CalledProcessError as err:
            msg = (
                f"Command {full_cmd} failed (code {err.returncode}):\n"
                f"STDOUT: {err.stdout}\n"
                f"STDERR: {err.stderr}"
            )
            raise RuntimeError(msg) from err

    def exec_in_db(
        self,
        cmd: list[str] | str,
        check: bool = True,
        capture_output: bool = True,
        input_data: str | None = None,
    ) -> subprocess.CompletedProcess[str]:
        """Execute a command inside the db container."""
        return self.exec_in_service(
            "db",
            cmd,
            check=check,
            capture_output=capture_output,
            input_data=input_data,
        )

    def exec_in_driver(
        self,
        cmd: list[str] | str,
        check: bool = True,
        capture_output: bool = True,
    ) -> subprocess.CompletedProcess[str]:
        """Execute a command inside the driver container."""
        return self.exec_in_service(
            "driver",
            cmd,
            check=check,
            capture_output=capture_output,
        )

    def snapshot(self) -> None:
        """Capture database state before runs (FR-9, S1-B-02)."""
        from .snapshot import snapshot_database

        self._snapshot_state = snapshot_database(self)

    def restore(self) -> None:
        """Restore database to the snapshot state (FR-9, S1-B-02)."""
        from .snapshot import restore_database

        restore_database(self, self._snapshot_state)

    @property
    def last_restore_in_db_ms(self) -> float | None:
        """In-database execution duration (in milliseconds) of the most recent restore."""
        return self._last_restore_in_db_ms

    def seed(self, plan: SeedPlan) -> None:
        raise NotImplementedError("seed() will be implemented in S1-B-04")

    def identities(self, n: int, mode: IdentityMode) -> list[dict[str, str]]:
        raise NotImplementedError("identities() will be implemented in S1-B-04")

    def stub_calls(self) -> dict[str, int]:
        raise NotImplementedError("stub_calls() will be implemented in S3-B-01")
