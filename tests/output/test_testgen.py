"""Unit tests for writeskew.testing, writeskew.pytest_plugin, and output.testgen (S3-D-01)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from writeskew.core.models import (
    Boundary,
    BugClass,
    Difference,
    EvidenceLevel,
    Finding,
    HttpRequest,
    IdentityMode,
    NormalizedState,
    Rate,
    Route,
    Run,
    RunKind,
)
from writeskew.output.testgen import render_test, route_slug, test_path_for, write_test
from writeskew.testing import AppClient, SandboxDb, burst, one_at_a_time, same_result

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
WS001 = Finding.model_validate_json((FIXTURES / "finding_ws001.json").read_text(encoding="utf-8"))


class FakeSandbox:
    """In-process sandbox double recording snapshot/restore/seed/identities calls."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.plans: list[Any] = []

    def restore(self) -> None:
        self.calls.append("restore")

    def seed(self, plan: Any) -> None:
        self.plans.append(plan)
        self.calls.append(f"seed:{len(plan.boundaries)}")

    def identities(self, n: int, mode: IdentityMode) -> list[dict[str, str]]:
        users = [1] * n if mode == IdentityMode.SAME_USER else list(range(1, n + 1))
        return [{"Authorization": f"Bearer user-{u}"} for u in users]


class FakeExecutor:
    """In-process executor returning scripted serial and burst states."""

    def __init__(self, serial_state: NormalizedState, burst_states: list[NormalizedState]) -> None:
        self.serial_state = serial_state
        self.burst_states = list(burst_states)
        self.calls: list[tuple[str, int]] = []
        self.requests: list[list[HttpRequest]] = []

    def serial(self, sandbox: Any, copies: list[HttpRequest]) -> Run:
        sandbox.restore()
        self.calls.append(("serial", len(copies)))
        self.requests.append(copies)
        return Run(
            kind=RunKind.SERIAL,
            n=len(copies),
            statuses=[201] * len(copies),
            state=self.serial_state,
            started_at=datetime(2026, 11, 18, tzinfo=UTC),
        )

    def burst(self, sandbox: Any, copies: list[HttpRequest]) -> Run:
        sandbox.restore()
        self.calls.append(("burst", len(copies)))
        self.requests.append(copies)
        state = self.burst_states.pop(0) if self.burst_states else self.serial_state
        return Run(
            kind=RunKind.BURST,
            n=len(copies),
            statuses=[201] * len(copies),
            state=state,
            started_at=datetime(2026, 11, 18, tzinfo=UTC),
        )


def test_route_slug_and_test_path_for() -> None:
    assert route_slug("POST /checkout") == "checkout"
    assert route_slug("POST /wallet/deposit") == "wallet_deposit"
    assert route_slug("POST /books/{book_id}/buy") == "books_buy"
    assert route_slug("POST /") == "root"
    assert test_path_for(WS001) == "tests/writeskew/test_ws_001_checkout.py"


def test_render_and_write_ws001_matches_prd_shape(tmp_path: Path) -> None:
    path = write_test(WS001, tmp_path)
    assert path == tmp_path / "tests" / "writeskew" / "test_ws_001_checkout.py"
    source = path.read_text(encoding="utf-8")
    compile(source, str(path), "exec")

    assert "timing" in source.lower()
    assert "from writeskew.testing import burst, one_at_a_time, same_result" in source
    assert "def test_ws_001_checkout(app_client, sandbox_db):" in source
    assert "sandbox_db.seed(books=[{'id': 7, 'stock': 1}])" in source
    assert "request = ('POST', '/checkout', {'book_id': 7, 'qty': 1})" in source
    assert "serial = one_at_a_time(app_client, request, n=20, db=sandbox_db)" in source
    assert "together = burst(app_client, request, n=20, db=sandbox_db, attempts=10)" in source
    assert (
        "assert same_result(serial, together, "
        "compare=['orders.count', 'orders.qty.sum', 'orders.total_paise.sum'])"
    ) in source


def test_render_test_with_explicit_route_headers_and_empty_boundary() -> None:
    finding = Finding(
        id="WS-002",
        route="POST /payments",
        bug_class=BugClass.RETRY_DUPLICATION,
        level=EvidenceLevel.REPRODUCED,
        rate=Rate(violations=2, bursts=2),
        n=2,
        identity=IdentityMode.SAME_USER,
        boundary=[],
        serial=NormalizedState(metrics={"stub.payments.calls": 1}),
        worst_burst=NormalizedState(metrics={"stub.payments.calls": 2}),
        differences=[Difference(metric="stub.payments.calls", serial=1, burst=2)],
        headline="2 requests at once. One at a time: 1 call. At once: 2 calls.",
    )
    route = Route(
        method="POST",
        path="/payments",
        changes_data=True,
        example_body={"amount": 500, "currency": "INR"},
        headers={"Idempotency-Key": "ws-pay-1"},
    )
    source = render_test(finding, route=route, attempts=5)
    compile(source, "test_ws_002_payments.py", "exec")
    assert "sandbox_db.seed()" in source
    assert (
        "request = ('POST', '/payments', {'amount': 500, 'currency': 'INR'}, "
        "{'Idempotency-Key': 'ws-pay-1'})"
    ) in source
    assert "n=2, db=sandbox_db, attempts=5" in source
    assert "compare=['stub.payments.calls']" in source


def test_sandbox_db_seed_and_in_process_testing_helpers(capsys: pytest.CaptureFixture[str]) -> None:
    sandbox = FakeSandbox()
    db = SandboxDb(sandbox)
    plan = db.seed(books=[{"id": 7, "stock": 1}])
    assert len(plan.boundaries) == 1
    assert plan.boundaries[0].table == "books"
    assert plan.boundaries[0].where == {"id": 7}
    assert plan.boundaries[0].set == {"stock": 1}

    serial_state = NormalizedState(metrics={"orders.count": 1, "books.stock.sum": 6})
    bad_state = NormalizedState(metrics={"orders.count": 2, "books.stock.sum": 6})

    # Clean bursts match serial -> same_result returns True
    clean_exec = FakeExecutor(serial_state, [serial_state] * 13)  # 3 warm-up + 10 attempts
    client = AppClient(sandbox, db=db, executor=clean_exec)
    req = ("POST", "/checkout", {"book_id": 7, "qty": 1})
    serial = one_at_a_time(client, req, n=2, db=db)
    together = burst(client, req, n=2, db=db, attempts=10)
    assert same_result(serial, together, compare=["orders.count", "books.stock.sum"]) is True
    assert together.rate == Rate(violations=0, bursts=10)
    assert clean_exec.calls[:4] == [("serial", 2), ("burst", 20), ("burst", 20), ("burst", 20)]
    assert clean_exec.calls[4:] == [("burst", 2)] * 10
    assert "seed:1" in sandbox.calls

    # Second burst on the same route skips warm-up and detects a 4/10 failure
    buggy_exec = FakeExecutor(serial_state, [bad_state] * 4 + [serial_state] * 6)
    buggy_client = AppClient(sandbox, db=db, executor=buggy_exec)
    together_bad = burst(buggy_client, req, n=2, db=db, attempts=10)
    assert len(buggy_exec.calls) == 10
    assert same_result(serial, together_bad, compare=["orders.count"]) is False
    out = capsys.readouterr().out
    assert "4 of 10 bursts" in out
    assert "orders.count" in out


def test_pytest_plugin_entry_point_starts_sandbox_once_for_two_tests(tmp_path: Path) -> None:
    """Verify pytest11 auto-loads writeskew.pytest_plugin and starts DockerSandbox once."""
    app_dir = tmp_path / "app"
    app_dir.mkdir()
    tests_dir = tmp_path / "tests"
    tests_dir.mkdir()
    lifecycle_file = tmp_path / "lifecycle.json"

    (tests_dir / "conftest.py").write_text(
        f"""
import json
import subprocess
from pathlib import Path
import writeskew.pytest_plugin as plugin
from writeskew.core.models import NormalizedState
from writeskew.testing import _DriverRunOutput

COUNTS = {{"up": 0, "down": 0, "snapshots": 0, "runs": 0}}
LIFECYCLE = Path({str(lifecycle_file)!r})

class FakeDockerSandbox:
    def __init__(self, app_dir, config):
        self.app_dir = Path(app_dir)
        self.config = config
        self.out_dir = self.app_dir / ".writeskew"
        self.trace_dir = self.out_dir / "trace"
        self.db_dsn = "postgresql://bookshop:bookshop@db:5432/bookshop"
        self.allowed_hosts = frozenset({{"db"}})
        self.host_port = ("api", 8000)
        self.base_url = "http://api:8000"

    def up(self):
        COUNTS["up"] += 1
        LIFECYCLE.write_text(json.dumps(COUNTS))

    def down(self):
        COUNTS["down"] += 1
        LIFECYCLE.write_text(json.dumps(COUNTS))

    def exec_in_driver(self, cmd, check=True):
        if cmd[-1] == "snapshot":
            COUNTS["snapshots"] += 1
            return subprocess.CompletedProcess(cmd, 0, "", "")
        COUNTS["runs"] += 1
        inp = json.loads((self.out_dir / "testing-input.json").read_text())
        if inp["action"] == "serial":
            states = [NormalizedState(metrics={{"orders.count": 1}})]
        else:
            states = [NormalizedState(metrics={{"orders.count": 2}})] * inp["attempts"]
        (self.out_dir / "testing-output.json").write_text(
            _DriverRunOutput(states=states).model_dump_json()
        )
        return subprocess.CompletedProcess(cmd, 0, "", "")

plugin.DockerSandbox = FakeDockerSandbox
""",
        encoding="utf-8",
    )

    f1 = WS001.model_copy(update={"n": 2})
    f2 = WS001.model_copy(update={"id": "WS-002", "n": 2})
    (tests_dir / "test_one.py").write_text(render_test(f1, attempts=3), encoding="utf-8")
    (tests_dir / "test_two.py").write_text(render_test(f2, attempts=3), encoding="utf-8")

    env = {**os.environ, "WRITESKEW_APP_DIR": str(app_dir)}
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", str(tests_dir), "-v"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "test_one.py::test_ws_001_checkout FAILED" in proc.stdout
    assert "test_two.py::test_ws_002_checkout FAILED" in proc.stdout
    assert "3 of 3 bursts" in proc.stdout
    counts = json.loads(lifecycle_file.read_text(encoding="utf-8"))
    assert counts == {"up": 1, "down": 1, "snapshots": 1, "runs": 4}


def _bookshop_and_couponshop_findings() -> tuple[tuple[str, Finding, str, str, str], ...]:
    return (
        (
            "bookshop",
            WS001.model_copy(update={"n": 2}),
            "sandbox_db.seed(books=[{'id': 7, 'stock': 1}])",
            "request = ('POST', '/checkout', {'book_id': 7, 'qty': 1})",
            "compare=['orders.count', 'orders.qty.sum', 'orders.total_paise.sum']",
        ),
        (
            "bookshop",
            Finding(
                id="WS-002",
                route="POST /signup",
                bug_class=BugClass.DUPLICATE_CREATION,
                level=EvidenceLevel.REPRODUCED,
                rate=Rate(violations=2, bursts=2),
                n=2,
                identity=IdentityMode.SAME_USER,
                boundary=[],
                serial=NormalizedState(metrics={"users.count": 51, "users.email.dupes": 0}),
                worst_burst=NormalizedState(metrics={"users.count": 52, "users.email.dupes": 1}),
                differences=[
                    Difference(metric="users.count", serial=51, burst=52),
                    Difference(metric="users.email.dupes", serial=0, burst=1),
                ],
                headline="2 requests at once.",
            ),
            "sandbox_db.seed()",
            (
                "request = ('POST', '/signup', "
                "{'email': 'ws-generated@example.com', 'name': 'writeskew'})"
            ),
            "compare=['users.count', 'users.email.dupes']",
        ),
        (
            "bookshop",
            Finding(
                id="WS-003",
                route="POST /wallet/deposit",
                bug_class=BugClass.LOST_UPDATE,
                level=EvidenceLevel.REPRODUCED,
                rate=Rate(violations=2, bursts=2),
                n=2,
                identity=IdentityMode.SAME_USER,
                boundary=[Boundary(table="wallets", where={"user_id": 1}, set={"balance": 100})],
                serial=NormalizedState(metrics={"wallets.balance.sum": 200}),
                worst_burst=NormalizedState(metrics={"wallets.balance.sum": 150}),
                differences=[Difference(metric="wallets.balance.sum", serial=200, burst=150)],
                headline="2 deposits at once.",
            ),
            "sandbox_db.seed(wallets=[{'user_id': 1, 'balance': 100}])",
            "request = ('POST', '/wallet/deposit', {'amount': 50})",
            "compare=['wallets.balance.sum']",
        ),
        (
            "couponshop",
            Finding(
                id="WS-001",
                route="POST /coupons/redeem",
                bug_class=BugClass.LIMIT_OVERRUN,
                level=EvidenceLevel.REPRODUCED,
                rate=Rate(violations=2, bursts=2),
                n=2,
                identity=IdentityMode.SAME_USER,
                boundary=[
                    Boundary(table="coupons", where={"code": "WS-COUPON-01"}, set={"used": False})
                ],
                serial=NormalizedState(metrics={"redemptions.count": 1}),
                worst_burst=NormalizedState(metrics={"redemptions.count": 2}),
                differences=[Difference(metric="redemptions.count", serial=1, burst=2)],
                headline="1 coupon, 2 buyers at once.",
            ),
            "sandbox_db.seed(coupons=[{'code': 'WS-COUPON-01', 'used': False}])",
            "request = ('POST', '/coupons/redeem', {'code': 'WS-COUPON-01'})",
            "compare=['redemptions.count']",
        ),
        (
            "couponshop",
            Finding(
                id="WS-002",
                route="POST /payments",
                bug_class=BugClass.RETRY_DUPLICATION,
                level=EvidenceLevel.REPRODUCED,
                rate=Rate(violations=2, bursts=2),
                n=2,
                identity=IdentityMode.SAME_USER,
                boundary=[],
                serial=NormalizedState(metrics={"stub.payments.calls": 1}),
                worst_burst=NormalizedState(metrics={"stub.payments.calls": 2}),
                differences=[Difference(metric="stub.payments.calls", serial=1, burst=2)],
                headline="2 retries at once.",
            ),
            "sandbox_db.seed()",
            (
                "request = ('POST', '/payments', {'amount': 1000, 'currency': 'usd'}, "
                "{'Idempotency-Key': 'ws-retry-post-payments'})"
            ),
            "compare=['stub.payments.calls']",
        ),
        (
            "couponshop",
            Finding(
                id="WS-003",
                route="POST /points/add",
                bug_class=BugClass.LOST_UPDATE,
                level=EvidenceLevel.REPRODUCED,
                rate=Rate(violations=2, bursts=2),
                n=2,
                identity=IdentityMode.SAME_USER,
                boundary=[Boundary(table="accounts", where={"id": 1}, set={"points": 100})],
                serial=NormalizedState(metrics={"accounts.points.sum": 150}),
                worst_burst=NormalizedState(metrics={"accounts.points.sum": 125}),
                differences=[Difference(metric="accounts.points.sum", serial=150, burst=125)],
                headline="2 updates at once.",
            ),
            "sandbox_db.seed(accounts=[{'id': 1, 'points': 100}])",
            "request = ('POST', '/points/add', {'points': 25})",
            "compare=['accounts.points.sum']",
        ),
    )


def test_infer_request_for_all_bookshop_and_couponshop_planted_bugs() -> None:
    """Generated tests infer valid seed, request payload, and metrics for all 6 planted bugs."""
    for (
        _app,
        finding,
        expected_seed,
        expected_req,
        expected_compare,
    ) in _bookshop_and_couponshop_findings():
        source = render_test(finding, attempts=10, n=2)
        compile(source, test_path_for(finding), "exec")
        assert expected_seed in source
        assert expected_req in source
        assert expected_compare in source
        assert "n=2, db=sandbox_db, attempts=10" in source


def test_generated_matrix_planted_fails_and_clean_passes_three_runs(tmp_path: Path) -> None:
    """Verify the 6-bug x 2-twin x 3-run matrix via writeskew.pytest_plugin."""
    for app_name in ("bookshop", "couponshop"):
        entries = [row for row in _bookshop_and_couponshop_findings() if row[0] == app_name]
        app_root = tmp_path / app_name
        app_dir = app_root / "app"
        app_dir.mkdir(parents=True)
        tests_dir = app_root / "tests"
        tests_dir.mkdir()

        test_paths: list[Path] = []
        for _app, finding, _seed, _req, _cmp in entries:
            test_paths.append(write_test(finding, app_root, attempts=10, n=2))

        serial_by_path = {
            f.route.split()[1]: f.serial.model_dump(mode="json") for _, f, _, _, _ in entries
        }
        burst_by_path = {
            f.route.split()[1]: f.worst_burst.model_dump(mode="json") for _, f, _, _, _ in entries
        }

        (tests_dir / "conftest.py").write_text(
            f"""
import json
import os
import subprocess
from pathlib import Path
import writeskew.pytest_plugin as plugin
from writeskew.core.models import NormalizedState
from writeskew.testing import _DriverRunOutput

SERIAL_BY_PATH = {serial_by_path!r}
BURST_BY_PATH = {burst_by_path!r}

class FakeMatrixDockerSandbox:
    def __init__(self, app_dir, config):
        self.app_dir = Path(app_dir)
        self.config = config
        self.out_dir = self.app_dir / ".writeskew"
        self.trace_dir = self.out_dir / "trace"
        self.db_dsn = "postgresql://app:app@db:5432/app"
        self.allowed_hosts = frozenset({{"db"}})
        self.host_port = ("api", 8000)
        self.base_url = "http://api:8000"

    def up(self):
        return None

    def down(self):
        return None

    def exec_in_driver(self, cmd, check=True):
        if cmd[-1] == "snapshot":
            return subprocess.CompletedProcess(cmd, 0, "", "")
        inp = json.loads((self.out_dir / "testing-input.json").read_text())
        path = inp["path"]
        twin = os.environ["WRITESKEW_TEST_TWIN"]
        if inp["action"] == "serial":
            states = [NormalizedState.model_validate(SERIAL_BY_PATH[path])]
        else:
            raw = BURST_BY_PATH[path] if twin == "planted" else SERIAL_BY_PATH[path]
            states = [NormalizedState.model_validate(raw)] * inp["attempts"]
        (self.out_dir / "testing-output.json").write_text(
            _DriverRunOutput(states=states).model_dump_json()
        )
        return subprocess.CompletedProcess(cmd, 0, "", "")

plugin.DockerSandbox = FakeMatrixDockerSandbox
""",
            encoding="utf-8",
        )

        for twin, expected_rc in (("planted", 1), ("clean", 0)):
            env = {
                **os.environ,
                "WRITESKEW_APP_DIR": str(app_dir),
                "WRITESKEW_TEST_TWIN": twin,
            }
            for _run in range(3):
                proc = subprocess.run(
                    [sys.executable, "-m", "pytest", *[str(p) for p in test_paths], "-v"],
                    cwd=app_root,
                    env=env,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                assert proc.returncode == expected_rc, proc.stdout + proc.stderr
                expected_word = "FAILED" if twin == "planted" else "PASSED"
                for p in test_paths:
                    assert f"{p.name}::" in proc.stdout
                    assert expected_word in proc.stdout
