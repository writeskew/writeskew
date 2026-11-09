"""Unit tests for bookshop racebench app bugs, schema, and idempotency (Lane B, S2-B-01).

No Docker daemon needed. Tests static properties of planted and clean bookshop twins:
- bugs.yaml schema and entries
- file:line references in bugs.yaml
- byte-identity of lottery.py
- absence of unique constraint in planted vs presence in clean
- single-line SQL statements
- static idempotency of init_db
"""

from __future__ import annotations

import ast
from pathlib import Path

import yaml

from writeskew.core.models import BugClass

REPO_ROOT = Path(__file__).resolve().parents[2]
PLANTED_DIR = REPO_ROOT / "racebench" / "apps" / "bookshop" / "planted"
CLEAN_DIR = REPO_ROOT / "racebench" / "apps" / "bookshop" / "clean"


def test_bookshop_bugs_yaml_schema_and_contents() -> None:
    """AC: bugs.yaml in the planted app lists exactly 3 bugs; clean is bugs: []."""
    planted_yaml_path = PLANTED_DIR / "bugs.yaml"
    clean_yaml_path = CLEAN_DIR / "bugs.yaml"

    assert planted_yaml_path.exists(), "planted/bugs.yaml must exist"
    assert clean_yaml_path.exists(), "clean/bugs.yaml must exist"

    planted_data = yaml.safe_load(planted_yaml_path.read_text(encoding="utf-8"))
    clean_data = yaml.safe_load(clean_yaml_path.read_text(encoding="utf-8"))

    assert isinstance(planted_data, dict)
    assert "bugs" in planted_data
    assert clean_data == {"bugs": []}

    bugs = planted_data["bugs"]
    assert len(bugs) == 3

    valid_classes = {b.value for b in BugClass}
    routes = []
    for b in bugs:
        assert "route" in b
        assert "class" in b
        assert "read" in b
        assert "write" in b
        assert b["class"] in valid_classes
        routes.append(b["route"])

    assert routes == ["POST /checkout", "POST /signup", "POST /wallet/deposit"]
    assert "POST /lottery" not in routes


def test_bookshop_bugs_yaml_read_write_lines_exist_and_match_statements() -> None:
    """AC: Each read/write file:line exists and contains expected SQL statements."""
    planted_yaml_path = PLANTED_DIR / "bugs.yaml"
    planted_data = yaml.safe_load(planted_yaml_path.read_text(encoding="utf-8"))

    for bug in planted_data["bugs"]:
        route = bug["route"]
        read_file, read_line_str = bug["read"].split(":")
        write_file, write_line_str = bug["write"].split(":")

        read_path = PLANTED_DIR / read_file
        write_path = PLANTED_DIR / write_file

        assert read_path.exists(), f"File {read_path} must exist"
        assert write_path.exists(), f"File {write_path} must exist"

        read_lines = read_path.read_text(encoding="utf-8").splitlines()
        write_lines = write_path.read_text(encoding="utf-8").splitlines()

        r_idx = int(read_line_str) - 1
        w_idx = int(write_line_str) - 1

        assert 0 <= r_idx < len(read_lines), f"Line {read_line_str} out of range in {read_file}"
        assert 0 <= w_idx < len(write_lines), f"Line {write_line_str} out of range in {write_file}"

        r_text = read_lines[r_idx]
        w_text = write_lines[w_idx]

        if route == "POST /checkout":
            assert "Book" in r_text or "SELECT" in r_text
            assert "commit" in w_text or "UPDATE" in w_text
        elif route == "POST /signup":
            assert "SELECT" in r_text and "users" in r_text
            assert "INSERT" in w_text and "users" in w_text
        elif route == "POST /wallet/deposit":
            assert "SELECT" in r_text and "wallets" in r_text
            assert "UPDATE" in w_text and "wallets" in w_text


def test_bookshop_lottery_byte_identical_and_not_in_bugs() -> None:
    """AC: lottery.py is byte-identical in both twins and not in bugs.yaml."""
    p_lottery = (PLANTED_DIR / "app" / "lottery.py").read_bytes().replace(b"\r\n", b"\n")
    c_lottery = (CLEAN_DIR / "app" / "lottery.py").read_bytes().replace(b"\r\n", b"\n")

    assert p_lottery == c_lottery

    planted_bugs = yaml.safe_load((PLANTED_DIR / "bugs.yaml").read_text(encoding="utf-8"))["bugs"]
    for b in planted_bugs:
        assert "lottery" not in b["route"]
        assert "lottery" not in b["read"]
        assert "lottery" not in b["write"]


def test_bookshop_users_email_constraint_difference() -> None:
    """AC: Planted has no unique constraint on users.email, clean has."""
    p_models = (PLANTED_DIR / "app" / "models.py").read_text(encoding="utf-8")
    c_models = (CLEAN_DIR / "app" / "models.py").read_text(encoding="utf-8")

    assert "unique=True" not in p_models
    assert "unique=True" in c_models

    # Also parse AST to verify it is on the email column in User
    c_tree = ast.parse(c_models)
    found_unique_email = False
    for node in ast.walk(c_tree):
        if isinstance(node, ast.ClassDef) and node.name == "User":
            for stmt in node.body:
                if (
                    isinstance(stmt, ast.AnnAssign)
                    and getattr(stmt.target, "id", "") == "email"
                    and "unique=True" in ast.unparse(stmt)
                ):
                    found_unique_email = True
    assert found_unique_email, "clean User model must have unique=True on email"

    p_tree = ast.parse(p_models)
    for node in ast.walk(p_tree):
        if isinstance(node, ast.ClassDef) and node.name == "User":
            for stmt in node.body:
                if isinstance(stmt, ast.AnnAssign) and getattr(stmt.target, "id", "") == "email":
                    assert "unique=True" not in ast.unparse(stmt), (
                        "planted User must NOT have unique=True on email"
                    )


def test_bookshop_every_sql_statement_on_one_line() -> None:
    """AC: Every SQL statement sits on ONE source line (rule b)."""
    files_to_check = [
        PLANTED_DIR / "app" / "signup.py",
        PLANTED_DIR / "app" / "wallet.py",
        PLANTED_DIR / "app" / "lottery.py",
        CLEAN_DIR / "app" / "signup.py",
        CLEAN_DIR / "app" / "wallet.py",
        CLEAN_DIR / "app" / "lottery.py",
    ]

    for f in files_to_check:
        tree = ast.parse(f.read_text(encoding="utf-8"), filename=str(f))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                func_name = ""
                if isinstance(node.func, ast.Attribute):
                    func_name = node.func.attr
                elif isinstance(node.func, ast.Name):
                    func_name = node.func.id
                if func_name == "execute":
                    # Check that the execute call starts and ends on the same line
                    assert node.lineno == node.end_lineno, (
                        f"In {f.name}, execute call spans multiple lines: "
                        f"lines {node.lineno} to {node.end_lineno}"
                    )


def test_bookshop_init_db_idempotency_static_check() -> None:
    """AC: init_db contains no non-idempotent statements (static check)."""
    for twin_dir in (PLANTED_DIR, CLEAN_DIR):
        init_db_file = twin_dir / "app" / "init_db.py"
        content = init_db_file.read_text(encoding="utf-8")

        assert "DROP TABLE" not in content
        assert "TRUNCATE" not in content

        # Check that insert operations use NOT EXISTS guards
        assert "WHERE NOT EXISTS" in content or "ON CONFLICT" in content
        assert "ALTER TABLE users ADD COLUMN IF NOT EXISTS email" in content

    # Verify planted init_db does NOT create unique constraint/index on email
    planted_content = (PLANTED_DIR / "app" / "init_db.py").read_text(encoding="utf-8")
    assert "UNIQUE INDEX" not in planted_content
    assert "UNIQUE CONSTRAINT" not in planted_content
    assert "unique=True" not in (PLANTED_DIR / "app" / "models.py").read_text(encoding="utf-8")

    # Clean init_db does create unique index
    clean_content = (CLEAN_DIR / "app" / "init_db.py").read_text(encoding="utf-8")
    assert "CREATE UNIQUE INDEX IF NOT EXISTS uq_users_email" in clean_content
