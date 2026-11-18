"""Public pytest helpers used by generated tests (FR-24, PRD "Generated regression test").

    from writeskew.testing import burst, one_at_a_time, same_result

Built in S3-D-01 on top of the lane B sandbox/seed layer and the lane C burst/oracle engine.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from writeskew.core.interfaces import Executor, Oracle, Sandbox
from writeskew.core.models import (
    Boundary,
    Difference,
    HttpRequest,
    IdentityMode,
    NormalizedState,
    Rate,
    Run,
    SeedPlan,
)
from writeskew.oracle.compare import compare as oracle_compare
from writeskew.oracle.evidence import _score

TESTING_INPUT = "testing-input.json"
TESTING_OUTPUT = "testing-output.json"
_ID_WHERE_KEYS = frozenset({"id", "code", "key"})

__all__ = [
    "AppClient",
    "BurstRuns",
    "SandboxDb",
    "burst",
    "init_driver_snapshot",
    "one_at_a_time",
    "same_result",
]


@dataclass
class BurstRuns:
    """States returned by ``burst()``, paired with the batch size and computed rate."""

    states: list[NormalizedState]
    n: int
    rate: Rate = field(default_factory=lambda: Rate(violations=0, bursts=0))

    @property
    def metrics(self) -> dict[str, int | float | list[int]]:
        """Metrics of the last recorded burst state, or empty when no bursts ran."""
        return self.states[-1].metrics if self.states else {}


class SandboxDb:
    """Test-facing wrapper around a writeskew sandbox for boundary seeding."""

    def __init__(
        self,
        sandbox: Any,
        *,
        warmed_routes: set[str] | None = None,
    ) -> None:
        self.sandbox = sandbox
        self.identity: IdentityMode = IdentityMode.SAME_USER
        self.plan: SeedPlan = SeedPlan(identity=self.identity)
        self.warmed_routes: set[str] = warmed_routes if warmed_routes is not None else set()

    def seed(
        self,
        *,
        _identity: IdentityMode | str | None = None,
        **tables: list[dict[str, Any]],
    ) -> SeedPlan:
        """Record boundary seed rows (e.g. ``books=[{"id": 7, "stock": 1}]``)."""
        if _identity is not None:
            self.identity = IdentityMode(_identity)
        boundaries: list[Boundary] = []
        for table, rows in tables.items():
            for row in rows:
                boundaries.append(_row_to_boundary(table, row))
        self.plan = SeedPlan(boundaries=boundaries, identity=self.identity)
        return self.plan

    def reset(self) -> None:
        """Clear any boundary seed and reset identity mode to the default."""
        self.identity = IdentityMode.SAME_USER
        self.plan = SeedPlan(identity=self.identity)


class AppClient:
    """Test-facing client binding a sandbox (and optional fake executor/oracle for unit tests)."""

    def __init__(
        self,
        sandbox: Any,
        *,
        db: SandboxDb | None = None,
        executor: Executor | None = None,
        oracle: Oracle | None = None,
    ) -> None:
        self.sandbox = sandbox
        self.db = db
        self.executor = executor
        self.oracle = oracle


class _SeededSandbox:
    """Wrap a Sandbox so every ``restore()`` restores the snapshot and re-applies ``plan``."""

    def __init__(self, inner: Sandbox, plan: SeedPlan) -> None:
        self._inner = inner
        self._plan = plan

    def restore(self) -> None:
        self._inner.restore()
        if self._plan.boundaries or getattr(self._plan, "deletes", None):
            self._inner.seed(self._plan)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)


class _DriverRunInput(BaseModel):
    action: str  # "serial" | "burst"
    method: str
    path: str
    json_body: Any = None
    headers: dict[str, str] = Field(default_factory=dict)
    n: int
    attempts: int = 1
    warm_up: bool = True
    plan: SeedPlan = Field(default_factory=SeedPlan)
    identity: IdentityMode = IdentityMode.SAME_USER


class _DriverRunOutput(BaseModel):
    states: list[NormalizedState]


def _row_to_boundary(table: str, row: dict[str, Any]) -> Boundary:
    """Split a seed dict such as ``{"id": 7, "stock": 1}`` into ``where`` and ``set``."""
    if (
        "where" in row
        and "set" in row
        and isinstance(row["where"], dict)
        and isinstance(row["set"], dict)
    ):
        return Boundary(table=table, where=dict(row["where"]), set=dict(row["set"]))
    where_keys = [k for k in row if k in _ID_WHERE_KEYS or k.endswith("_id")]
    if where_keys and len(where_keys) < len(row):
        where = {k: row[k] for k in where_keys}
        set_vals = {k: v for k, v in row.items() if k not in where}
    elif len(row) >= 2:
        first_key = next(iter(row))
        where = {first_key: row[first_key]}
        set_vals = {k: v for k, v in row.items() if k != first_key}
    else:
        where = dict(row)
        set_vals = {}
    return Boundary(table=table, where=where, set=set_vals)


def _parse_request(
    request: tuple[Any, ...] | HttpRequest,
) -> tuple[str, str, Any, dict[str, str]]:
    """Normalize an ``HttpRequest`` or ``(method, path[, body[, headers]])`` tuple."""
    if isinstance(request, HttpRequest):
        return request.method.upper(), request.path, request.json_body, dict(request.headers)
    if not isinstance(request, tuple) or len(request) < 2 or len(request) > 4:
        raise ValueError(
            "request must be an HttpRequest or a (method, path[, json_body[, headers]]) tuple"
        )
    method = str(request[0]).upper()
    path = str(request[1])
    json_body = request[2] if len(request) >= 3 else None
    headers = dict(request[3]) if len(request) == 4 and request[3] is not None else {}
    return method, path, json_body, headers


def _resolve_sandbox(app_client: Any, db: Any) -> Any:
    if isinstance(app_client, AppClient):
        return app_client.sandbox
    if isinstance(db, SandboxDb):
        return db.sandbox
    return app_client


def _is_host_sandbox(sandbox: Any) -> bool:
    return callable(getattr(sandbox, "exec_in_driver", None)) and hasattr(sandbox, "out_dir")


def _build_copies(
    sandbox: Sandbox,
    method: str,
    path: str,
    json_body: Any,
    headers: dict[str, str],
    n: int,
    identity: IdentityMode,
) -> list[HttpRequest]:
    identities = sandbox.identities(n, identity)
    return [
        HttpRequest(
            method=method,
            path=path,
            headers={**headers, **id_headers},
            json_body=json_body,
        )
        for id_headers in identities
    ]


def _tag_copies(copies: Sequence[HttpRequest], burst_idx: int) -> list[HttpRequest]:
    return [
        copy.model_copy(
            update={
                "headers": {
                    **copy.headers,
                    "X-Writeskew-Request": f"b{burst_idx}-c{copy_idx}",
                }
            }
        )
        for copy_idx, copy in enumerate(copies)
    ]


def _cycle(copies: Sequence[HttpRequest], count: int) -> list[HttpRequest]:
    return [copies[i % len(copies)] for i in range(count)]


def _as_state(item: NormalizedState | Run) -> NormalizedState:
    if isinstance(item, NormalizedState):
        return item
    if isinstance(item, Run):
        return item.state
    raise TypeError(f"Expected NormalizedState or Run, got {type(item).__name__}")


def init_driver_snapshot(sandbox: Any) -> None:
    """Capture the baseline database snapshot inside the running driver container."""
    proc = sandbox.exec_in_driver(["python", "-m", "writeskew.testing", "snapshot"], check=False)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(f"Failed to capture initial driver snapshot: {detail}")


def _run_in_driver(sandbox: Any, payload: _DriverRunInput) -> list[NormalizedState]:
    out_dir = Path(sandbox.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    input_path = out_dir / TESTING_INPUT
    output_path = out_dir / TESTING_OUTPUT
    input_path.write_text(payload.model_dump_json(indent=2) + "\n", encoding="utf-8")
    output_path.unlink(missing_ok=True)

    proc = sandbox.exec_in_driver(["python", "-m", "writeskew.testing", "run"], check=False)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(
            f"writeskew.testing driver run failed (code {proc.returncode}): {detail}"
        )
    if not output_path.exists():
        raise RuntimeError(f"Driver did not write {output_path}")
    return _DriverRunOutput.model_validate_json(output_path.read_text(encoding="utf-8")).states


def one_at_a_time(
    app_client: Any,
    request: tuple[Any, ...] | HttpRequest,
    n: int,
    db: Any,
) -> NormalizedState:
    """Run ``n`` copies of ``request`` sequentially from the seeded snapshot."""
    if n < 1:
        raise ValueError("n must be >= 1")
    method, path, json_body, headers = _parse_request(request)
    plan = db.plan if isinstance(db, SandboxDb) else SeedPlan(identity=IdentityMode.SAME_USER)
    identity = db.identity if isinstance(db, SandboxDb) else IdentityMode.SAME_USER
    sandbox = _resolve_sandbox(app_client, db)

    if _is_host_sandbox(sandbox):
        states = _run_in_driver(
            sandbox,
            _DriverRunInput(
                action="serial",
                method=method,
                path=path,
                json_body=json_body,
                headers=headers,
                n=n,
                attempts=1,
                warm_up=False,
                plan=plan,
                identity=identity,
            ),
        )
        return states[0]

    executor = app_client.executor if isinstance(app_client, AppClient) else None
    if executor is None:
        raise ValueError("In-process one_at_a_time requires AppClient(..., executor=...)")

    seeded: Any = _SeededSandbox(sandbox, plan)
    copies = _build_copies(sandbox, method, path, json_body, headers, n, identity)
    run = executor.serial(seeded, copies)
    sandbox.restore()
    return run.state


def burst(
    app_client: Any,
    request: tuple[Any, ...] | HttpRequest,
    n: int,
    db: Any,
    attempts: int = 10,
) -> BurstRuns:
    """Run ``attempts`` synchronized bursts of ``n`` copies from the seeded snapshot."""
    if n < 1:
        raise ValueError("n must be >= 1")
    if attempts < 1:
        raise ValueError("attempts must be >= 1")
    method, path, json_body, headers = _parse_request(request)
    route_key = f"{method} {path}"
    plan = db.plan if isinstance(db, SandboxDb) else SeedPlan(identity=IdentityMode.SAME_USER)
    identity = db.identity if isinstance(db, SandboxDb) else IdentityMode.SAME_USER

    warm_up = True
    if isinstance(db, SandboxDb):
        warm_up = route_key not in db.warmed_routes
        db.warmed_routes.add(route_key)

    sandbox = _resolve_sandbox(app_client, db)
    if _is_host_sandbox(sandbox):
        states = _run_in_driver(
            sandbox,
            _DriverRunInput(
                action="burst",
                method=method,
                path=path,
                json_body=json_body,
                headers=headers,
                n=n,
                attempts=attempts,
                warm_up=warm_up,
                plan=plan,
                identity=identity,
            ),
        )
        return BurstRuns(states=states, n=n, rate=Rate(violations=0, bursts=len(states)))

    executor = app_client.executor if isinstance(app_client, AppClient) else None
    if executor is None:
        raise ValueError("In-process burst requires AppClient(..., executor=...)")

    seeded: Any = _SeededSandbox(sandbox, plan)
    copies = _build_copies(sandbox, method, path, json_body, headers, n, identity)
    if warm_up:
        warm_copies = _cycle(copies, max(20, len(copies)))
        for _ in range(3):
            executor.burst(seeded, warm_copies)

    states: list[NormalizedState] = []
    for attempt_idx in range(1, attempts + 1):
        run = executor.burst(seeded, _tag_copies(copies, attempt_idx))
        states.append(run.state)
    sandbox.restore()
    return BurstRuns(states=states, n=n, rate=Rate(violations=0, bursts=len(states)))


def same_result(
    serial: NormalizedState | Run,
    together: BurstRuns | NormalizedState | Run | Sequence[NormalizedState | Run],
    compare: list[str] | None = None,
) -> bool:
    """Return True if every burst state matches ``serial`` on ``compare`` metrics.

    When any burst differs, prints the reproduction rate and worst differences to stdout
    and returns False.
    """
    serial_state = _as_state(serial)
    if isinstance(together, BurstRuns):
        burst_states = list(together.states)
    elif isinstance(together, (NormalizedState, Run)):
        burst_states = [_as_state(together)]
    else:
        burst_states = [_as_state(item) for item in together]

    violations = 0
    worst_diffs: list[Difference] = []
    worst_score: tuple[float, int] | None = None
    allowed = set(compare) if compare else None

    for burst_state in burst_states:
        diffs = oracle_compare(serial_state, burst_state)
        if allowed is not None:
            diffs = [d for d in diffs if d.metric in allowed]
        if not diffs:
            continue
        violations += 1
        score = _score(diffs)
        if worst_score is None or score > worst_score:
            worst_diffs = diffs
            worst_score = score

    rate = Rate(violations=violations, bursts=len(burst_states))
    if isinstance(together, BurstRuns):
        together.rate = rate

    if violations > 0:
        summary = ", ".join(str(d) for d in worst_diffs)
        print(f"Race reproduced in {rate}: {summary}")
        return False
    return True


def _driver_main(argv: list[str] | None = None) -> int:
    from writeskew.execution.executor import SocketExecutor
    from writeskew.oracle.postgres import PostgresOracle
    from writeskew.sandbox.driver import DRIVER_OUT_DIR, DriverSandbox

    args = sys.argv[1:] if argv is None else argv
    if not args:
        sys.stderr.write("Usage: python -m writeskew.testing <snapshot|run>\n")
        return 2

    cmd = args[0]
    with DriverSandbox.from_handoff(DRIVER_OUT_DIR) as sandbox:
        if cmd == "snapshot":
            sandbox.snapshot()
            return 0
        if cmd != "run":
            sys.stderr.write(f"Unknown writeskew.testing command: {cmd}\n")
            return 2

        payload = _DriverRunInput.model_validate_json(
            (DRIVER_OUT_DIR / TESTING_INPUT).read_text(encoding="utf-8")
        )
        oracle = PostgresOracle(sandbox.connect)
        executor = SocketExecutor(oracle.normalize)
        effective_plan = payload.plan.model_copy(
            update={
                "identity": payload.identity,
                "users": max(payload.plan.users, payload.n),
            }
        )
        seeded: Any = _SeededSandbox(sandbox, effective_plan)
        copies = _build_copies(
            sandbox,
            payload.method,
            payload.path,
            payload.json_body,
            payload.headers,
            payload.n,
            payload.identity,
        )

        states: list[NormalizedState] = []
        if payload.action == "serial":
            states.append(executor.serial(seeded, copies).state)
        elif payload.action == "burst":
            if payload.warm_up:
                warm_copies = _cycle(copies, max(20, len(copies)))
                for _ in range(3):
                    executor.burst(seeded, warm_copies)
            for attempt_idx in range(1, payload.attempts + 1):
                run = executor.burst(seeded, _tag_copies(copies, attempt_idx))
                states.append(run.state)
        else:
            raise ValueError(f"Unknown action: {payload.action!r}")

        sandbox.restore()
        out_json = _DriverRunOutput(states=states).model_dump_json(indent=2) + "\n"
        (DRIVER_OUT_DIR / TESTING_OUTPUT).write_text(out_json, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(_driver_main())
