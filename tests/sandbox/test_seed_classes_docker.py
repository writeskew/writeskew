"""Docker integration tests for three-class boundary seeding (FR-10, S2-B-03).

Selected with: uv run pytest tests/sandbox -q -m docker -k seed
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from writeskew.core.models import (
    BugClass,
    RequestTrace,
    Route,
    SqlEvent,
    Target,
)
from writeskew.sandbox.compose import DockerSandbox
from writeskew.sandbox.seed import (
    apply,
    plan_duplicate_creation,
    plan_limit_boundary,
    plan_lost_update,
    read_before_values,
)
from writeskew.sandbox.snapshot import psql_command

BOOKSHOP_APP_DIR = Path("racebench/apps/bookshop/planted").resolve()
FIXTURES_DIR = Path(__file__).resolve().parents[2] / "tests" / "fixtures"


def _load_trace(filename: str, route: str) -> RequestTrace:
    events: list[SqlEvent] = []
    for line in (FIXTURES_DIR / filename).read_text(encoding="utf-8").splitlines():
        if line.strip():
            events.append(SqlEvent.model_validate(json.loads(line)))
    return RequestTrace(request_id="dry-0001", route=route, status_code=200, events=events)


def _docker_list(subcmd: str, project: str) -> list[str]:
    if subcmd == "ps":
        cmd = [
            "docker",
            "ps",
            "-a",
            "--filter",
            f"label=com.docker.compose.project={project}",
            "-q",
        ]
    else:
        cmd = [
            "docker",
            subcmd,
            "ls",
            "--filter",
            f"label=com.docker.compose.project={project}",
            "-q",
        ]
    res = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    return [line.strip() for line in res.stdout.splitlines() if line.strip()]


@pytest.mark.docker
def test_docker_seed_duplicate_creation_deletes_and_restores() -> None:
    """Duplicate-creation seeding removes existing key rows before snapshot and stays idempotent."""
    sandbox = DockerSandbox(BOOKSHOP_APP_DIR)
    sandbox.down()

    try:
        sandbox.up()
        psql = f"{psql_command(sandbox.db_dsn)} -A -t"

        # Pre-populate matching email to simulate pre-existing row in snapshot
        sandbox.exec_in_db(
            psql,
            input_data=(
                "INSERT INTO users (name, email) VALUES ('Existing', 'newuser@example.com');"
            ),
        )
        before_cnt = sandbox.exec_in_db(
            psql,
            input_data="SELECT COUNT(*) FROM users WHERE email = 'newuser@example.com';",
        ).stdout.strip()
        assert before_cnt == "1"

        target = Target(
            route=Route(method="POST", path="/signup", changes_data=True),
            table="users",
            likely_class=BugClass.DUPLICATE_CREATION,
            read_sql="SELECT id FROM users WHERE email = %(email)s",
            write_sql="INSERT INTO users (name, email) VALUES (%(name)s, %(email)s)",
            read_site=None,
            write_site=None,
            checked_columns=["users.email"],
        )
        trace = _load_trace("trace_bookshop_signup.jsonl", "POST /signup")
        plan = plan_duplicate_creation(target, trace)

        # Apply seed plan (deletes row) and verify idempotent repeat
        sandbox.seed(plan)
        sandbox.seed(plan)
        after_cnt = sandbox.exec_in_db(
            psql,
            input_data="SELECT COUNT(*) FROM users WHERE email = 'newuser@example.com';",
        ).stdout.strip()
        assert after_cnt == "0"

        # Snapshot captures deleted state; simulated burst insert is undone by restore()
        sandbox.snapshot()
        sandbox.exec_in_db(
            psql,
            input_data="INSERT INTO users (name, email) VALUES ('Copy1', 'newuser@example.com');",
        )
        sandbox.restore()
        restored_cnt = sandbox.exec_in_db(
            psql,
            input_data="SELECT COUNT(*) FROM users WHERE email = 'newuser@example.com';",
        ).stdout.strip()
        assert restored_cnt == "0"

    finally:
        sandbox.down()

    assert _docker_list("ps", sandbox.project_name) == []
    assert _docker_list("network", sandbox.project_name) == []
    assert _docker_list("volume", sandbox.project_name) == []


@pytest.mark.docker
def test_docker_seed_lost_update_and_limit_overrun() -> None:
    """Lost-update checks live starting value without overwrite; missing row raises."""
    sandbox = DockerSandbox(BOOKSHOP_APP_DIR)
    sandbox.down()

    try:
        sandbox.up()
        sandbox.snapshot()
        psql = f"{psql_command(sandbox.db_dsn)} -A -t"

        # 1. Lost update: reads live balance (100), records in reason, does NOT overwrite
        wallet_target = Target(
            route=Route(method="POST", path="/wallet/deposit", changes_data=True),
            table="wallets",
            likely_class=BugClass.LOST_UPDATE,
            read_sql="SELECT balance FROM wallets WHERE user_id = %(uid)s",
            write_sql="UPDATE wallets SET balance = %(bal)s WHERE user_id = %(uid)s",
            read_site=None,
            write_site=None,
            checked_columns=["wallets.balance"],
        )
        wallet_trace = _load_trace("trace_bookshop_wallet_deposit.jsonl", "POST /wallet/deposit")
        plan_lu = plan_lost_update(wallet_target, wallet_trace, before_values=None)
        applied = apply(sandbox, plan_lu)

        assert len(applied) == 1
        assert "started at 100; no limit" in applied[0].reason
        assert "started at 100; no limit" in plan_lu.boundaries[0].reason
        bal_after = sandbox.exec_in_db(
            psql,
            input_data="SELECT balance FROM wallets WHERE user_id = 1;",
        ).stdout.strip()
        assert bal_after == "100"

        # 2. Missing row raises clear RuntimeError
        missing_trace = RequestTrace(
            request_id="dry-0002",
            route="POST /wallet/deposit",
            status_code=200,
            events=[
                SqlEvent(
                    ts_ns=1,
                    pid=1,
                    request_id="dry-0002",
                    connection_id=1,
                    txn_seq=1,
                    kind="update",
                    statement="UPDATE wallets SET balance = %(bal)s WHERE user_id = %(uid)s",
                    parameters={"bal": 200, "uid": 999999},
                    tables=["wallets"],
                )
            ],
        )
        plan_missing = plan_lost_update(wallet_target, missing_trace, before_values=None)
        with pytest.raises(RuntimeError, match=r"does not exist in public\.wallets"):
            apply(sandbox, plan_missing)

        # 3. Limit overrun still seeds stock=1 and restores to 12
        checkout_target = Target(
            route=Route(method="POST", path="/checkout", changes_data=True),
            table="books",
            likely_class=BugClass.LIMIT_OVERRUN,
            read_sql="SELECT books.stock FROM books WHERE books.id = %(pk_1)s",
            write_sql="UPDATE books SET stock=%(stock)s WHERE books.id = %(books_id)s",
            read_site=None,
            write_site=None,
            checked_columns=["books.stock"],
        )
        checkout_trace = _load_trace("trace_bookshop_checkout.jsonl", "POST /checkout")
        before = read_before_values(sandbox, checkout_target, checkout_trace)
        plan_lo = plan_limit_boundary(checkout_target, checkout_trace, before)
        sandbox.seed(plan_lo)
        assert (
            sandbox.exec_in_db(
                psql, input_data="SELECT stock FROM books WHERE id = 3;"
            ).stdout.strip()
            == "1"
        )
        sandbox.restore()
        assert (
            sandbox.exec_in_db(
                psql, input_data="SELECT stock FROM books WHERE id = 3;"
            ).stdout.strip()
            == "12"
        )

    finally:
        sandbox.down()

    assert _docker_list("ps", sandbox.project_name) == []
    assert _docker_list("network", sandbox.project_name) == []
    assert _docker_list("volume", sandbox.project_name) == []
