"""Stdio MCP server for AI coding agents (FR-26, S4-D-01).

Exposes writeskew's four agent tools over the official MCP Python SDK:
  writeskew_scan(path, routes=None, changed=False)
  writeskew_list_findings()
  writeskew_get_finding(id)
  writeskew_verify(id)
"""

from __future__ import annotations

import json
import tomllib
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP

from writeskew.cli import scan_on_host
from writeskew.core.config import CONFIG_FILE, Config, load
from writeskew.core.models import Difference, EvidenceLevel, Finding, ScanReport
from writeskew.output import explain, html_report, json_report
from writeskew.output.json_report import FINDINGS_FILE
from writeskew.pipeline import check_config
from writeskew.verify import read_records

SandboxFactory = Callable[[Path, Config], Any]


@dataclass
class _ServerState:
    app_dir: Path
    sandbox_factory: SandboxFactory | None = None


def _default_sandbox_factory(app_dir: Path, config: Config) -> Any:
    from writeskew.sandbox import DockerSandbox

    return DockerSandbox(app_dir, config)


def _compact_json(payload: dict[str, Any]) -> str:
    return json.dumps(payload, separators=(",", ":"))


def _resolve_app_dir(base_dir: Path, path: str) -> Path:
    stripped = path.strip()
    if not stripped or stripped == ".":
        return base_dir
    candidate = Path(stripped)
    return candidate.resolve() if candidate.is_absolute() else (base_dir / candidate).resolve()


def _normalize_routes(routes: list[str] | str | None) -> list[str]:
    if routes is None:
        return []
    if isinstance(routes, str):
        stripped = routes.strip()
        return [stripped] if stripped else []
    return [route.strip() for route in routes if route and route.strip()]


def _load_validated_config(app_dir: Path) -> Config:
    try:
        config = load(app_dir)
        check_config(config)
    except tomllib.TOMLDecodeError as err:
        raise ValueError(f"{app_dir / CONFIG_FILE}: {err}") from err
    if not (app_dir / config.app.compose).exists():
        raise ValueError(f"no {config.app.compose} in {app_dir}")
    return config


def _load_report(app_dir: Path) -> tuple[Path, ScanReport]:
    out_dir = app_dir / ".writeskew"
    findings_path = out_dir / FINDINGS_FILE
    if not findings_path.is_file():
        raise ValueError(f"no {findings_path} — run writeskew_scan first.")
    return out_dir, json_report.read(out_dir)


def _find_by_id(report: ScanReport, finding_id: str) -> Finding:
    wanted = finding_id.strip().upper()
    finding = next((f for f in report.findings if f.id.upper() == wanted), None)
    if finding is None:
        raise ValueError(f"finding {finding_id} not found.")
    return finding


def _finding_summary(finding: Finding) -> dict[str, Any]:
    return {
        "id": finding.id,
        "route": finding.route,
        "bug_class": finding.bug_class.value,
        "level": finding.level.value,
        "rate": str(finding.rate),
        "headline": finding.headline,
    }


def _serialize_differences(differences: Sequence[Difference]) -> list[dict[str, Any]]:
    return [
        {
            "metric": diff.metric,
            "serial": diff.serial,
            "burst": diff.burst,
            "summary": str(diff),
        }
        for diff in differences
    ]


def _fix_guidance(finding: Finding) -> tuple[str, str]:
    try:
        parts = explain.render(finding)
    except ValueError:
        parts = explain.split(explain.template(finding.bug_class))
    return parts.get("fix", ""), parts.get("example", "")


def _register_tools(mcp: FastMCP, state: _ServerState) -> dict[str, Callable[..., str]]:
    @mcp.tool(structured_output=False)
    def writeskew_scan(
        path: str = ".",
        routes: list[str] | str | None = None,
        changed: bool = False,
    ) -> str:
        """Scan a FastAPI + SQLAlchemy + PostgreSQL app in the Docker sandbox for race conditions.

        When to call: after editing or writing data-changing endpoints, or at the start of a task
        to discover existing race bugs. Pass `routes` (e.g. `["POST /checkout"]`) to narrow a scan
        to specific routes instead of scanning the whole app.
        Cost: ~20-90 s for a full scan, or ~10-15 s when scoped with `routes`.
        Evidence levels: `reproduced` means a burst differed from one-at-a-time in >=2 bursts
        (fails the build); `suspected` means a read-then-write SQL pattern had <=1 violation (never
        fails the build); `fix_verified` means 0 violations in 50 bursts after a fix (closes it).
        """
        if changed:
            raise ValueError(
                "writeskew_scan with changed=True is not built yet (task S4-A-90); "
                "pass routes=[...] or scan the app directory."
            )
        app_dir = _resolve_app_dir(state.app_dir, path)
        config = _load_validated_config(app_dir)
        factory = state.sandbox_factory or _default_sandbox_factory
        route_list = _normalize_routes(routes)
        report = scan_on_host(app_dir, config, factory(app_dir, config), routes=route_list)
        state.app_dir = app_dir
        return _compact_json(
            {
                "app": report.app.name,
                "exit_code": report.exit_code,
                "duration_s": report.duration_s,
                "routes_total": report.routes_total,
                "routes_changing_data": report.routes_changing_data,
                "targets": report.targets,
                "findings": [_finding_summary(f) for f in report.findings],
                "passed": report.passed,
                "nondeterministic": report.nondeterministic,
                "skipped": report.skipped,
            }
        )

    @mcp.tool(structured_output=False)
    def writeskew_list_findings() -> str:
        """List finding IDs, routes, bug classes, evidence levels, rates, and headlines.

        When to call: after `writeskew_scan`, or when `.writeskew/writeskew-findings.json` already
        exists, to see which findings need inspection with `writeskew_get_finding`.
        Cost: <0.1 s (reads saved `.writeskew/writeskew-findings.json`; does not start Docker).
        Evidence levels: `reproduced` (fails build, >=2 burst violations), `suspected` (<=1
        violation, advisory only), `fix_verified` (0 of 50 bursts after a fix, closes the finding).
        """
        _, report = _load_report(state.app_dir)
        return _compact_json(
            {
                "app": report.app.name,
                "exit_code": report.exit_code,
                "findings": [_finding_summary(f) for f in report.findings],
            }
        )

    @mcp.tool(structured_output=False)
    def writeskew_get_finding(id: str) -> str:
        """Get full evidence for one finding: timeline, code lines, difference, and fix advice.

        When to call: for each `reproduced` (or `suspected`) finding from `writeskew_scan` or
        `writeskew_list_findings`, before editing application code to fix the race.
        Cost: <0.1 s (reads saved `.writeskew/writeskew-findings.json`; does not start Docker).
        Evidence levels: `reproduced` (proven race; fix and verify with `writeskew_verify`),
        `suspected` (SQL pattern only; inspect if risky), `fix_verified` (0 of 50 bursts, closed).
        """
        _, report = _load_report(state.app_dir)
        finding = _find_by_id(report, id)
        fix, fix_example = _fix_guidance(finding)
        return _compact_json(
            {
                "id": finding.id,
                "route": finding.route,
                "bug_class": finding.bug_class.value,
                "level": finding.level.value,
                "rate": str(finding.rate),
                "n": finding.n,
                "smallest_n": finding.smallest_n,
                "identity": finding.identity.value,
                "headline": finding.headline,
                "explanation": finding.explanation,
                "read_site": str(finding.read_site) if finding.read_site is not None else None,
                "write_site": str(finding.write_site) if finding.write_site is not None else None,
                "read_sql": finding.read_sql,
                "write_sql": finding.write_sql,
                "differences": _serialize_differences(finding.differences),
                "timeline": [
                    {
                        "t_ms": event.t_ms,
                        "request": event.request,
                        "action": event.action,
                        "detail": event.detail,
                        "call_site": (
                            str(event.call_site) if event.call_site is not None else None
                        ),
                    }
                    for event in finding.timeline
                ],
                "fix": fix,
                "fix_example": fix_example,
                "test_path": finding.test_path,
            }
        )

    @mcp.tool(structured_output=False)
    def writeskew_verify(id: str) -> str:
        """Rerun a finding's target 50 times in the Docker sandbox after a code fix.

        When to call: immediately after applying a fix for a finding from `writeskew_get_finding`
        to prove the race is gone. Re-discovers the route so moved line numbers are handled.
        Cost: ~15-45 s (starts sandbox, runs 50 bursts against PostgreSQL, updates saved reports).
        Evidence levels: returns `fix_verified` (`fix_verified: true`) only with 0 violations in
        50 bursts (closes the finding); any violation keeps it `reproduced` with the new rate.
        (`suspected` findings only matched the SQL pattern with <=1 violation and do not fail.)
        """
        out_dir, stored = _load_report(state.app_dir)
        finding = _find_by_id(stored, id)
        records = read_records(out_dir)
        if records is None or records.get(finding.id) is None:
            raise ValueError(
                f"no saved scan state for {finding.id} in {out_dir}: run writeskew_scan again."
            )
        config = _load_validated_config(state.app_dir)
        factory = state.sandbox_factory or _default_sandbox_factory
        updated = scan_on_host(
            state.app_dir, config, factory(state.app_dir, config), verify=finding.id
        )
        result = _find_by_id(updated, finding.id)
        if (out_dir / html_report.REPORT_FILE).exists():
            html_report.write(updated, out_dir)
        return _compact_json(
            {
                "id": result.id,
                "route": result.route,
                "bug_class": result.bug_class.value,
                "level": result.level.value,
                "fix_verified": result.level is EvidenceLevel.FIX_VERIFIED,
                "rate": str(result.rate),
                "violations": result.rate.violations,
                "bursts": result.rate.bursts,
                "differences": _serialize_differences(result.differences),
            }
        )

    return {
        "writeskew_scan": writeskew_scan,
        "writeskew_list_findings": writeskew_list_findings,
        "writeskew_get_finding": writeskew_get_finding,
        "writeskew_verify": writeskew_verify,
    }


def create_server(
    app_dir: Path = Path("."),
    *,
    sandbox_factory: SandboxFactory | None = None,
) -> FastMCP:
    """Build a FastMCP server bound to `app_dir` (and optional sandbox factory)."""
    state = _ServerState(app_dir=Path(app_dir).resolve(), sandbox_factory=sandbox_factory)
    mcp = FastMCP("writeskew")
    _register_tools(mcp, state)
    return mcp


def run_stdio(app_dir: Path = Path(".")) -> None:
    """Run the writeskew MCP server over stdio."""
    create_server(app_dir).run(transport="stdio")


_DEFAULT_STATE = _ServerState(app_dir=Path(".").resolve())
server = FastMCP("writeskew")
_DEFAULT_TOOLS = _register_tools(server, _DEFAULT_STATE)
writeskew_scan = _DEFAULT_TOOLS["writeskew_scan"]
writeskew_list_findings = _DEFAULT_TOOLS["writeskew_list_findings"]
writeskew_get_finding = _DEFAULT_TOOLS["writeskew_get_finding"]
writeskew_verify = _DEFAULT_TOOLS["writeskew_verify"]

__all__ = [
    "create_server",
    "run_stdio",
    "server",
    "writeskew_get_finding",
    "writeskew_list_findings",
    "writeskew_scan",
    "writeskew_verify",
]
