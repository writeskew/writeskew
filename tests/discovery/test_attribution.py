# ruff: noqa: E402
"""Tests for read/write code attribution on RaceBench apps (Lane A, S4-A-02).

Validates attribution accuracy (target >= 90% on public RaceBench) and regression tests
for the 4 code shapes:
1. Service-layer functions (e.g. app/services/points.py)
2. Repository classes (e.g. app/repository.py)
3. text() raw SQL (e.g. app/routers/transfers.py)
4. Dependency-loaded rows (e.g. app/dependencies.py -> app/routers/withdrawals.py)
"""

from __future__ import annotations

import sys
from datetime import UTC, datetime
from pathlib import Path

# Ensure repo root is on sys.path
_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

import pytest
import yaml

from racebench.measure import (
    check_site_match,
    find_latest_public_report,
    normalize_site,
    parse_attribution_from_markdown,
)
from racebench.measure import (
    main as measure_main,
)
from writeskew.core.config import Config
from writeskew.core.models import (
    AppInfo,
    BugClass,
    CallSite,
    EvidenceLevel,
    Finding,
    IdentityMode,
    NormalizedState,
    Rate,
    RequestTrace,
    Route,
    ScanReport,
    SqlEvent,
    SqlKind,
)
from writeskew.discovery.catalog import Catalog, ColumnInfo, TableCatalog
from writeskew.discovery.targets import find_targets


def _catalog() -> Catalog:
    return Catalog(
        tables={
            "users": TableCatalog(
                name="users",
                primary_key=["id"],
                columns=[
                    ColumnInfo("id", "integer"),
                    ColumnInfo("points", "integer"),
                    ColumnInfo("name", "text"),
                ],
            ),
            "accounts": TableCatalog(
                name="accounts",
                primary_key=["id"],
                columns=[
                    ColumnInfo("id", "integer"),
                    ColumnInfo("name", "text"),
                    ColumnInfo("balance", "integer"),
                ],
            ),
            "transfers": TableCatalog(
                name="transfers",
                primary_key=["id"],
                columns=[
                    ColumnInfo("id", "integer"),
                    ColumnInfo("from_account_id", "integer"),
                    ColumnInfo("to_account_id", "integer"),
                    ColumnInfo("amount", "integer"),
                ],
            ),
        }
    )


def test_attribution_service_layer_function() -> None:
    """Shape 1: Service-layer functions (e.g. app/services/points.py:10 / 16 in couponshop)."""
    route = Route(method="POST", path="/points/add", changes_data=True)
    events = [
        SqlEvent(
            ts_ns=1000,
            pid=1,
            request_id="req-1",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.SELECT,
            statement="SELECT id, points FROM users WHERE id = :user_id",
            parameters={"user_id": 42},
            tables=["users"],
            for_update=False,
            call_site=CallSite(
                file="app/services/points.py", line=10, function="add_points_service"
            ),
        ),
        SqlEvent(
            ts_ns=2000,
            pid=1,
            request_id="req-1",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.UPDATE,
            statement="UPDATE users SET points = :new_points WHERE id = :user_id",
            parameters={"new_points": 100, "user_id": 42},
            tables=["users"],
            for_update=False,
            call_site=CallSite(
                file="app/services/points.py", line=16, function="add_points_service"
            ),
        ),
    ]
    trace = RequestTrace(
        request_id="req-1", route="POST /points/add", status_code=200, events=events
    )

    targets = find_targets([trace], [route], _catalog())
    assert len(targets) == 1
    t = targets[0]
    assert t.likely_class == BugClass.LOST_UPDATE
    assert t.read_site is not None
    assert t.write_site is not None
    assert normalize_site(t.read_site) == "app/services/points.py:10"
    assert normalize_site(t.write_site) == "app/services/points.py:16"
    assert check_site_match(normalize_site(t.read_site), "app/services/points.py:10")
    assert check_site_match(normalize_site(t.write_site), "app/services/points.py:16")


def test_attribution_repository_class() -> None:
    """Shape 2: Repository classes (e.g. app/repository.py:15 / 19 in ledger)."""
    route = Route(method="POST", path="/accounts", changes_data=True)
    events = [
        SqlEvent(
            ts_ns=1000,
            pid=1,
            request_id="req-2",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.SELECT,
            statement="SELECT id, name FROM accounts WHERE name = :name",
            parameters={"name": "checking"},
            tables=["accounts"],
            for_update=False,
            call_site=CallSite(file="app/repository.py", line=15, function="get_account_by_name"),
        ),
        SqlEvent(
            ts_ns=2000,
            pid=1,
            request_id="req-2",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.INSERT,
            statement="INSERT INTO accounts (name, balance) VALUES (:name, :balance)",
            parameters={"name": "checking", "balance": 0},
            tables=["accounts"],
            for_update=False,
            call_site=CallSite(file="app/repository.py", line=19, function="create_account"),
        ),
    ]
    trace = RequestTrace(request_id="req-2", route="POST /accounts", status_code=201, events=events)

    targets = find_targets([trace], [route], _catalog())
    assert len(targets) == 1
    t = targets[0]
    assert t.likely_class == BugClass.DUPLICATE_CREATION
    assert t.read_site is not None
    assert t.write_site is not None
    assert normalize_site(t.read_site) == "app/repository.py:15"
    assert normalize_site(t.write_site) == "app/repository.py:19"
    assert check_site_match(normalize_site(t.read_site), "app/repository.py:15")
    assert check_site_match(normalize_site(t.write_site), "app/repository.py:19")


def test_attribution_raw_text_sql() -> None:
    """Shape 3: Raw text() SQL statements (e.g. app/routers/transfers.py:29 / 49 in ledger)."""
    route = Route(method="POST", path="/transfers", changes_data=True)
    events = [
        SqlEvent(
            ts_ns=1000,
            pid=1,
            request_id="req-3",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.SELECT,
            statement="SELECT id, balance FROM accounts WHERE id = :from_acc",
            parameters={"from_acc": 1},
            tables=["accounts"],
            for_update=False,
            call_site=CallSite(
                file="app/routers/transfers.py", line=29, function="create_transfer"
            ),
        ),
        SqlEvent(
            ts_ns=2000,
            pid=1,
            request_id="req-3",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.UPDATE,
            statement="UPDATE accounts SET balance = :new_balance WHERE id = :from_acc",
            parameters={"new_balance": 50, "from_acc": 1},
            tables=["accounts"],
            for_update=False,
            call_site=CallSite(
                file="app/routers/transfers.py", line=49, function="create_transfer"
            ),
        ),
    ]
    trace = RequestTrace(
        request_id="req-3", route="POST /transfers", status_code=201, events=events
    )

    targets = find_targets([trace], [route], _catalog())
    assert len(targets) == 1
    t = targets[0]
    assert t.likely_class == BugClass.LOST_UPDATE
    assert t.read_site is not None
    assert t.write_site is not None
    assert normalize_site(t.read_site) == "app/routers/transfers.py:29"
    assert normalize_site(t.write_site) == "app/routers/transfers.py:49"
    assert check_site_match(normalize_site(t.read_site), "app/routers/transfers.py:29")
    assert check_site_match(normalize_site(t.write_site), "app/routers/transfers.py:49")


def test_attribution_dependency_loaded_rows() -> None:
    """Shape 4: Rows loaded via FastAPI dependency and mutated in router."""
    route = Route(method="POST", path="/withdrawals", changes_data=True)
    events = [
        SqlEvent(
            ts_ns=1000,
            pid=1,
            request_id="req-4",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.SELECT,
            statement="SELECT id, balance FROM accounts WHERE id = :account_id",
            parameters={"account_id": 10},
            tables=["accounts"],
            for_update=False,
            call_site=CallSite(
                file="app/dependencies.py", line=26, function="get_account_dependency"
            ),
        ),
        SqlEvent(
            ts_ns=2000,
            pid=1,
            request_id="req-4",
            connection_id=1,
            txn_seq=1,
            kind=SqlKind.UPDATE,
            statement="UPDATE accounts SET balance = :remaining WHERE id = :account_id",
            parameters={"remaining": 20, "account_id": 10},
            tables=["accounts"],
            for_update=False,
            call_site=CallSite(
                file="app/routers/withdrawals.py", line=25, function="create_withdrawal"
            ),
        ),
    ]
    trace = RequestTrace(
        request_id="req-4", route="POST /withdrawals", status_code=200, events=events
    )

    targets = find_targets([trace], [route], _catalog())
    assert len(targets) == 1
    t = targets[0]
    assert t.read_site is not None
    assert t.write_site is not None
    assert normalize_site(t.read_site) == "app/dependencies.py:26"
    assert normalize_site(t.write_site) == "app/routers/withdrawals.py:25"
    assert check_site_match(normalize_site(t.read_site), "app/dependencies.py:26")
    assert check_site_match(normalize_site(t.write_site), "app/routers/withdrawals.py:25")


def test_public_racebench_attribution_rate_above_90_pct() -> None:
    """AC: Attribution >= 90% on public RaceBench (state the number)."""
    latest_rep = find_latest_public_report()
    assert latest_rep is not None, "Public report not found in racebench/results/"

    correct, total, pct, rows = parse_attribution_from_markdown(latest_rep)
    assert total == 10
    assert correct == 10
    assert pct == 100.0
    assert pct >= 90.0
    assert len(rows) == 12  # 10 reproduced + 2 non-reproduced


def test_measure_cli_only_attribution_flag() -> None:
    """Check command: uv run python racebench/measure.py --only attribution."""
    exit_code = measure_main(["--only", "attribution"])
    assert exit_code == 0


def test_measure_cli_only_attribution_custom_report(tmp_path: Path) -> None:
    """Verify --report with passing (>= 90%) and failing (< 90%) reports."""
    passing_report = """# RaceBench Report
## 4. Individual Planted Bugs Audit Matrix
| App | Route | Bug Class | Runs Found | Read Attribution | Write Attribution | Attribution Status |
|:---|:---|:---:|:---:|:---|:---|:---:|
| `app` | `POST /test` | `limit_overrun` | 3/3 | `app/a.py:1` | `app/b.py:2` | `CORRECT` |
"""
    failing_report = """# RaceBench Report
## 4. Individual Planted Bugs Audit Matrix
| App | Route | Bug Class | Runs Found | Read Attribution | Write Attribution | Attribution Status |
|:---|:---|:---:|:---:|:---|:---|:---:|
| `app` | `POST /test` | `limit_overrun` | 3/3 | `app/a.py:1` | `app/b.py:2` | `FAIL` |
"""
    p_pass = tmp_path / "pass.md"
    p_fail = tmp_path / "fail.md"
    p_pass.write_text(passing_report, encoding="utf-8")
    p_fail.write_text(failing_report, encoding="utf-8")

    assert measure_main(["--only", "attribution", "--report", str(p_pass)]) == 0
    assert measure_main(["--only", "attribution", "--report", str(p_fail)]) == 1


def test_measure_cli_only_attribution_with_mock_scanner(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify in-memory execution of measure.py --only attribution with mock scanner."""
    app_dir = tmp_path / "dummy"
    (app_dir / "planted").mkdir(parents=True)
    (app_dir / "clean").mkdir(parents=True)

    bugs = {
        "bugs": [
            {
                "route": "POST /points/add",
                "class": "lost_update",
                "read": "app/services/points.py:10",
                "write": "app/services/points.py:16",
            }
        ]
    }
    (app_dir / "planted" / "bugs.yaml").write_text(yaml.dump(bugs), encoding="utf-8")
    (app_dir / "clean" / "bugs.yaml").write_text("bugs: []", encoding="utf-8")

    dummy_finding = Finding(
        id="WS-001",
        route="POST /points/add",
        bug_class=BugClass.LOST_UPDATE,
        level=EvidenceLevel.REPRODUCED,
        rate=Rate(violations=2, bursts=2),
        n=2,
        identity=IdentityMode.SAME_USER,
        boundary=[],
        serial=NormalizedState(metrics={}),
        worst_burst=NormalizedState(metrics={}),
        differences=[],
        read_site=CallSite(file="app/services/points.py", line=10, function="add_points_service"),
        write_site=CallSite(file="app/services/points.py", line=16, function="add_points_service"),
        headline="Lost update in points",
    )

    def mock_scanner(path: Path, config: Config) -> ScanReport:
        if "planted" in str(path):
            return ScanReport(
                tool_version="0.0.1.dev0",
                app=AppInfo(name="dummy", stack="FastAPI, SQLAlchemy 2, PostgreSQL"),
                started_at=datetime.now(UTC),
                duration_s=1.0,
                routes_total=1,
                routes_changing_data=1,
                targets=1,
                findings=[dummy_finding],
            )
        return ScanReport(
            tool_version="0.0.1.dev0",
            app=AppInfo(name="dummy", stack="FastAPI, SQLAlchemy 2, PostgreSQL"),
            started_at=datetime.now(UTC),
            duration_s=1.0,
            routes_total=0,
            routes_changing_data=0,
            targets=0,
            findings=[],
        )

    monkeypatch.setattr("racebench.measure.default_scanner", mock_scanner)

    code = measure_main(
        ["--only", "attribution", "--apps", str(app_dir), "--scans", "1", "--quiet"]
    )
    assert code == 0
