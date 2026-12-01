"""Tests for `--changed` git diff route filtering (FR-6, S4-A-90)."""

from __future__ import annotations

import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from writeskew.core.config import Config
from writeskew.core.models import (
    AppInfo,
    BugClass,
    CallSite,
    IdentityMode,
    NormalizedState,
    RequestTrace,
    Route,
    Run,
    RunKind,
    SeedPlan,
    SqlEvent,
    SqlKind,
    Target,
)
from writeskew.discovery.changed import (
    changed_line_ranges,
    filter_targets_by_changed,
    parse_unified_diff_ranges,
)
from writeskew.pipeline import scan_inside


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", *args],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    )


def _init_temp_git_repo(tmp_path: Path) -> Path:
    """Create a temporary git repo with `main` branch and initial app files."""
    repo = tmp_path / "app"
    (repo / "app").mkdir(parents=True)
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "config", "user.name", "Test User")

    (repo / "app" / "routes.py").write_text(
        "\n".join(
            [
                "def checkout():",
                "    stock = read_stock()",
                "    write_stock(stock - 1)",
                "    return {'ok': True}",
                "",
                "def signup():",
                "    existing = find_user()",
                "    insert_user(existing)",
                "    return {'ok': True}",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    (repo / "app" / "wallet_service.py").write_text(
        "\n".join(
            [
                "def debit_wallet(amount):",
                "    bal = load_balance()",
                "    save_balance(bal - amount)",
                "    return bal - amount",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "initial commit")
    _git(repo, "checkout", "-b", "feature/fix-checkout")
    return repo


def test_parse_unified_diff_ranges_extracts_hunks() -> None:
    diff = (
        "diff --git a/app/routes.py b/app/routes.py\n"
        "index 111..222 100644\n"
        "--- a/app/routes.py\n"
        "+++ b/app/routes.py\n"
        "@@ -2,0 +3,2 @@ def checkout():\n"
        "+    # comment\n"
        "+    x = 1\n"
    )
    parsed = parse_unified_diff_ranges(diff)
    assert parsed == {"app/routes.py": [(3, 4)]}


def test_changed_with_temp_git_repo_filters_only_changed_routes(tmp_path: Path) -> None:
    """AC: Tested with a temporary git repo — only modified handler & callee targets stay."""
    repo = _init_temp_git_repo(tmp_path)

    # Modify checkout() in app/routes.py AND debit_wallet() in app/wallet_service.py,
    # leaving signup() untouched in app/routes.py.
    (repo / "app" / "routes.py").write_text(
        "\n".join(
            [
                "def checkout():",
                "    # changed line inside checkout handler",
                "    stock = read_stock()",
                "    write_stock(stock - 1)",
                "    return {'ok': True}",
                "",
                "def signup():",
                "    existing = find_user()",
                "    insert_user(existing)",
                "    return {'ok': True}",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    (repo / "app" / "wallet_service.py").write_text(
        "\n".join(
            [
                "def debit_wallet(amount):",
                "    bal = load_balance()",
                "    save_balance(bal - amount - 0)",
                "    return bal - amount",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "edit checkout and wallet_service")

    changed = changed_line_ranges(repo, base_ref="main")
    assert "app/routes.py" in changed
    assert "app/wallet_service.py" in changed

    checkout_route = Route(method="POST", path="/checkout", changes_data=True)
    signup_route = Route(method="POST", path="/signup", changes_data=True)
    wallet_route = Route(method="POST", path="/wallet/debit", changes_data=True)

    targets = [
        Target(
            route=checkout_route,
            table="books",
            likely_class=BugClass.LIMIT_OVERRUN,
            read_sql="SELECT stock FROM books",
            write_sql="UPDATE books SET stock = 0",
            read_site=CallSite(file="app/routes.py", line=3, function="checkout"),
            write_site=CallSite(file="app/routes.py", line=4, function="checkout"),
        ),
        Target(
            route=signup_route,
            table="users",
            likely_class=BugClass.DUPLICATE_CREATION,
            read_sql="SELECT id FROM users",
            write_sql="INSERT INTO users VALUES (1)",
            read_site=CallSite(file="app/routes.py", line=8, function="signup"),
            write_site=CallSite(file="app/routes.py", line=9, function="signup"),
        ),
        Target(
            route=wallet_route,
            table="wallets",
            likely_class=BugClass.LOST_UPDATE,
            read_sql="SELECT balance FROM wallets",
            write_sql="UPDATE wallets SET balance = 0",
            read_site=CallSite(file="app/wallet_service.py", line=2, function="debit_wallet"),
            write_site=CallSite(file="app/wallet_service.py", line=3, function="debit_wallet"),
        ),
    ]
    traces = [
        RequestTrace(
            request_id="t1",
            route=checkout_route.key,
            status_code=200,
            events=[
                SqlEvent(
                    ts_ns=1,
                    pid=1,
                    connection_id=1,
                    txn_seq=1,
                    kind=SqlKind.SELECT,
                    statement="SELECT stock FROM books",
                    tables=["books"],
                    call_site=targets[0].read_site,
                )
            ],
        ),
        RequestTrace(
            request_id="t2",
            route=signup_route.key,
            status_code=200,
            events=[
                SqlEvent(
                    ts_ns=2,
                    pid=1,
                    connection_id=1,
                    txn_seq=1,
                    kind=SqlKind.SELECT,
                    statement="SELECT id FROM users",
                    tables=["users"],
                    call_site=targets[1].read_site,
                )
            ],
        ),
        RequestTrace(
            request_id="t3",
            route=wallet_route.key,
            status_code=200,
            events=[
                SqlEvent(
                    ts_ns=3,
                    pid=1,
                    connection_id=1,
                    txn_seq=1,
                    kind=SqlKind.SELECT,
                    statement="SELECT balance FROM wallets",
                    tables=["wallets"],
                    call_site=targets[2].read_site,
                )
            ],
        ),
    ]

    filtered = filter_targets_by_changed(targets, traces, changed, app_dir=repo)
    assert [t.route.key for t in filtered] == ["POST /checkout", "POST /wallet/debit"]


def test_pipeline_scan_inside_filters_by_changed_lines(tmp_path: Path) -> None:
    """scan_inside skips targets outside `changed_lines` when `--changed` is active."""
    r1 = Route(method="POST", path="/a", changes_data=True, example_body={})
    r2 = Route(method="POST", path="/b", changes_data=True, example_body={})
    t1 = Target(
        route=r1,
        table="t1",
        likely_class=BugClass.LOST_UPDATE,
        read_sql="SELECT 1",
        write_sql="UPDATE t1 SET x = 1",
        read_site=CallSite(file="app/a.py", line=10, function="fn_a"),
        write_site=CallSite(file="app/a.py", line=12, function="fn_a"),
    )
    t2 = Target(
        route=r2,
        table="t2",
        likely_class=BugClass.LOST_UPDATE,
        read_sql="SELECT 1",
        write_sql="UPDATE t2 SET x = 1",
        read_site=CallSite(file="app/b.py", line=10, function="fn_b"),
        write_site=CallSite(file="app/b.py", line=12, function="fn_b"),
    )
    traces = [
        RequestTrace(request_id="1", route=r1.key, status_code=200, events=[]),
        RequestTrace(request_id="2", route=r2.key, status_code=200, events=[]),
    ]

    class _FakeDiscovery:
        def routes(self, sandbox: Any) -> list[Route]:
            return [r1, r2]

        def dry_run(self, sandbox: Any, routes: list[Route]) -> list[RequestTrace]:
            return traces

        def targets(self, tr: list[RequestTrace], rts: list[Route]) -> list[Target]:
            return [t1, t2]

        def boundary_plan(self, target: Target, trace: RequestTrace) -> SeedPlan:
            return SeedPlan(users=2)

    class _FakeSandbox:
        def snapshot(self) -> None:
            pass

        def restore(self) -> None:
            pass

        def seed(self, plan: SeedPlan) -> None:
            pass

        def identities(self, n: int, mode: IdentityMode) -> list[dict[str, str]]:
            return [{} for _ in range(n)]

    seeded_targets: list[str] = []

    class _FakeExecutor:
        def _mk_run(self, kind: RunKind, copies: list[Any]) -> Run:
            seeded_targets.append(copies[0].path)
            return Run(
                kind=kind,
                n=len(copies),
                statuses=[200] * len(copies),
                state=NormalizedState(metrics={"t.count": 1}),
                started_at=datetime.now(UTC),
            )

        def serial(self, sandbox: Any, copies: list[Any]) -> Run:
            return self._mk_run(RunKind.SERIAL, copies)

        def burst(self, sandbox: Any, copies: list[Any]) -> Run:
            return self._mk_run(RunKind.BURST, copies)

    class _FakeOracle:
        def compare(self, serial: Run, burst: Run) -> list[Any]:
            return []

        def timeline(self, **kwargs: Any) -> list[Any]:
            return []

    report = scan_inside(
        _FakeSandbox(),  # type: ignore[arg-type]
        Config(),
        _FakeDiscovery(),  # type: ignore[arg-type]
        _FakeExecutor(),  # type: ignore[arg-type]
        _FakeOracle(),  # type: ignore[arg-type]
        app=AppInfo(name="demo", stack="FastAPI"),
        changed_lines={"app/a.py": [(10, 12)]},
        app_dir=tmp_path,
    )
    assert all(p == "/a" for p in seeded_targets)
    assert report.passed == ["POST /a"]
