"""Contracts between the lanes. Contract version 0.1 (draft, approved at the 1 Nov kickoff).

Every lane builds against these shapes and the fixtures in tests/fixtures/, so no lane
waits for another. Rules:

* A change to this file needs approval from the owners of every lane that reads or
  writes the changed model (see CODEOWNERS). Say "contract change" in the PR title.
* Add fields with defaults. Do not rename or remove a field without a contract change PR.
* Bump CONTRACT_VERSION on any change that breaks a fixture.

Who produces and who consumes each model:

    Route, CallSite, SqlEvent, RequestTrace, Target   A (discovery)  ->  B, C, D
    IdentityMode, Boundary, SeedPlan, HttpRequest      B (sandbox)    ->  C
    NormalizedState, Run, Difference                   C (execution)  ->  D
    TimelineEvent, Finding, ScanReport                 C + D          ->  D, E (report UI)
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

CONTRACT_VERSION = "0.1"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=False)


# --------------------------------------------------------------------------
# Lane A: discovery
# --------------------------------------------------------------------------


class Route(_Model):
    """One HTTP operation from the app's OpenAPI schema (FR-1)."""

    method: str = Field(description="Upper case: POST, PUT, PATCH, DELETE, GET")
    path: str = Field(description="OpenAPI path template, e.g. /books/{book_id}")
    operation_id: str | None = None
    changes_data: bool = Field(description="True for POST, PUT, PATCH and DELETE")
    request_schema: dict[str, Any] | None = None
    example_body: dict[str, Any] | None = Field(
        default=None, description="A valid body for the dry run (FR-3)"
    )
    path_params: dict[str, Any] = Field(default_factory=dict)
    headers: dict[str, str] = Field(
        default_factory=dict,
        description="Headers to send with requests, e.g. Idempotency-Key (FR-3)",
    )
    needs_auth: bool = False
    skip_reason: str | None = Field(
        default=None, description="Why this route was skipped in dry run (internal)"
    )

    @property
    def key(self) -> str:
        return f"{self.method} {self.path}"


class CallSite(_Model):
    """The nearest application stack frame for a SQL statement (FR-20)."""

    file: str = Field(description="Path relative to the app root, e.g. app/checkout.py")
    line: int
    function: str

    def __str__(self) -> str:
        return f"{self.file}:{self.line}"


class SqlKind(StrEnum):
    SELECT = "select"
    INSERT = "insert"
    UPDATE = "update"
    DELETE = "delete"
    OTHER = "other"


class SqlEvent(_Model):
    """One SQL statement seen by the in-app hook. One JSON line in the trace file.

    Written by writeskew/agent (runs inside the app container), read by discovery.
    """

    ts_ns: int = Field(description="time.monotonic_ns() in the app process")
    pid: int
    request_id: str | None = Field(
        default=None, description="Value of the X-Writeskew-Request header, if any"
    )
    connection_id: int = Field(description="id() of the DBAPI connection")
    txn_seq: int = Field(description="Transaction number on this connection, from 1")
    kind: SqlKind
    statement: str
    parameters: dict[str, Any] | list[Any] | None = None
    tables: list[str] = Field(default_factory=list)
    for_update: bool = False
    call_site: CallSite | None = None


class RequestTrace(_Model):
    """All SQL for one request of the dry run (FR-3)."""

    request_id: str
    route: str = Field(description="Route.key, e.g. 'POST /checkout'")
    status_code: int
    events: list[SqlEvent]
    skip_reason: str | None = Field(
        default=None, description="Why this route was skipped in dry run (internal)"
    )
    stub_calls: int = Field(
        default=0, description="Total third-party stub calls during this request (FR-16, S3-A-02)"
    )


class BugClass(StrEnum):
    LIMIT_OVERRUN = "limit_overrun"
    DUPLICATE_CREATION = "duplicate_creation"
    LOST_UPDATE = "lost_update"
    RETRY_DUPLICATION = "retry_duplication"


class Target(_Model):
    """A route that reads a table and later writes it with no protection (FR-4)."""

    route: Route
    table: str
    likely_class: BugClass
    read_sql: str
    write_sql: str
    read_site: CallSite | None
    write_site: CallSite | None
    checked_columns: list[str] = Field(
        default_factory=list, description="Columns read, then written (e.g. books.stock)"
    )
    risk: int = Field(default=0, description="Higher first. FR-5 ranking (P1, stretch)")
    reason: str = Field(
        default="", description="One sentence on why this is a target (FR-4, S4-A-04)"
    )


# --------------------------------------------------------------------------
# Lane B: sandbox
# --------------------------------------------------------------------------


class IdentityMode(StrEnum):
    SAME_USER = "same-user"
    MANY_USERS = "many-users"


class Boundary(_Model):
    """Put one checked value at its limit before every run (FR-10)."""

    table: str
    where: dict[str, Any] = Field(description="Primary key columns, e.g. {'id': 7}")
    set: dict[str, Any] = Field(description="Columns to set, e.g. {'stock': 1}")
    reason: str = Field(default="", description="Why this value, for the report")


class SeedPlan(_Model):
    boundaries: list[Boundary] = Field(default_factory=list)
    identity: IdentityMode = IdentityMode.MANY_USERS
    users: int = 20


class HttpRequest(_Model):
    """One copy of the request, ready to send. Headers carry the identity (FR-11)."""

    method: str
    path: str = Field(description="Concrete path, e.g. /books/7")
    headers: dict[str, str] = Field(default_factory=dict)
    json_body: dict[str, Any] | list[Any] | None = None

    def to_bytes(self, host: str) -> bytes:
        """HTTP/1.1 bytes. The burst engine holds back the last byte."""
        import json

        body = (
            b""
            if self.json_body is None
            else json.dumps(self.json_body, separators=(",", ":")).encode()
        )
        lines = [f"{self.method} {self.path} HTTP/1.1", f"Host: {host}"]
        headers = {"Connection": "close", **self.headers}
        if self.json_body is not None:
            headers.setdefault("Content-Type", "application/json")
        headers["Content-Length"] = str(len(body))
        lines += [f"{k}: {v}" for k, v in headers.items()]
        return ("\r\n".join(lines) + "\r\n\r\n").encode() + body


# --------------------------------------------------------------------------
# Lane C: execution and oracle
# --------------------------------------------------------------------------


class NormalizedState(_Model):
    """The result of a run after normalization (FR-16).

    Flat metric names, so the compare list in generated tests reads naturally:
      "<table>.count"            row count
      "<table>.<column>.sum"     sum of a numeric column
      "<table>.<column>.dupes"   number of duplicate values in a column
      "response.codes"           sorted set of HTTP status codes
      "stub.<name>.calls"        calls to a stubbed third party (FR-16, retry class)
    Not included on purpose: which request won, generated IDs, timestamps, row order.
    """

    metrics: dict[str, int | float | list[int]]


class RunKind(StrEnum):
    SERIAL = "serial"
    BURST = "burst"


class Run(_Model):
    kind: RunKind
    n: int
    statuses: list[int]
    state: NormalizedState
    release_spread_us: float | None = Field(
        default=None, description="Burst only: first to last released byte"
    )
    started_at: datetime


class Difference(_Model):
    metric: str
    serial: int | float | list[int]
    burst: int | float | list[int]

    def __str__(self) -> str:
        return f"{self.metric}: one at a time {self.serial}, at once {self.burst}"


class EvidenceLevel(StrEnum):
    REPRODUCED = "reproduced"  # differed in >= 2 bursts. Fails the build.
    FIX_VERIFIED = "fix_verified"  # 0 violations in 50 bursts after a change.
    SUSPECTED = "suspected"  # SQL pattern only. Never fails the build.


class Rate(_Model):
    violations: int
    bursts: int

    def __str__(self) -> str:
        return f"{self.violations} of {self.bursts} bursts"


class TimelineEvent(_Model):
    """One step of the plain-language timeline (FR-21). Shown by the report UI."""

    t_ms: float = Field(description="Milliseconds from the first event of the burst")
    request: int = Field(description="0-based copy index; the UI labels it buyer A, B, ...")
    action: str = Field(description="read | write | commit | response")
    detail: str = Field(description="e.g. 'reads stock = 1' or '201 Created'")
    call_site: CallSite | None = None


# --------------------------------------------------------------------------
# Lane C + D: findings and the report
# --------------------------------------------------------------------------


class Finding(_Model):
    id: str = Field(pattern=r"^WS-\d{3,}$", description="WS-001, WS-002, ...")
    route: str = Field(description="Route.key")
    bug_class: BugClass
    level: EvidenceLevel
    rate: Rate
    n: int = Field(description="Copies per burst")
    smallest_n: int | None = Field(default=None, description="FR-19 shrink result (stretch)")
    identity: IdentityMode
    boundary: list[Boundary] = Field(default_factory=list)
    serial: NormalizedState
    worst_burst: NormalizedState
    differences: list[Difference]
    read_sql: str | None = None
    write_sql: str | None = None
    read_site: CallSite | None = None
    write_site: CallSite | None = None
    timeline: list[TimelineEvent] = Field(default_factory=list)
    headline: str = Field(description="One line: '1 copy in stock, 20 buyers at once.'")
    explanation: str = Field(default="", description="FR-21 plain-language text (lane E copy)")
    test_path: str | None = Field(default=None, description="Generated pytest file (FR-24)")


class AppInfo(_Model):
    name: str
    stack: str = Field(description="e.g. 'FastAPI, SQLAlchemy 2, PostgreSQL 16'")


class ScanReport(_Model):
    contract_version: str = CONTRACT_VERSION
    tool_version: str
    app: AppInfo
    started_at: datetime
    duration_s: float
    routes_total: int
    routes_changing_data: int
    targets: int
    findings: list[Finding] = Field(default_factory=list)
    passed: list[str] = Field(default_factory=list, description="Route keys with no finding")
    nondeterministic: list[str] = Field(default_factory=list, description="FR-14")
    skipped: dict[str, str] = Field(
        default_factory=dict, description="Route keys mapped to skip reason"
    )

    @property
    def exit_code(self) -> int:
        """FR-22: non-zero when any finding is Reproduced."""
        return 1 if any(f.level == EvidenceLevel.REPRODUCED for f in self.findings) else 0
