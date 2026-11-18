"""Pytest plugin providing session-scoped sandbox fixtures for generated tests (FR-24).

Registered as a ``pytest11`` entry point in ``pyproject.toml``. Starts the Docker sandbox
once per pytest session for the app in ``WRITESKEW_APP_DIR`` (default: the repo root).
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest

from writeskew.core.config import load
from writeskew.sandbox import DockerSandbox
from writeskew.sandbox.driver import write_handoff
from writeskew.testing import AppClient, SandboxDb, init_driver_snapshot


@pytest.fixture(scope="session")
def _writeskew_warmed_routes() -> set[str]:
    """Routes that have already warmed up worker database pools in this session."""
    return set()


@pytest.fixture(scope="session")
def writeskew_sandbox() -> Iterator[DockerSandbox]:
    """Start the writeskew Docker sandbox once per pytest session."""
    app_dir = Path(os.environ.get("WRITESKEW_APP_DIR", ".")).resolve()
    config = load(app_dir)
    sandbox = DockerSandbox(app_dir, config)
    try:
        sandbox.up()
        write_handoff(sandbox)
        init_driver_snapshot(sandbox)
        yield sandbox
    finally:
        sandbox.down()


@pytest.fixture
def sandbox_db(
    writeskew_sandbox: DockerSandbox,
    _writeskew_warmed_routes: set[str],
) -> SandboxDb:
    """Per-test seeding handle backed by the session sandbox."""
    return SandboxDb(writeskew_sandbox, warmed_routes=_writeskew_warmed_routes)


@pytest.fixture
def app_client(writeskew_sandbox: DockerSandbox, sandbox_db: SandboxDb) -> AppClient:
    """Per-test client backed by the session sandbox."""
    return AppClient(writeskew_sandbox, db=sandbox_db)
