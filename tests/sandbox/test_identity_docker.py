"""Docker integration tests for no-config OAuth2 identity detection (S2-B-02)."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from writeskew.core.models import IdentityMode, SeedPlan
from writeskew.sandbox.auth_detect import (
    inspect_and_seed_users_db,
    make_driver_http_requester,
)
from writeskew.sandbox.compose import DockerSandbox
from writeskew.sandbox.driver import write_handoff

pytestmark = pytest.mark.docker

REPO_ROOT = Path(__file__).resolve().parents[2]
OAUTH_FIXTURE_DIR = REPO_ROOT / "tests" / "sandbox" / "fixtures" / "oauth_app"
BOOKSHOP_PLANTED_DIR = REPO_ROOT / "racebench" / "apps" / "bookshop" / "planted"


def _assert_no_leftovers(project: str) -> None:
    ps = subprocess.run(
        ["docker", "ps", "-aq", "--filter", f"label=com.docker.compose.project={project}"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert ps.stdout.strip() == "", f"Leftover containers for {project}: {ps.stdout}"

    nets = subprocess.run(
        [
            "docker",
            "network",
            "ls",
            "-q",
            "--filter",
            f"label=com.docker.compose.project={project}",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert nets.stdout.strip() == "", f"Leftover networks for {project}: {nets.stdout}"

    vols = subprocess.run(
        ["docker", "volume", "ls", "-q", "--filter", f"label=com.docker.compose.project={project}"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert vols.stdout.strip() == "", f"Leftover volumes for {project}: {vols.stdout}"


def test_identity_oauth_no_config_gets_20_distinct_tokens() -> None:
    sandbox = DockerSandbox(OAUTH_FIXTURE_DIR)
    sandbox.down()
    try:
        sandbox.up()
        plan = SeedPlan(boundaries=[], identity=IdentityMode.MANY_USERS, users=20)
        sandbox.seed(plan)
        sandbox.snapshot()
        sandbox.restore()

        headers = sandbox.identities(20, IdentityMode.MANY_USERS, needs_auth=True)
        assert len(headers) == 20
        tokens = [h["Authorization"] for h in headers]
        assert all(tok.startswith("Bearer ") for tok in tokens)
        assert len(set(tokens)) == 20

        requester = make_driver_http_requester(sandbox)
        resp0 = requester("GET", "http://api:8000/me", headers=headers[0])
        assert resp0.status == 200
        assert resp0.json()["email"] == "writeskew-user-0@example.com"

        resp19 = requester("GET", "http://api:8000/me", headers=headers[19])
        assert resp19.status == 200
        assert resp19.json()["email"] == "writeskew-user-19@example.com"

        resp_unauth = requester("GET", "http://api:8000/me")
        assert resp_unauth.status == 401

        same_headers = sandbox.identities(5, IdentityMode.SAME_USER, needs_auth=True)
        assert len(same_headers) == 5
        assert len({h["Authorization"] for h in same_headers}) == 1
        assert requester("GET", "http://api:8000/me", headers=same_headers[0]).status == 200

        # Verify Postgres 16 metadata + left(col, 16) SQL compatibility cleanly
        supported, reason, _ = inspect_and_seed_users_db(sandbox, 0, dry_run=True)
        assert not supported
        assert reason is not None
        assert "failed to inspect" not in reason
        assert "failed to sample" not in reason

        # Also prove DriverSandbox inside the driver container handles no-config OAuth2
        write_handoff(sandbox)
        driver_proc = sandbox.exec_in_driver(
            [
                "python",
                "-c",
                (
                    "import json; "
                    "from writeskew.core.models import IdentityMode; "
                    "from writeskew.sandbox.driver import DriverSandbox; "
                    "ds = DriverSandbox.from_handoff(); "
                    "hdrs = ds.identities(20, IdentityMode.MANY_USERS, needs_auth=True); "
                    "print(json.dumps([h['Authorization'] for h in hdrs]))"
                ),
            ]
        )
        driver_tokens = json.loads(driver_proc.stdout.strip())
        assert len(driver_tokens) == 20
        assert len(set(driver_tokens)) == 20
    finally:
        sandbox.down()
        shutil.rmtree(OAUTH_FIXTURE_DIR / ".writeskew", ignore_errors=True)

    _assert_no_leftovers(sandbox.project_name)


def test_identity_bookshop_explicit_auth_still_works() -> None:
    sandbox = DockerSandbox(BOOKSHOP_PLANTED_DIR)
    sandbox.down()
    try:
        sandbox.up()
        sandbox.seed(SeedPlan(boundaries=[], identity=IdentityMode.MANY_USERS, users=20))
        headers = sandbox.identities(20, IdentityMode.MANY_USERS)
        assert len(headers) == 20
        assert len({h["Authorization"] for h in headers}) == 20
        assert all(h["Authorization"].startswith("Bearer user-") for h in headers)
    finally:
        sandbox.down()

    _assert_no_leftovers(sandbox.project_name)
