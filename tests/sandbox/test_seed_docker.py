"""Integration tests for boundary seeding and identity generation requiring Docker.

Selected with: uv run pytest tests/sandbox -q -m docker
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from writeskew.core.models import (
    BugClass,
    IdentityMode,
    Route,
    SeedPlan,
    SqlEvent,
    Target,
)
from writeskew.sandbox.compose import DockerSandbox
from writeskew.sandbox.seed import plan_limit_boundary, read_before_values

BOOKSHOP_APP_DIR = Path("racebench/apps/bookshop/planted").resolve()
FIXTURES_DIR = Path(__file__).resolve().parents[2] / "tests" / "fixtures"
CHECKOUT_TRACE_PATH = FIXTURES_DIR / "trace_bookshop_checkout.jsonl"


def _docker_list(subcmd: str, project: str) -> list[str]:
    """List container, network or volume IDs filtered by compose project label."""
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


def _load_planted_trace_events() -> list[SqlEvent]:
    events: list[SqlEvent] = []
    for line in CHECKOUT_TRACE_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            events.append(SqlEvent.model_validate(json.loads(line)))
    return events


@pytest.mark.docker
def test_docker_boundary_seed_and_restore_lifecycle() -> None:
    """Test full boundary seed lifecycle against real bookshop database:

    1. sandbox.up()
    2. snapshot()
    3. read_before_values() from ws_snap_books
    4. plan_limit_boundary() -> set={'stock': 1}
    5. sandbox.seed(plan) -> executes in DB
    6. assert stock is 1 in DB
    7. sandbox.restore() -> restores original database state
    8. assert stock is 12 in DB (original state restored)
    9. sandbox.down() leaves nothing behind
    """
    sandbox = DockerSandbox(BOOKSHOP_APP_DIR)
    sandbox.down()

    try:
        sandbox.up()
        sandbox.snapshot()

        target = Target(
            route=Route(method="POST", path="/checkout", changes_data=True),
            table="books",
            likely_class=BugClass.LIMIT_OVERRUN,
            read_sql="SELECT books.id ...",
            write_sql="UPDATE books SET stock ...",
            read_site=None,
            write_site=None,
            checked_columns=["books.stock"],
        )
        events = _load_planted_trace_events()

        # Read before-values from ws_snap_books snapshot copy
        before_vals = read_before_values(sandbox, target, events)
        assert before_vals.get("stock") == 12 or 12 in before_vals.values()

        # Plan boundary
        plan = plan_limit_boundary(target, events, before_vals)
        assert len(plan.boundaries) == 1
        assert plan.boundaries[0].set == {"stock": 1}

        # Apply boundary plan to database
        sandbox.seed(plan)

        # Query database directly to assert stock is 1
        from writeskew.sandbox.snapshot import psql_command

        cmd = f"{psql_command(sandbox.db_dsn)} -A -t"
        proc_seeded = sandbox.exec_in_db(cmd, input_data="SELECT stock FROM books WHERE id = 3;")
        assert proc_seeded.stdout.strip() == "1", (
            f"Expected seeded stock=1, got {proc_seeded.stdout.strip()}"
        )

        # Restore database to original snapshot
        sandbox.restore()

        # Query database again to assert original stock=12 is restored
        proc_restored = sandbox.exec_in_db(cmd, input_data="SELECT stock FROM books WHERE id = 3;")
        assert proc_restored.stdout.strip() == "12", (
            f"Expected restored stock=12, got {proc_restored.stdout.strip()}"
        )

    finally:
        sandbox.down()

    assert _docker_list("ps", sandbox.project_name) == []
    assert _docker_list("network", sandbox.project_name) == []
    assert _docker_list("volume", sandbox.project_name) == []


@pytest.mark.docker
def test_docker_identities_both_modes_and_n_greater_than_users() -> None:
    """Test identities against bookshop's real database users and auth config:

    1. same-user mode returns identical headers for user 1
    2. many-users mode returns distinct headers for users 1..n
    3. n > users (e.g. 60 > 50) clones rows in simple users table
    4. down() leaves nothing behind
    """
    sandbox = DockerSandbox(BOOKSHOP_APP_DIR)
    sandbox.down()

    try:
        sandbox.up()

        # 1. same-user mode: 5 identical headers for user 1
        headers_same = sandbox.identities(5, IdentityMode.SAME_USER)
        assert len(headers_same) == 5
        for h in headers_same:
            assert h == {"Authorization": "Bearer user-1"}

        # 2. many-users mode: 5 distinct headers for users 1..5
        headers_many = sandbox.identities(5, IdentityMode.MANY_USERS)
        assert len(headers_many) == 5
        expected = [
            {"Authorization": "Bearer user-1"},
            {"Authorization": "Bearer user-2"},
            {"Authorization": "Bearer user-3"},
            {"Authorization": "Bearer user-4"},
            {"Authorization": "Bearer user-5"},
        ]
        assert headers_many == expected

        # 3. Pipeline order: seed(plan.users=55) -> snapshot -> restore -> identities
        # Bookshop initial db has 50 users (id 1..50); seed with users=55 clones 5 rows
        plan_users = SeedPlan(boundaries=[], users=55)
        sandbox.seed(plan_users)

        # Snapshot and restore: cloned users must be captured in snapshot and survive restore
        sandbox.snapshot()
        sandbox.restore()

        # identities() reads the pre-snapshot seeded users (all 55 distinct)
        headers_large = sandbox.identities(55, IdentityMode.MANY_USERS)
        assert len(headers_large) == 55
        auth_values = [h["Authorization"] for h in headers_large]
        assert len(set(auth_values)) == 55

        # Requesting more than the 55 users does NOT clone; it caps to 55 and warns
        pattern = r"Database has only 55 users.*Capping to 55 identities"
        with pytest.warns(UserWarning, match=pattern):
            capped = sandbox.identities(60, IdentityMode.MANY_USERS)
        assert len(capped) == 55

    finally:
        sandbox.down()

    assert _docker_list("ps", sandbox.project_name) == []
    assert _docker_list("network", sandbox.project_name) == []
    assert _docker_list("volume", sandbox.project_name) == []
