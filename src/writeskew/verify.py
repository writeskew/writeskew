"""`writeskew verify WS-001` (S4-C-01, FR-25): rerun one finding's target 50 times.

After a fix, a finding is Fix verified only when 50 bursts, the same size and the same
seed as detection, leave 0 violations. Any violation keeps it Reproduced, with the new rate.

What verify needs is kept next to the report, in `<app>/.writeskew/writeskew-verify.json`,
not in the ScanReport: that is a shared contract (core/models.py). It holds, for each
finding, the route, the identity mode, N, the boundary plan and the request copies.

Rules (product decisions, S4-C-01):
- Discovery runs again for that route only: the code changed, so the lines may have moved.
  The copies and the boundary plan are rebuilt from that fresh dry run.
- If the route no longer reads then writes (the fix removed the pattern), or the dry run no
  longer gives a request, the stored plan and copies are used. The evidence is the burst,
  not the pattern.
- The one-at-a-time baseline must agree with itself. If it does not, nothing is proven in
  either direction: that is an error (`VerifyError`), never Fix verified.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from pydantic import BaseModel, Field

from writeskew.core.config import Config
from writeskew.core.interfaces import Discovery, Executor, Oracle, Sandbox
from writeskew.core.models import (
    EvidenceLevel,
    Finding,
    HttpRequest,
    IdentityMode,
    Rate,
    ScanReport,
    SeedPlan,
)
from writeskew.oracle.evidence import BurstPolicy, run_target
from writeskew.pipeline import _copies, _select_routes

VERIFY_FILE = "writeskew-verify.json"
VERIFY_BURSTS = 50  # FR-25

FindingHook = Callable[[Finding, SeedPlan, list[HttpRequest]], None]


class VerifyError(RuntimeError):
    """Verify could not prove anything. The CLI exits with 2, never 0 or 1."""


class VerifyRecord(BaseModel):
    """What `verify` needs about one finding, saved by the scan that found it."""

    finding_id: str
    route: str
    identity: IdentityMode
    n: int = Field(description="Copies per burst at detection")
    plan: SeedPlan
    copies: list[HttpRequest]


class VerifyRecords(BaseModel):
    records: list[VerifyRecord] = Field(default_factory=list)

    def get(self, finding_id: str) -> VerifyRecord | None:
        wanted = finding_id.upper()
        return next((r for r in self.records if r.finding_id.upper() == wanted), None)


def collector(into: VerifyRecords) -> FindingHook:
    """A scan hook that remembers every finding's plan and copies in `into`."""

    def remember(finding: Finding, plan: SeedPlan, copies: list[HttpRequest]) -> None:
        into.records.append(
            VerifyRecord(
                finding_id=finding.id,
                route=finding.route,
                identity=finding.identity,
                n=finding.n,
                plan=plan,
                copies=copies,
            )
        )

    return remember


def write_records(records: VerifyRecords, out_dir: Path) -> Path:
    path = Path(out_dir) / VERIFY_FILE
    path.write_text(records.model_dump_json(indent=2) + "\n", encoding="utf-8")
    return path


def read_records(out_dir: Path) -> VerifyRecords | None:
    """The saved records, or None when no scan has written any."""
    path = Path(out_dir) / VERIFY_FILE
    if not path.exists():
        return None
    return VerifyRecords.model_validate_json(path.read_text(encoding="utf-8"))


def verify_policy(config: Config) -> BurstPolicy:
    """50 bursts, all of them (no early stop), warmed up like detection."""
    return BurstPolicy(
        max_bursts=VERIFY_BURSTS,
        stop_at=None,
        warm_up_rounds=3,
        warm_up_copies=config.scan.impact_size,
    )


def level_after_verify(rate: Rate) -> EvidenceLevel:
    """Fix verified only with 0 violations; any violation is still Reproduced (FR-25)."""
    return EvidenceLevel.FIX_VERIFIED if rate.violations == 0 else EvidenceLevel.REPRODUCED


def verify_inside(
    sandbox: Sandbox,
    config: Config,
    discovery: Discovery,
    executor: Executor,
    oracle: Oracle,
    finding: Finding,
    record: VerifyRecord,
) -> Finding:
    """Rerun the finding's target 50 times and return the finding with its new level and
    rate. The caller starts and stops the sandbox."""
    plan, copies = _fresh_plan_and_copies(sandbox, config, discovery, record)
    sandbox.seed(plan)
    sandbox.snapshot()
    result = run_target(sandbox, executor, copies, verify_policy(config))
    sandbox.restore()
    if result.nondeterministic:
        raise VerifyError(
            f"{record.route}: the one-at-a-time runs disagree, so 50 bursts would prove "
            "nothing. The route changes its own result (a clock, a random value)."
        )
    updated = {
        "level": level_after_verify(result.rate),
        "rate": result.rate,
        "n": len(copies),
    }
    if result.worst is not None:
        serial = result.runs[0].state
        updated.update(worst_burst=result.worst, differences=oracle.compare(serial, result.worst))
    return finding.model_copy(update=updated)


def _fresh_plan_and_copies(
    sandbox: Sandbox, config: Config, discovery: Discovery, record: VerifyRecord
) -> tuple[SeedPlan, list[HttpRequest]]:
    """From a new dry run of the route; the stored ones when discovery gives nothing."""
    scan_config = config.scan.model_copy(update={"burst_size": record.n})
    all_routes = discovery.routes(sandbox)
    selected = _select_routes(all_routes, [record.route])
    sandbox.snapshot()  # the dry run's writes are undone after it
    traces = discovery.dry_run(sandbox, selected)
    sandbox.restore()
    targets = [t for t in discovery.targets(traces, selected) if t.route.key == record.route]
    trace = next((t for t in traces if t.route == record.route), None)
    if not targets or trace is None:
        plan = _stored_plan(record, scan_config.impact_size)
        return plan, record.copies
    target = targets[0]
    fresh = discovery.boundary_plan(target, trace)
    users = max(fresh.users, record.n, scan_config.impact_size)
    plan = fresh.model_copy(update={"identity": record.identity, "users": users})
    copies = _copies(
        sandbox, target.route, record.n, record.identity, bug_class=target.likely_class
    )
    return plan, copies


def _stored_plan(record: VerifyRecord, impact_size: int) -> SeedPlan:
    users = max(record.plan.users, record.n, impact_size)
    return record.plan.model_copy(update={"identity": record.identity, "users": users})


def apply_to_report(report: ScanReport, finding: Finding) -> ScanReport:
    """The report with this finding replaced by its verified version."""
    findings = [finding if f.id == finding.id else f for f in report.findings]
    return report.model_copy(update={"findings": findings})


__all__ = [
    "VERIFY_BURSTS",
    "VERIFY_FILE",
    "VerifyError",
    "VerifyRecord",
    "VerifyRecords",
    "apply_to_report",
    "collector",
    "level_after_verify",
    "read_records",
    "verify_inside",
    "verify_policy",
    "write_records",
]
