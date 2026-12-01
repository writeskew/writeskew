"""The scan pipeline (S1-D-01). The steps are in docs/architecture.md, "Pipeline and seams".

It depends on the protocols in core/interfaces.py only; the CLI passes the real classes.

    scan()         up, then scan_inside(), then down: down always runs, even after an error.
    scan_inside()  everything that talks to the app or its database: routes, dry run,
                   targets, then for each target and identity mode: seed, snapshot, and
                   detect (oracle/evidence.py, ADR-0003); then one impact burst for a
                   Reproduced finding.

The real API and database answer only inside the sandbox network, so `writeskew scan`
runs scan_inside() in the driver container (`writeskew _inner`, see cli.py), and scan()
serves tests and in-process use.

Rules (product decisions, S1-D-01):
- A target with no violation in any identity mode passes: its route goes in `passed`.
- A target whose one-at-a-time runs disagree in any identity mode is nondeterministic
  (FR-14, S2-C-01): its route goes in `nondeterministic`, never in `findings`, and the
  remaining identity modes are not tried.
- The identity modes are tried in config order, and the first one that gives Reproduced
  (2 violations or more, ADR-0003) stops the search (S2-C-02). If none does, the mode with
  the most violations (then fewest bursts) gives a Suspected finding: 1 violation, which
  never fails the build. 0 violations in every mode is a pass, not a finding.
- One finding per route, from that mode. Findings are numbered WS-001, ... in route order.
- `Finding.rate` and `Finding.n` describe the detection bursts. For a Reproduced finding,
  `serial`, `worst_burst`, `differences` and the headline come from the impact burst (or
  from detection, if the impact burst happened to miss).
"""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from enum import Enum
from pathlib import Path

from writeskew import __version__
from writeskew.core.config import Config, ScanSection
from writeskew.core.interfaces import Discovery, Executor, Oracle, Sandbox
from writeskew.core.models import (
    AppInfo,
    BugClass,
    EvidenceLevel,
    Finding,
    HttpRequest,
    IdentityMode,
    RequestTrace,
    Route,
    RunKind,
    ScanReport,
    SeedPlan,
    Target,
)
from writeskew.oracle.evidence import (
    IMPACT,
    TargetResult,
    detection_policy,
    format_mode_rates,
    level,
    run_target,
    shrink,
)
from writeskew.oracle.timeline import build_timeline
from writeskew.output.explain import explanation
from writeskew.output.headline import headline

STACK = "FastAPI, SQLAlchemy 2, PostgreSQL"  # the one stack of v0.1; detection is S4-D-04

SandboxFactory = Callable[[Path, Config], Sandbox]


def app_info(app_dir: Path) -> AppInfo:
    return AppInfo(name=Path(app_dir).resolve().name, stack=STACK)


def check_config(config: Config) -> None:
    """Refuse a config the scan cannot run, before it starts anything. Raises ValueError."""
    if not config.scan.identities:
        modes = ", ".join(f'"{mode.value}"' for mode in IdentityMode)
        raise ValueError(f"[scan] identities is empty: list at least one of {modes}")


def scan(
    app_dir: Path,
    config: Config,
    discovery: Discovery,
    sandbox_factory: SandboxFactory,
    executor: Executor,
    oracle: Oracle,
    *,
    routes: Sequence[str] = (),
    on_finding: Callable[[Finding, SeedPlan, list[HttpRequest]], None] | None = None,
) -> ScanReport:
    """The whole scan in one process: start the sandbox, scan, and always stop it."""
    sandbox = sandbox_factory(app_dir, config)
    try:
        sandbox.up()
        return scan_inside(
            sandbox,
            config,
            discovery,
            executor,
            oracle,
            app=app_info(app_dir),
            routes=routes,
            on_finding=on_finding,
        )
    finally:
        sandbox.down()


def scan_inside(
    sandbox: Sandbox,
    config: Config,
    discovery: Discovery,
    executor: Executor,
    oracle: Oracle,
    *,
    app: AppInfo,
    routes: Sequence[str] = (),
    changed_lines: dict[str, list[tuple[int, int]]] | None = None,
    app_dir: Path | None = None,
    max_targets: int | None = None,
    on_finding: Callable[[Finding, SeedPlan, list[HttpRequest]], None] | None = None,
) -> ScanReport:
    """Every step that needs the running app. The caller starts and stops the sandbox.

    `on_finding` is told each finding with the seed plan and the copies it was found with
    (what `writeskew verify` needs later, S4-C-01)."""
    check_config(config)
    started_at = datetime.now(UTC)
    clock = time.monotonic()
    all_routes = discovery.routes(sandbox)
    selected_routes = _select_routes(all_routes, routes) if routes else all_routes
    sandbox.snapshot()  # the app's own data, so that the dry run's writes can be undone
    traces = discovery.dry_run(sandbox, selected_routes)
    sandbox.restore()
    targets = discovery.targets(traces, selected_routes)
    if routes:
        allowed_keys = {r.key for r in selected_routes}
        targets = [t for t in targets if t.route.key in allowed_keys]
    if changed_lines is not None:
        from writeskew.discovery.changed import filter_targets_by_changed

        targets = filter_targets_by_changed(targets, traces, changed_lines, app_dir=app_dir)

    position = {route.key: i for i, route in enumerate(all_routes)}
    trace_of = {trace.route: trace for trace in traces}
    findings: list[Finding] = []
    passed: list[str] = []
    nondeterministic: list[str] = []
    skipped: dict[str, str] = {}
    selected_keys = {r.key for r in selected_routes}
    for r in selected_routes:
        if getattr(r, "skip_reason", None):
            skipped[r.key] = r.skip_reason
    for t in traces:
        if t.route in selected_keys and t.route not in skipped:
            reason = getattr(t, "skip_reason", None)
            if not reason and t.status_code >= 400:
                from writeskew.discovery.dryrun import skip_reason_for_status

                reason = skip_reason_for_status(t.status_code)
            if reason:
                skipped[t.route] = reason

    ordered_targets = sorted(
        targets,
        key=lambda t: (-t.risk, position.get(t.route.key, len(position))),
    )
    if max_targets is not None:
        ordered_targets = ordered_targets[:max_targets]

    for target in ordered_targets:
        if target.route.key not in trace_of:
            raise ValueError(f"{target.route.key}: discovery returned a target without a dry run")
        outcome = _check(
            sandbox,
            config.scan,
            discovery,
            executor,
            oracle,
            target,
            trace_of[target.route.key],
            finding_id=f"WS-{len(findings) + 1:03d}",
            on_finding=on_finding,
        )
        if outcome is Verdict.PASSED:
            passed.append(target.route.key)
        elif outcome is Verdict.NONDETERMINISTIC:
            nondeterministic.append(target.route.key)
        else:
            findings.append(outcome)

    return ScanReport(
        tool_version=__version__,
        app=app,
        started_at=started_at,
        duration_s=round(time.monotonic() - clock, 3),
        routes_total=len(all_routes),
        routes_changing_data=sum(1 for route in all_routes if route.changes_data),
        targets=len(ordered_targets),
        findings=findings,
        passed=passed,
        nondeterministic=nondeterministic,
        skipped=skipped,
    )


def _select_routes(all_routes: Sequence[Route], specs: Sequence[str]) -> list[Route]:
    """Match `--route` selectors (either `'METHOD /path'` or `'/path'`) against mapped routes."""
    matched: set[str] = set()
    for raw in specs:
        cleaned = " ".join(raw.strip().split())
        if " " in cleaned:
            hits = [r for r in all_routes if r.key.upper() == cleaned.upper()]
        else:
            hits = [r for r in all_routes if r.path == cleaned]
        if not hits:
            available = ", ".join(r.key for r in all_routes)
            raise ValueError(f"unknown route {raw!r}; available routes: {available}")
        matched.update(r.key for r in hits)
    return [r for r in all_routes if r.key in matched]


class Verdict(Enum):
    """What a target ends as when it is not a finding."""

    PASSED = "passed"
    NONDETERMINISTIC = "nondeterministic"


def _check(
    sandbox: Sandbox,
    scan_config: ScanSection,
    discovery: Discovery,
    executor: Executor,
    oracle: Oracle,
    target: Target,
    trace: RequestTrace,
    *,
    finding_id: str,
    on_finding: Callable[[Finding, SeedPlan, list[HttpRequest]], None] | None = None,
) -> Finding | Verdict:
    """Detect in the identity modes, in config order, and stop at the first one that gives
    Reproduced (S2-C-02). Without one, the mode with the most violations gives a Suspected
    finding (0 violations in every mode passes). A Reproduced bug also gets its impact burst."""
    tried: list[tuple[IdentityMode, SeedPlan, list[HttpRequest], TargetResult]] = []
    for mode in scan_config.identities:
        plan = _seed(sandbox, discovery, target, trace, mode, scan_config)
        copies = _copies(
            sandbox, target.route, scan_config.burst_size, mode, bug_class=target.likely_class
        )
        result = run_target(
            sandbox, executor, copies, detection_policy(scan_config, warm_up=not tried)
        )
        sandbox.restore()  # back to the seeded data, so that the next seed starts clean
        if result.nondeterministic:
            return Verdict.NONDETERMINISTIC
        tried.append((mode, plan, copies, result))
        if level(result.rate) is EvidenceLevel.REPRODUCED:
            break
    mode, plan, detected_copies, detected = max(
        tried, key=lambda t: (t[3].rate.violations, -t[3].rate.bursts)
    )
    if detected.rate.violations == 0:
        return Verdict.PASSED

    evidence = level(detected.rate)
    shown = detected
    smallest_n: int | None = None
    if evidence is EvidenceLevel.REPRODUCED:
        smallest_n = shrink(sandbox, executor, detected_copies)
        if len(detected_copies) > 2:
            sandbox.restore()
        _seed(sandbox, discovery, target, trace, mode, scan_config)
        copies = _copies(
            sandbox, target.route, scan_config.impact_size, mode, bug_class=target.likely_class
        )
        impact = run_target(sandbox, executor, copies, IMPACT)
        sandbox.restore()
        if impact.worst is not None:
            shown = impact
    assert shown.worst is not None  # it has at least one violation
    serial = shown.runs[0].state
    differences = oracle.compare(serial, shown.worst)

    worst_burst_idx = 1
    worst_run = None
    burst_idx = 0
    for r in shown.runs:
        if r.kind == RunKind.BURST:
            burst_idx += 1
            if r.state == shown.worst:
                worst_burst_idx = burst_idx
                worst_run = r
                break

    timeline = build_timeline(
        trace_dir=sandbox.trace_dir,
        worst_burst_id=worst_burst_idx,
        statuses=worst_run.statuses if worst_run else [],
        target=target,
        boundary=plan.boundaries,
    )

    finding = Finding(
        id=finding_id,
        route=target.route.key,
        bug_class=target.likely_class,
        level=evidence,
        rate=detected.rate,
        n=scan_config.burst_size,
        smallest_n=smallest_n,
        identity=mode,
        boundary=plan.boundaries,
        serial=serial,
        worst_burst=shown.worst,
        differences=differences,
        read_sql=target.read_sql,
        write_sql=target.write_sql,
        read_site=target.read_site,
        write_site=target.write_site,
        timeline=timeline,
        headline=headline(plan.boundaries, shown.runs[-1].n, differences),
    )
    mode_note = format_mode_rates([(m, r.rate) for m, _, _, r in tried])
    try:
        text = explanation(finding)
    except ValueError:
        text = ""
    # S4-A-04: Show target.reason for Suspected findings (or when explanation couldn't be rendered)
    if (evidence is EvidenceLevel.SUSPECTED and target.reason) or (not text and target.reason):
        text = target.reason
    if mode_note:
        text = f"{text} {mode_note}".strip()
    if text:
        finding = finding.model_copy(update={"explanation": text})
    if on_finding is not None:
        on_finding(finding, plan, detected_copies)
    return finding


def _seed(
    sandbox: Sandbox,
    discovery: Discovery,
    target: Target,
    trace: RequestTrace,
    mode: IdentityMode,
    scan_config: ScanSection,
) -> SeedPlan:
    """Put the checked values at their limit for this identity mode, then snapshot."""
    plan = discovery.boundary_plan(target, trace)
    users = max(plan.users, scan_config.burst_size, scan_config.impact_size)
    plan = plan.model_copy(update={"identity": mode, "users": users})
    sandbox.seed(plan)
    sandbox.snapshot()
    return plan


def _copies(
    sandbox: Sandbox,
    route: Route,
    n: int,
    mode: IdentityMode,
    *,
    bug_class: BugClass | None = None,
) -> list[HttpRequest]:
    """n copies of the dry run's request, one identity each.

    For a retry target (or any route where discovery recorded headers in `Route.headers`,
    S3-A-02), every copy carries the same `Idempotency-Key`.
    """
    if route.example_body is None and route.request_schema is not None:
        raise ValueError(
            f"{route.key}: no example_body from the dry run, so the copies have no body "
            "(discovery must fill Route.example_body with the body it sent)"
        )
    path = _concrete_path(route)
    route_headers: dict[str, str] = dict(getattr(route, "headers", None) or {})
    if bug_class is BugClass.RETRY_DUPLICATION and not any(
        k.lower() == "idempotency-key" for k in route_headers
    ):
        slug = path.strip("/").replace("/", "-") or "root"
        route_headers["Idempotency-Key"] = f"ws-retry-{route.method.lower()}-{slug}"
    return [
        HttpRequest(
            method=route.method,
            path=path,
            headers={**route_headers, **identity},
            json_body=route.example_body,
        )
        for identity in sandbox.identities(n, mode)
    ]


def _concrete_path(route: Route) -> str:
    """The path with its parameters filled in, from values the dry run left in path_params."""
    if "{" not in route.path:
        return route.path
    values = {k: v for k, v in route.path_params.items() if not isinstance(v, dict | list)}
    try:
        return route.path.format(**values)
    except KeyError as missing:
        raise ValueError(
            f"{route.key}: no value for path parameter {missing} (discovery must leave the "
            "dry run's value in Route.path_params)"
        ) from None
