"""Unit tests for DockerSandbox (no Docker daemon required)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from writeskew.core.interfaces import Sandbox
from writeskew.core.models import IdentityMode, SeedPlan
from writeskew.sandbox.compose import (
    DockerSandbox,
    compute_project_name,
    extract_dsn_from_compose_json,
    normalize_dsn,
)


def test_project_naming_format_and_determinism(tmp_path: Path) -> None:
    app_dir = tmp_path / "BookShopApp"
    app_dir.mkdir()

    name1 = compute_project_name(app_dir)
    name2 = compute_project_name(app_dir)
    assert name1 == name2, "Project name must be deterministic for the same path"

    # Must follow ws-<dirname>-<hash6> format
    assert name1.startswith("ws-bookshopapp-")
    match = re.match(r"^ws-[a-z0-9_-]+-([0-9a-f]{6})$", name1)
    assert match is not None, f"Expected 6 hex chars at end, got {name1}"

    # Different paths must produce different hashes
    other_dir = tmp_path / "OtherApp"
    other_dir.mkdir()
    name_other = compute_project_name(other_dir)
    assert name_other != name1


def test_dsn_normalization() -> None:
    cases = [
        (
            "postgresql+psycopg://bookshop:bookshop@db:5432/bookshop",
            "postgresql://bookshop:bookshop@db:5432/bookshop",
        ),
        (
            "postgresql+psycopg2://user:secret@localhost:5432/mydb",
            "postgresql://user:secret@localhost:5432/mydb",
        ),
        (
            "postgresql+asyncpg://app:app@postgres:5432/appdb",
            "postgresql://app:app@postgres:5432/appdb",
        ),
        (
            "postgresql://already:standard@db:5432/bookshop",
            "postgresql://already:standard@db:5432/bookshop",
        ),
    ]
    for raw, expected in cases:
        assert normalize_dsn(raw) == expected


def test_extract_dsn_from_compose_json() -> None:
    # Dict environment
    data_dict = {
        "services": {
            "api": {
                "environment": {
                    "DATABASE_URL": "postgresql+psycopg://u:p@db:5432/d",
                    "OTHER_VAR": "value",
                }
            }
        }
    }
    assert extract_dsn_from_compose_json(data_dict, "api") == "postgresql://u:p@db:5432/d"

    # List environment
    data_list = {
        "services": {
            "api": {
                "environment": [
                    "OTHER_VAR=value",
                    "DATABASE_URL=postgresql+psycopg://u:p@db:5432/d",
                ]
            }
        }
    }
    assert extract_dsn_from_compose_json(data_list, "api") == "postgresql://u:p@db:5432/d"


def test_missing_database_url_raises() -> None:
    # Missing service
    with pytest.raises(ValueError, match="Service 'web' not found"):
        extract_dsn_from_compose_json({"services": {"api": {}}}, "web")

    # Missing DATABASE_URL in environment dict
    with pytest.raises(ValueError, match="DATABASE_URL not found"):
        extract_dsn_from_compose_json({"services": {"api": {"environment": {"OTHER": "1"}}}}, "api")

    # Missing DATABASE_URL in environment list
    with pytest.raises(ValueError, match="DATABASE_URL not found"):
        extract_dsn_from_compose_json({"services": {"api": {"environment": ["OTHER=1"]}}}, "api")

    # None environment
    with pytest.raises(ValueError, match="DATABASE_URL not found"):
        extract_dsn_from_compose_json({"services": {"api": {"environment": None}}}, "api")


def test_sandbox_runtime_checkable() -> None:
    sandbox = DockerSandbox("racebench/apps/bookshop/planted")
    assert isinstance(sandbox, Sandbox), "DockerSandbox must satisfy Sandbox protocol"

    assert sandbox.base_url == "http://api:8000"
    assert sandbox.host_port == ("api", 8000)
    assert sandbox.trace_dir.name == "traces"

    # Stubbed methods raise NotImplementedError naming the future tasks
    with pytest.raises(NotImplementedError, match="S1-B-02"):
        sandbox.snapshot()

    with pytest.raises(NotImplementedError, match="S1-B-02"):
        sandbox.restore()

    with pytest.raises(NotImplementedError, match="S1-B-04"):
        sandbox.seed(SeedPlan())

    with pytest.raises(NotImplementedError, match="S1-B-04"):
        sandbox.identities(2, IdentityMode.SAME_USER)

    with pytest.raises(NotImplementedError, match="S3-B-01"):
        sandbox.stub_calls()
