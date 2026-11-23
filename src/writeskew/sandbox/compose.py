"""DockerSandbox: starts and manages the app under writeskew's Compose override (FR-7).

Satisfies core.interfaces.Sandbox.
"""

from __future__ import annotations

import contextlib
import hashlib
import importlib.resources
import json
import os
import secrets
import subprocess
from pathlib import Path
from typing import Any

import psycopg
import yaml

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
    if "://" in raw:
        scheme, rest = raw.split("://", 1)
        base_scheme = scheme.split("+", 1)[0]
        return f"{base_scheme}://{rest}"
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
        agent_dir: str | Path | None = None,
        ready_timeout: float = 30.0,
        override_file: Path | None = None,
    ) -> None:
        self.app_dir = Path(app_dir).resolve()
        self.config = config if config is not None else load(self.app_dir)
        self.project_name = compute_project_name(self.app_dir)
        self.app_compose_file = self.app_dir / self.config.app.compose

        if override_file is not None:
            self.override_file = Path(override_file).resolve()
        else:
            override_resource = importlib.resources.files("writeskew.sandbox").joinpath(
                "compose.writeskew.yml"
            )
            self.override_file = Path(str(override_resource))

        repo_root_env = os.environ.get("WS_REPO_ROOT")
        if repo_root_env:
            self.repo_root = Path(repo_root_env).resolve()
        else:
            default_cand = Path(__file__).resolve().parents[3]
            if (default_cand / "pyproject.toml").exists() and (
                default_cand / "src" / "writeskew"
            ).is_dir():
                self.repo_root = default_cand
            else:
                curr = Path.cwd().resolve()
                found = None
                for p in [curr, *curr.parents]:
                    if (p / "pyproject.toml").exists() and (p / "src" / "writeskew").is_dir():
                        found = p
                        break
                self.repo_root = found if found is not None else default_cand

        driver_dockerfile_env = os.environ.get("WS_DRIVER_DOCKERFILE")
        if driver_dockerfile_env:
            df_path = Path(driver_dockerfile_env)
            self.driver_dockerfile = (
                (self.repo_root / df_path).resolve()
                if not df_path.is_absolute()
                else df_path.resolve()
            )
        elif (self.repo_root / "src" / "writeskew" / "sandbox" / "Dockerfile").exists():
            self.driver_dockerfile = (
                self.repo_root / "src" / "writeskew" / "sandbox" / "Dockerfile"
            ).resolve()
        else:
            dockerfile_resource = importlib.resources.files("writeskew.sandbox").joinpath(
                "Dockerfile"
            )
            self.driver_dockerfile = Path(str(dockerfile_resource))

        if agent_dir is not None:
            self.agent_dir = Path(agent_dir).resolve()
        elif "WS_AGENT_DIR" in os.environ:
            self.agent_dir = Path(os.environ["WS_AGENT_DIR"]).resolve()
        else:
            import writeskew

            self.agent_dir = (Path(writeskew.__file__).resolve().parent / "agent").resolve()

        if not self.agent_dir.exists():
            raise FileNotFoundError(f"writeskew agent directory does not exist: {self.agent_dir}")

        self.ready_timeout = float(ready_timeout)
        self.stubs_dir = (Path(__file__).resolve().parent / "stubs").resolve()
        self._stub_token = secrets.token_hex(16)
        self.out_dir = (self.app_dir / ".writeskew").resolve()
        self.trace_dir = (
            Path(trace_dir).resolve() if trace_dir is not None else (self.out_dir / "trace")
        )
        self.base_url = f"http://{self.config.app.service}:8000"
        self.host_port = (self.config.app.service, 8000)
        self._cached_dsn: str | None = None
        self._cached_allowed_hosts: frozenset[str] | None = None
        self._snapshot_state: Any = None
        self._last_restore_in_db_ms: float | None = None

        # Precompute app env vars safely (never raising)
        self._app_pythonpath, self._app_root = self._detect_app_env()

    def _detect_app_env(self) -> tuple[str, str]:
        """Detect existing PYTHONPATH and WORKDIR from compose config and Dockerfile safely."""
        app_pythonpath = "/writeskew/agent"
        app_root = "/app"

        try:
            compose_pp: str | None = None
            compose_wd: str | None = None
            dockerfile_path: Path | None = None

            if self.app_compose_file.exists():
                with open(self.app_compose_file, encoding="utf-8") as f:
                    cfg_data = yaml.safe_load(f) or {}
                if isinstance(cfg_data, dict):
                    service_data = cfg_data.get("services", {}).get(self.config.app.service, {})
                    if isinstance(service_data, dict):
                        compose_wd = service_data.get("working_dir")

                        env_spec = service_data.get("environment")
                        if isinstance(env_spec, dict):
                            val = env_spec.get("PYTHONPATH")
                            if val is not None:
                                compose_pp = str(val)
                        elif isinstance(env_spec, list):
                            for item in env_spec:
                                if isinstance(item, str) and item.startswith("PYTHONPATH="):
                                    compose_pp = item.split("=", 1)[1]
                                    break

                        build_spec = service_data.get("build")
                        if isinstance(build_spec, str):
                            b_path = self.app_dir / build_spec
                            dockerfile_path = b_path / "Dockerfile" if b_path.is_dir() else b_path
                        elif isinstance(build_spec, dict):
                            context = build_spec.get("context", ".")
                            df_name = build_spec.get("dockerfile", "Dockerfile")
                            dockerfile_path = self.app_dir / context / df_name

            if dockerfile_path is None or not dockerfile_path.exists():
                default_df = self.app_dir / "Dockerfile"
                if default_df.exists():
                    dockerfile_path = default_df

            dockerfile_pp: str | None = None
            dockerfile_wd: str | None = None

            if dockerfile_path and dockerfile_path.exists():
                lines = dockerfile_path.read_text(encoding="utf-8", errors="replace").splitlines()
                for line in lines:
                    line_clean = line.strip()
                    if line_clean.upper().startswith("WORKDIR"):
                        parts = line_clean.split(None, 1)
                        if len(parts) == 2:
                            wd = parts[1].strip()
                            if dockerfile_wd and not wd.startswith("/"):
                                dockerfile_wd = f"{dockerfile_wd.rstrip('/')}/{wd}"
                            else:
                                dockerfile_wd = wd
                    elif line_clean.upper().startswith("ENV"):
                        parts = line_clean[3:].strip()
                        if parts.startswith("PYTHONPATH="):
                            dockerfile_pp = parts.split("=", 1)[1].strip().strip("\"'")
                        elif parts.startswith("PYTHONPATH "):
                            dockerfile_pp = parts.split(None, 1)[1].strip().strip("\"'")

            effective_wd = compose_wd or dockerfile_wd
            if effective_wd:
                app_root = effective_wd

            effective_pp = compose_pp or dockerfile_pp
            if effective_pp:
                app_pythonpath = f"{effective_pp}:/writeskew/agent"

        except Exception:
            pass

        return app_pythonpath, app_root

    def __repr__(self) -> str:
        return f"DockerSandbox(app_dir={self.app_dir!r}, project_name={self.project_name!r})"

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
        env = dict(os.environ)
        env["WS_REPO_ROOT"] = self.repo_root.as_posix()
        try:
            rel_df = self.driver_dockerfile.resolve().relative_to(self.repo_root.resolve())
            env["WS_DRIVER_DOCKERFILE"] = rel_df.as_posix()
        except ValueError:
            env["WS_DRIVER_DOCKERFILE"] = self.driver_dockerfile.as_posix()
        env["WS_AGENT_DIR"] = self.agent_dir.as_posix()
        env["WS_TRACE_DIR"] = self.trace_dir.as_posix()
        env["WS_OUT_DIR"] = self.out_dir.as_posix()
        env["WS_APP_PYTHONPATH"] = str(self._app_pythonpath)
        env["WS_APP_ROOT"] = str(self._app_root)
        env["WS_STUBS_DIR"] = self.stubs_dir.as_posix()
        env["WS_STUB_TOKEN"] = self._stub_token
        return env

    def _compose_config(self) -> dict[str, Any]:
        """Run docker compose config --format json and return the parsed dict."""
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
        return json.loads(proc.stdout)

    @property
    def allowed_hosts(self) -> frozenset[str]:
        """Allowed database host service names on the internal sandbox network.

        Computed once from the compose configuration and cached until up() or down().
        In the driver container (S1-D-01), Docker is not available. The host computes
        this property and passes it into the driver container (e.g. as JSON or env var),
        enabling the driver to run connect(dsn, allowed_hosts=...) with zero Docker CLI calls.
        """
        if self._cached_allowed_hosts is None:
            from .guard import allowed_services

            cfg = self._compose_config()
            self._cached_allowed_hosts = allowed_services(cfg)
        return self._cached_allowed_hosts

    @property
    def db_dsn(self) -> str:
        """Database connection string for the app inside the sandbox network."""
        if self._cached_dsn is None:
            cfg = self._compose_config()
            raw_dsn = extract_dsn_from_compose_json(cfg, self.config.app.service)
            from .guard import assert_inside_sandbox

            assert_inside_sandbox(raw_dsn, allowed_hosts=self.allowed_hosts)
            self._cached_dsn = raw_dsn
        return self._cached_dsn

    def connect(self, **kwargs: Any) -> psycopg.Connection:
        """Open a guarded psycopg connection to the sandbox database.

        Uses cached allowed_hosts without invoking docker compose config on every call.
        """
        from .guard import connect as guarded_connect

        return guarded_connect(self.db_dsn, allowed_hosts=self.allowed_hosts, **kwargs)

    def _prepare_host_dirs(self) -> None:
        """Create host scratch directories and ensure writable permissions on POSIX.

        `<app>/.writeskew` and `<app>/.writeskew/trace` are bind-mounted into Docker containers
        running as distinct non-root users:
        - The driver container runs as user 'ws' (uid 10002) and writes to `/writeskew/out`
          (`<app>/.writeskew`).
        - The app container runs as user 'app' (uid 10001) and writes to `/writeskew/trace`
          (`<app>/.writeskew/trace`).

        On POSIX hosts (e.g. Linux CI runner with uid 1001), directories created by the host
        inherit the host runner's umask (typically 0022 -> mode 0755), preventing container users
        (uid 10001 / 10002) from creating files inside them.

        Trade-off:
        Setting mode 0o777 on these directories gives write access to any container user.
        Since these directories are throwaway, gitignored sandbox scratch space used solely
        for ephemeral test runs, granting 0o777 avoids complex host uid/gid remapping or root
        privileges, while files created by containers with standard umask (0o644) remain
        readable by the host.

        Windows (os.name == 'nt') ignores POSIX directory permissions on bind mounts, so chmod
        is skipped there.
        """
        for d in (self.out_dir, self.trace_dir):
            d.mkdir(parents=True, exist_ok=True)
            if os.name == "posix":
                try:
                    d.chmod(0o777)
                except PermissionError as err:
                    raise PermissionError(
                        f"Cannot chmod sandbox directory {d} to 0o777: {err}. "
                        f"Check directory ownership or remove leftover files with: "
                        f"sudo rm -rf {d} (or sudo chown -R $(id -u):$(id -g) {d})"
                    ) from err

    def up(self) -> None:
        """Start the sandbox services in detached mode and wait until healthy."""
        self._cached_dsn = None
        self._cached_allowed_hosts = None
        self._prepare_host_dirs()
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
            stub_logs = ""
            with contextlib.suppress(Exception):
                log_cmd = [*self._base_compose_cmd(), "logs", "--tail", "50", "stubs"]
                log_proc = subprocess.run(
                    log_cmd,
                    env=self._compose_env(),
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=10,
                )
                if log_proc.stdout or log_proc.stderr:
                    stub_logs = (
                        f"\nSTUBS CONTAINER LOGS:\n{log_proc.stdout}\n{log_proc.stderr}".strip()
                    )
            with contextlib.suppress(Exception):
                self.down()
            msg = (
                f"docker compose up failed:\n"
                f"STDOUT:\n{err.stdout}\n"
                f"STDERR:\n{err.stderr}\n"
                f"{stub_logs}".strip()
            )
            raise RuntimeError(msg) from err
        except Exception:
            with contextlib.suppress(Exception):
                self.down()
            raise

        # Poll app service from driver until it answers HTTP requests
        target_url = f"{self.base_url.rstrip('/')}/"
        poll_script = (
            "import sys, time, urllib.error, urllib.request\n"
            f"url = {target_url!r}\n"
            f"deadline = time.time() + {self.ready_timeout}\n"
            "last_err = 'No connection attempt completed'\n"
            "while time.time() < deadline:\n"
            "    try:\n"
            "        urllib.request.urlopen(url, timeout=2)\n"
            "        sys.exit(0)\n"
            "    except urllib.error.HTTPError:\n"
            "        # Any HTTP response code (including 404/500) counts as answering\n"
            "        sys.exit(0)\n"
            "    except Exception as exc:\n"
            "        last_err = f'{type(exc).__name__}: {exc}'\n"
            "        time.sleep(0.25)\n"
            "sys.stderr.write(f'App failed to answer before deadline. Last error: {last_err}\\n')\n"
            "sys.exit(1)\n"
        )
        try:
            res = self.exec_in_driver(["python", "-c", poll_script], check=False)
            if res.returncode != 0:
                err_detail = (res.stderr or res.stdout or "").strip()
                raise RuntimeError(
                    f"App service '{self.host_port[0]}' failed to become ready at {target_url} "
                    f"within {self.ready_timeout}s: {err_detail}"
                )
        except Exception as err:
            with contextlib.suppress(Exception):
                self.down()
            if isinstance(err, RuntimeError) and "failed to become ready" in str(err):
                raise
            raise RuntimeError(
                f"App service '{self.host_port[0]}' failed to become ready within "
                f"{self.ready_timeout}s: {err}"
            ) from err

    def down(self) -> None:
        """Stop and remove sandbox containers, networks, and volumes."""
        self._cached_dsn = None
        self._cached_allowed_hosts = None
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
        """Restore database to snapshot state and reset stub counters (FR-9, S1-B-02, S3-B-01)."""
        from .snapshot import restore_database

        restore_database(self, self._snapshot_state)
        self._reset_stubs()

    @property
    def last_restore_in_db_ms(self) -> float | None:
        """In-database execution duration (in milliseconds) of the most recent restore."""
        return self._last_restore_in_db_ms

    def seed(self, plan: SeedPlan) -> None:
        """Apply boundary seed values to put target checked columns at their limit (FR-10).

        Pipeline order:
            snapshot -> dry run -> restore -> seed boundary -> identities -> runs
        """
        from .seed import apply

        apply(self, plan)

    def identities(
        self,
        n: int,
        mode: IdentityMode,
        *,
        needs_auth: bool = False,
    ) -> list[dict[str, str]]:
        """Generate n identity header dicts for copies of requests (FR-11).

        Pipeline order:
            snapshot -> dry run -> restore -> seed boundary -> identities -> runs
        """
        from .identity import get_identities

        return get_identities(self, n, mode, config=self.config, needs_auth=needs_auth)

    def stub_calls(self) -> dict[str, int]:
        """Calls recorded by each third-party stub since the last restore (FR-7, FR-16)."""
        from .stubs.server import parse_and_validate_counts

        cmd = [
            "python",
            "-c",
            (
                "import os, sys, urllib.request\n"
                "base = os.environ.get('WS_STUB_CONTROL_URL', 'http://stubs:9000')\n"
                "url = f'{base}/__writeskew/calls'\n"
                "token = os.environ.get('WS_STUB_TOKEN', '')\n"
                "req = urllib.request.Request(url, headers={'X-WS-Token': token})\n"
                "try:\n"
                "    with urllib.request.urlopen(req, timeout=5.0) as resp:\n"
                "        sys.stdout.write(resp.read().decode('utf-8'))\n"
                "except Exception as err:\n"
                "    sys.stderr.write(f'{err}\\n')\n"
                "    sys.exit(1)\n"
            ),
        ]
        proc = self.exec_in_driver(cmd, check=False)
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or "").strip()
            raise RuntimeError(f"Failed to fetch stub calls from driver: {err}")
        return parse_and_validate_counts(proc.stdout)

    def stub_call_records(self) -> list[dict[str, Any]]:
        """Detailed list of recorded stub calls since the last restore."""
        from .stubs.server import parse_and_validate_records

        cmd = [
            "python",
            "-c",
            (
                "import os, sys, urllib.request\n"
                "base = os.environ.get('WS_STUB_CONTROL_URL', 'http://stubs:9000')\n"
                "url = f'{base}/__writeskew/calls'\n"
                "token = os.environ.get('WS_STUB_TOKEN', '')\n"
                "req = urllib.request.Request(url, headers={'X-WS-Token': token})\n"
                "try:\n"
                "    with urllib.request.urlopen(req, timeout=5.0) as resp:\n"
                "        sys.stdout.write(resp.read().decode('utf-8'))\n"
                "except Exception as err:\n"
                "    sys.stderr.write(f'{err}\\n')\n"
                "    sys.exit(1)\n"
            ),
        ]
        proc = self.exec_in_driver(cmd, check=False)
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or "").strip()
            raise RuntimeError(f"Failed to fetch stub call records from driver: {err}")
        return parse_and_validate_records(proc.stdout)

    def _reset_stubs(self) -> None:
        """Reset third-party stub counters and verify they are all zero."""
        from .stubs.server import parse_and_validate_counts

        cmd = [
            "python",
            "-c",
            (
                "import os, sys, urllib.request\n"
                "base = os.environ.get('WS_STUB_CONTROL_URL', 'http://stubs:9000')\n"
                "url = f'{base}/__writeskew/reset'\n"
                "token = os.environ.get('WS_STUB_TOKEN', '')\n"
                "req = urllib.request.Request(url, data=b'', headers={'X-WS-Token': token})\n"
                "try:\n"
                "    with urllib.request.urlopen(req, timeout=5.0) as resp:\n"
                "        sys.stdout.write(resp.read().decode('utf-8'))\n"
                "except Exception as err:\n"
                "    sys.stderr.write(f'{err}\\n')\n"
                "    sys.exit(1)\n"
            ),
        ]
        proc = self.exec_in_driver(cmd, check=False)
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or "").strip()
            raise RuntimeError(f"Failed to reset stub counters: {err}")
        counts = parse_and_validate_counts(proc.stdout)
        if any(v != 0 for v in counts.values()):
            raise RuntimeError(f"Stub counters not zero after reset: {counts}")
