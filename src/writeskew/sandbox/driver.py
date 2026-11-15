"""The sandbox seen from inside it: the driver container (FR-7, FR-9; used by S1-D-01).

The API and the database answer only on the sandbox's internal network, so the part of a
scan that sends requests and reads the database runs in the driver container, which has
no Docker CLI. The two halves meet in one file:

    host (DockerSandbox)                         driver (DriverSandbox)
    up(), then write_handoff()  ->  <app>/.writeskew/sandbox.json  =  /writeskew/out/sandbox.json
                                                                   ->  from_handoff()

The hand-off carries the database DSN, the allowed database hosts (the guard's list, S1-B-03),
the app's address and the trace folder. The driver checks the DSN with the guard again,
because the file lives in the app's folder. Snapshot and restore run over one guarded
connection, with the same SQL as the host's psql path (snapshot.py).

The DSN holds the sandbox database's password from the app's own Compose file. `.writeskew/`
is git-ignored and docker-ignored.
"""

from __future__ import annotations

import os
from pathlib import Path
from types import TracebackType
from typing import TYPE_CHECKING, Any

import psycopg
from pydantic import BaseModel, ConfigDict

from writeskew.core.config import AuthSection
from writeskew.core.models import IdentityMode, SeedPlan

from .guard import assert_inside_sandbox
from .guard import connect as guarded_connect
from .snapshot import SnapshotState, restore_over_connection, snapshot_over_connection

if TYPE_CHECKING:
    from .compose import DockerSandbox

HANDOFF_FILE = "sandbox.json"
DRIVER_OUT_DIR = Path("/writeskew/out")  # where compose.writeskew.yml mounts <app>/.writeskew


class Handoff(BaseModel):
    model_config = ConfigDict(extra="forbid")

    db_dsn: str
    allowed_hosts: list[str]
    host_port: tuple[str, int]
    base_url: str
    trace_dir: str  # relative to the .writeskew folder, e.g. "trace"
    auth: AuthSection | None = None
    env_keys: dict[str, str] | None = None


def write_handoff(sandbox: DockerSandbox) -> Path:
    """On the host, after up(): write what the driver needs. Returns the file's path."""
    out_dir = Path(sandbox.out_dir)
    try:
        trace_dir = Path(sandbox.trace_dir).resolve().relative_to(out_dir.resolve())
    except ValueError:
        raise ValueError(
            f"the trace folder {sandbox.trace_dir} is outside {out_dir}, so the driver "
            f"cannot see it (only {out_dir} is mounted into the driver)"
        ) from None
    from .auth_detect import load_env_example_keys

    auth = getattr(sandbox.config, "auth", None) if hasattr(sandbox, "config") else None
    env_keys = load_env_example_keys(getattr(sandbox, "app_dir", None)) or None
    handoff = Handoff(
        db_dsn=sandbox.db_dsn,
        allowed_hosts=sorted(sandbox.allowed_hosts),
        host_port=sandbox.host_port,
        base_url=sandbox.base_url,
        trace_dir=trace_dir.as_posix(),
        auth=auth,
        env_keys=env_keys,
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / HANDOFF_FILE
    path.write_text(handoff.model_dump_json(indent=2) + "\n", encoding="utf-8")
    return path


class DriverSandbox:
    """core.interfaces.Sandbox for code that runs inside the driver container."""

    def __init__(self, handoff: Handoff, out_dir: Path = DRIVER_OUT_DIR) -> None:
        assert_inside_sandbox(handoff.db_dsn, allowed_hosts=handoff.allowed_hosts)
        self.db_dsn = handoff.db_dsn
        self.allowed_hosts = frozenset(handoff.allowed_hosts)
        self.host_port = (handoff.host_port[0], handoff.host_port[1])
        self.base_url = handoff.base_url
        self.trace_dir = Path(out_dir) / handoff.trace_dir
        self.auth = handoff.auth
        self.env_keys: dict[str, str] = dict(handoff.env_keys or {})
        self.last_restore_ms: float | None = None
        self._state: SnapshotState | None = None
        self._conn: psycopg.Connection | None = None

    @classmethod
    def from_handoff(cls, out_dir: Path = DRIVER_OUT_DIR) -> DriverSandbox:
        """Read the hand-off the host wrote into the mounted .writeskew folder."""
        path = Path(out_dir) / HANDOFF_FILE
        return cls(Handoff.model_validate_json(path.read_text(encoding="utf-8")), out_dir)

    def connect(self, **kwargs: Any) -> psycopg.Connection:
        """A new guarded connection to the sandbox database."""
        return guarded_connect(self.db_dsn, allowed_hosts=self.allowed_hosts, **kwargs)

    def snapshot(self) -> None:
        self._state = snapshot_over_connection(self._connection())

    def restore(self) -> None:
        """Back to the last snapshot and reset stub counters (FR-9, S1-B-02, S3-B-01)."""
        self.last_restore_ms = restore_over_connection(self._connection(), self._state)
        self._reset_stubs()

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def __enter__(self) -> DriverSandbox:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    def up(self) -> None:
        raise RuntimeError("the host starts the sandbox (DockerSandbox.up), not the driver")

    def down(self) -> None:
        raise RuntimeError("the host stops the sandbox (DockerSandbox.down), not the driver")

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

        return get_identities(self, n, mode, auth=self.auth, needs_auth=needs_auth)

    def stub_calls(self) -> dict[str, int]:
        """Calls recorded by each third-party stub since the last restore (FR-7, FR-16)."""
        from .stubs.server import fetch_stub_calls, parse_and_validate_counts

        control_url = os.environ.get("WS_STUB_CONTROL_URL", "http://stubs:9000")
        token = os.environ.get("WS_STUB_TOKEN", "")
        raw = fetch_stub_calls(control_url, token)
        return parse_and_validate_counts(raw)

    def stub_call_records(self) -> list[dict[str, Any]]:
        """Detailed list of recorded stub calls since the last restore."""
        from .stubs.server import fetch_stub_calls, parse_and_validate_records

        control_url = os.environ.get("WS_STUB_CONTROL_URL", "http://stubs:9000")
        token = os.environ.get("WS_STUB_TOKEN", "")
        raw = fetch_stub_calls(control_url, token)
        return parse_and_validate_records(raw)

    def _reset_stubs(self) -> None:
        """Reset third-party stub counters and verify they are all zero."""
        from .stubs.server import parse_and_validate_counts, reset_stub_calls

        control_url = os.environ.get("WS_STUB_CONTROL_URL", "http://stubs:9000")
        token = os.environ.get("WS_STUB_TOKEN", "")
        raw = reset_stub_calls(control_url, token)
        counts = parse_and_validate_counts(raw)
        if any(v != 0 for v in counts.values()):
            raise RuntimeError(f"Stub counters not zero after reset: {counts}")

    def _connection(self) -> psycopg.Connection:
        """One autocommit connection, kept open across runs and reopened if it broke."""
        if self._conn is None or self._conn.closed or self._conn.broken:
            self._conn = self.connect(autocommit=True)
        return self._conn
