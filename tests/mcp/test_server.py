"""Tests for the writeskew MCP server (`S4-D-01`, FR-26) using the in-memory MCP client."""

from __future__ import annotations

import importlib
import json
import subprocess
from pathlib import Path
from typing import Any

import anyio
import pytest
from mcp.shared.memory import create_connected_server_and_client_session
from mcp.types import TextContent
from typer.testing import CliRunner

import writeskew.cli as cli
from writeskew.cli import SCAN_INPUT, app
from writeskew.core.config import Config
from writeskew.core.models import (
    Difference,
    EvidenceLevel,
    HttpRequest,
    IdentityMode,
    Rate,
    ScanReport,
    SeedPlan,
)
from writeskew.mcp.server import create_server
from writeskew.output import json_report
from writeskew.output.json_report import FINDINGS_FILE
from writeskew.verify import VerifyRecord, VerifyRecords, write_records

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "scan_report_bookshop.json"
REPORT = ScanReport.model_validate_json(FIXTURE.read_text(encoding="utf-8"))
runner = CliRunner()


class FakeHostSandbox:
    """In-memory test stand-in for DockerSandbox supporting both scan and verify handoffs."""

    host_port = ("api", 8000)
    base_url = "http://api:8000"
    db_dsn = "postgresql://bookshop:bookshop@db:5432/bookshop"
    allowed_hosts = frozenset({"api", "db", "driver"})

    def __init__(
        self,
        app_dir: Path,
        *,
        scan_report: ScanReport = REPORT,
        verify_level: EvidenceLevel = EvidenceLevel.FIX_VERIFIED,
        verify_rate: Rate | None = None,
    ) -> None:
        self.app_dir = app_dir
        self.out_dir = app_dir / ".writeskew"
        self.trace_dir = self.out_dir / "trace"
        self.scan_report = scan_report
        self.verify_level = verify_level
        self.verify_rate = verify_rate or Rate(
            violations=0 if verify_level is EvidenceLevel.FIX_VERIFIED else 50,
            bursts=50,
        )
        self.calls: list[str] = []
        self.scan_inputs: list[cli.ScanInput] = []

    def up(self) -> None:
        self.calls.append("up")

    def down(self) -> None:
        self.calls.append("down")

    def exec_in_driver(
        self, cmd: list[str], check: bool = True
    ) -> subprocess.CompletedProcess[str]:
        self.calls.append(" ".join(cmd))
        handed = cli.ScanInput.model_validate_json(
            (self.out_dir / SCAN_INPUT).read_text(encoding="utf-8")
        )
        self.scan_inputs.append(handed)
        if handed.verify:
            stored = json_report.read(self.out_dir)
            updated_findings = []
            for finding in stored.findings:
                if finding.id == handed.verify:
                    diffs: list[Difference] = (
                        []
                        if self.verify_level is EvidenceLevel.FIX_VERIFIED
                        else list(finding.differences)
                    )
                    updated_findings.append(
                        finding.model_copy(
                            update={
                                "level": self.verify_level,
                                "rate": self.verify_rate,
                                "differences": diffs,
                            }
                        )
                    )
                else:
                    updated_findings.append(finding)
            updated = stored.model_copy(update={"findings": updated_findings})
            json_report.write(updated, self.out_dir)
        else:
            json_report.write(self.scan_report, self.out_dir)
            records = VerifyRecords(
                records=[
                    VerifyRecord(
                        finding_id=f.id,
                        route=f.route,
                        identity=f.identity,
                        n=f.n,
                        plan=SeedPlan(boundaries=f.boundary, identity=f.identity, users=20),
                        copies=[HttpRequest(method="POST", path="/checkout", json_body={"qty": 1})],
                    )
                    for f in self.scan_report.findings
                ]
            )
            write_records(records, self.out_dir)
        return subprocess.CompletedProcess(cmd, 0, "", "")


def _prepare_app(tmp_path: Path) -> Path:
    (tmp_path / "docker-compose.yml").write_text("services: {}\n", encoding="utf-8")
    return tmp_path


def _text(result: Any) -> str:
    assert result.content
    block = result.content[0]
    assert isinstance(block, TextContent)
    return block.text


def test_list_tools_exposes_all_four_tools_with_agent_guidance(tmp_path: Path) -> None:
    mcp = create_server(tmp_path)

    async def run() -> None:
        async with create_connected_server_and_client_session(mcp) as session:
            listed = await session.list_tools()
            tools = {tool.name: tool for tool in listed.tools}
            assert set(tools) == {
                "writeskew_scan",
                "writeskew_list_findings",
                "writeskew_get_finding",
                "writeskew_verify",
            }
            for name, tool in tools.items():
                desc = (tool.description or "").lower()
                assert "when to call" in desc, name
                assert "cost:" in desc and " s " in desc, name
                assert "reproduced" in desc and "suspected" in desc and "fix_verified" in desc, name

    anyio.run(run)


def test_scan_list_get_and_verify_fix_verified_end_to_end(tmp_path: Path) -> None:
    app_dir = _prepare_app(tmp_path)
    sandboxes: list[FakeHostSandbox] = []

    def factory(path: Path, _config: Config) -> FakeHostSandbox:
        sb = FakeHostSandbox(path, verify_level=EvidenceLevel.FIX_VERIFIED)
        sandboxes.append(sb)
        return sb

    mcp = create_server(app_dir, sandbox_factory=factory)

    async def run() -> None:
        async with create_connected_server_and_client_session(mcp) as session:
            # 1. Scan with route filter
            scan_res = await session.call_tool(
                "writeskew_scan", {"path": str(app_dir), "routes": ["POST /checkout"]}
            )
            assert not scan_res.isError
            scan_raw = _text(scan_res)
            assert "\n" not in scan_raw  # compact JSON
            scan_data = json.loads(scan_raw)
            assert scan_data["exit_code"] == 1
            assert scan_data["findings"][0]["id"] == "WS-001"
            assert scan_data["findings"][0]["level"] == "reproduced"
            assert sandboxes[0].scan_inputs[0].routes == ["POST /checkout"]

            # 2. List findings
            list_res = await session.call_tool("writeskew_list_findings", {})
            assert not list_res.isError
            list_raw = _text(list_res)
            assert "\n" not in list_raw
            list_data = json.loads(list_raw)
            assert list_data["exit_code"] == 1
            assert [f["id"] for f in list_data["findings"]] == ["WS-001"]

            # 3. Get finding details + lane E fix guidance
            get_res = await session.call_tool("writeskew_get_finding", {"id": "ws-001"})
            assert not get_res.isError
            get_raw = _text(get_res)
            assert "\n" not in get_raw
            detail = json.loads(get_raw)
            assert detail["id"] == "WS-001"
            assert detail["read_site"] == "app/checkout.py:23"
            assert detail["write_site"] == "app/checkout.py:37"
            assert detail["differences"][0]["metric"] == "orders.count"
            assert len(detail["timeline"]) >= 2
            assert "FOR UPDATE" in detail["fix"]
            assert ".with_for_update()" in detail["fix_example"]

            # Create an HTML report to confirm verify refreshes it
            html_path = app_dir / ".writeskew" / "writeskew-report.html"
            html_path.write_text("stale", encoding="utf-8")

            # 4. Verify fix (0 of 50 bursts -> fix_verified)
            verify_res = await session.call_tool("writeskew_verify", {"id": "WS-001"})
            assert not verify_res.isError
            verify_raw = _text(verify_res)
            assert "\n" not in verify_raw
            verified = json.loads(verify_raw)
            assert verified["id"] == "WS-001"
            assert verified["level"] == "fix_verified"
            assert verified["fix_verified"] is True
            assert verified["rate"] == "0 of 50 bursts"
            assert verified["violations"] == 0
            assert verified["bursts"] == 50
            assert html_path.read_text(encoding="utf-8") != "stale"

            # Stored findings JSON reflects fix_verified
            listed_after = json.loads(_text(await session.call_tool("writeskew_list_findings", {})))
            assert listed_after["exit_code"] == 0
            assert listed_after["findings"][0]["level"] == "fix_verified"

    anyio.run(run)


def test_verify_still_reproduced_keeps_rate_and_differences(tmp_path: Path) -> None:
    app_dir = _prepare_app(tmp_path)
    mcp = create_server(
        app_dir,
        sandbox_factory=lambda path, _cfg: FakeHostSandbox(
            path,
            verify_level=EvidenceLevel.REPRODUCED,
            verify_rate=Rate(violations=12, bursts=50),
        ),
    )

    async def run() -> None:
        async with create_connected_server_and_client_session(mcp) as session:
            await session.call_tool("writeskew_scan", {"path": str(app_dir)})
            verify_res = await session.call_tool("writeskew_verify", {"id": "WS-001"})
            assert not verify_res.isError
            data = json.loads(_text(verify_res))
            assert data["level"] == "reproduced"
            assert data["fix_verified"] is False
            assert data["rate"] == "12 of 50 bursts"
            assert data["violations"] == 12
            assert data["differences"][0]["metric"] == "orders.count"

    anyio.run(run)


def test_get_finding_falls_back_when_placeholder_is_missing(tmp_path: Path) -> None:
    partial_finding = REPORT.findings[0].model_copy(
        update={
            "read_site": None,
            "write_site": None,
            "identity": IdentityMode.SAME_USER,
        }
    )
    partial_report = REPORT.model_copy(update={"findings": [partial_finding]})
    out_dir = tmp_path / ".writeskew"
    out_dir.mkdir()
    json_report.write(partial_report, out_dir)

    mcp = create_server(tmp_path)

    async def run() -> None:
        async with create_connected_server_and_client_session(mcp) as session:
            res = await session.call_tool("writeskew_get_finding", {"id": "WS-001"})
            assert not res.isError
            data = json.loads(_text(res))
            assert data["read_site"] is None
            assert "FOR UPDATE" in data["fix"]
            assert ".with_for_update()" in data["fix_example"]

    anyio.run(run)


def test_error_conditions_return_mcp_errors(tmp_path: Path) -> None:
    app_dir = _prepare_app(tmp_path)
    mcp = create_server(app_dir)

    async def run() -> None:
        async with create_connected_server_and_client_session(mcp) as session:
            no_scan = await session.call_tool("writeskew_list_findings", {})
            assert no_scan.isError
            assert "writeskew_scan" in _text(no_scan)

            changed = await session.call_tool(
                "writeskew_scan", {"path": str(app_dir), "changed": True}
            )
            assert changed.isError
            assert "S4-A-90" in _text(changed)

            empty_dir = app_dir / "missing_compose"
            empty_dir.mkdir()
            no_compose = await session.call_tool("writeskew_scan", {"path": str(empty_dir)})
            assert no_compose.isError
            assert "docker-compose.yml" in _text(no_compose)

            out_dir = app_dir / ".writeskew"
            out_dir.mkdir()
            (out_dir / FINDINGS_FILE).write_text(REPORT.model_dump_json(indent=2), encoding="utf-8")

            unknown = await session.call_tool("writeskew_get_finding", {"id": "WS-999"})
            assert unknown.isError
            assert "not found" in _text(unknown)

            no_verify_state = await session.call_tool("writeskew_verify", {"id": "WS-001"})
            assert no_verify_state.isError
            assert "no saved scan state" in _text(no_verify_state)

    anyio.run(run)


def test_cli_mcp_command_starts_stdio_server(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    started: list[Path] = []
    server_mod = importlib.import_module("writeskew.mcp.server")
    monkeypatch.setattr(server_mod, "run_stdio", lambda path: started.append(path))

    result = runner.invoke(app, ["mcp", str(tmp_path)])
    assert result.exit_code == 0, result.output
    assert started == [tmp_path.resolve()]
