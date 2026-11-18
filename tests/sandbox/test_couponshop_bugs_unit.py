"""Unit tests for couponshop racebench app bugs, schema, and idempotency (Lane B, S3-B-02).

No Docker daemon needed. Tests static properties of planted and clean couponshop twins:
- bugs.yaml schema and entries
- file:line references in bugs.yaml
- points separation (route has no SQL, service has read and write)
- absence of unique constraint in planted vs presence in clean
- single-line SQL statements
- byte-identity of shared files
- strict pinning in requirements.txt
- OpenAPI Idempotency-Key header declaration
- static idempotency of init_db
"""

from __future__ import annotations

import ast
from pathlib import Path

import yaml

from writeskew.core.models import BugClass

REPO_ROOT = Path(__file__).resolve().parents[2]
COUPONSHOP_DIR = REPO_ROOT / "racebench" / "apps" / "couponshop"
PLANTED_DIR = COUPONSHOP_DIR / "planted"
CLEAN_DIR = COUPONSHOP_DIR / "clean"


def test_couponshop_bugs_yaml_schema_and_contents() -> None:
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

    assert routes == ["POST /coupons/redeem", "POST /payments", "POST /points/add"]


def test_couponshop_bugs_yaml_read_write_lines_exist_and_match_statements() -> None:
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

        if route == "POST /coupons/redeem":
            assert "select" in r_text and ("Coupon" in r_text or "coupons" in r_text)
            assert "update" in w_text and ("Coupon" in w_text or "coupons" in w_text)
        elif route == "POST /payments":
            assert "SELECT" in r_text and "idempotency_keys" in r_text
            assert "INSERT" in w_text and "idempotency_keys" in w_text
        elif route == "POST /points/add":
            assert "select" in r_text and ("Account" in r_text or "accounts" in r_text)
            assert "update" in w_text and ("Account" in w_text or "accounts" in w_text)


def test_couponshop_points_route_no_sql_and_service_has_both() -> None:
    """AC: app/points.py contains NO SQL; read and write are both in app/services/points.py."""
    for twin_dir in (PLANTED_DIR, CLEAN_DIR):
        route_file = twin_dir / "app" / "points.py"
        content = route_file.read_text(encoding="utf-8")

        assert "execute(" not in content
        assert "text(" not in content
        assert "select(" not in content
        assert "update(" not in content
        assert "insert(" not in content
        assert "delete(" not in content

        # AST check on route file: no execute calls
        tree = ast.parse(content, filename=str(route_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                name = ""
                if isinstance(node.func, ast.Attribute):
                    name = node.func.attr
                elif isinstance(node.func, ast.Name):
                    name = node.func.id
                assert name != "execute", f"app/points.py in {twin_dir.name} contains execute()"

    # Verify planted services/points.py has both read and write
    p_service = (PLANTED_DIR / "app" / "services" / "points.py").read_text(encoding="utf-8")
    assert "select(Account.points)" in p_service
    assert "update(Account)" in p_service


def test_couponshop_idempotency_keys_constraint_difference() -> None:
    """AC: Planted has no unique constraint on idempotency_keys.key; clean has."""
    p_models = (PLANTED_DIR / "app" / "models.py").read_text(encoding="utf-8")
    c_models = (CLEAN_DIR / "app" / "models.py").read_text(encoding="utf-8")

    assert "unique=True" not in p_models.split("class IdempotencyKey")[1]
    assert "unique=True" in c_models.split("class IdempotencyKey")[1]

    # Verify AST on IdempotencyKey class in clean
    c_tree = ast.parse(c_models)
    clean_unique = False
    for node in ast.walk(c_tree):
        if isinstance(node, ast.ClassDef) and node.name == "IdempotencyKey":
            for stmt in node.body:
                if (
                    isinstance(stmt, ast.AnnAssign)
                    and getattr(stmt.target, "id", "") == "key"
                    and "unique=True" in ast.unparse(stmt)
                ):
                    clean_unique = True
    assert clean_unique, "clean IdempotencyKey must have unique=True on key"

    # Verify AST on IdempotencyKey class in planted
    p_tree = ast.parse(p_models)
    for node in ast.walk(p_tree):
        if isinstance(node, ast.ClassDef) and node.name == "IdempotencyKey":
            for stmt in node.body:
                if isinstance(stmt, ast.AnnAssign) and getattr(stmt.target, "id", "") == "key":
                    assert "unique=True" not in ast.unparse(stmt), (
                        "planted IdempotencyKey must NOT have unique=True on key"
                    )


def test_couponshop_clean_coupon_update_and_rowcount() -> None:
    """AC: Clean coupon UPDATE contains `used = false` and checks the row count."""
    clean_coupon = (CLEAN_DIR / "app" / "coupons.py").read_text(encoding="utf-8")
    assert "used = false" in clean_coupon
    assert "row is None" in clean_coupon or "rowcount" in clean_coupon


def test_couponshop_every_sql_statement_on_one_line() -> None:
    """AC: Every SQL statement sits on ONE source line."""
    files_to_check = [
        PLANTED_DIR / "app" / "coupons.py",
        PLANTED_DIR / "app" / "payments.py",
        PLANTED_DIR / "app" / "services" / "points.py",
        CLEAN_DIR / "app" / "coupons.py",
        CLEAN_DIR / "app" / "payments.py",
        CLEAN_DIR / "app" / "services" / "points.py",
    ]

    for f in files_to_check:
        tree = ast.parse(f.read_text(encoding="utf-8"), filename=str(f))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                name = ""
                if isinstance(node.func, ast.Attribute):
                    name = node.func.attr
                elif isinstance(node.func, ast.Name):
                    name = node.func.id
                if name == "execute":
                    assert node.lineno == node.end_lineno, (
                        f"In {f.name}, execute call spans lines {node.lineno} to {node.end_lineno}"
                    )


def test_couponshop_byte_identical_files_except_intended() -> None:
    """AC: Shared files are byte-identical across twins (newlines normalized)."""
    intended_different = {
        "bugs.yaml",
        "app/models.py",
        "app/init_db.py",
        "app/coupons.py",
        "app/payments.py",
        "app/services/points.py",
    }

    planted_files = {
        p.relative_to(PLANTED_DIR).as_posix()
        for p in PLANTED_DIR.rglob("*")
        if p.is_file()
        and not p.name.endswith(".pyc")
        and "__pycache__" not in p.parts
        and ".writeskew" not in p.parts
    }
    clean_files = {
        p.relative_to(CLEAN_DIR).as_posix()
        for p in CLEAN_DIR.rglob("*")
        if p.is_file()
        and not p.name.endswith(".pyc")
        and "__pycache__" not in p.parts
        and ".writeskew" not in p.parts
    }

    assert planted_files == clean_files

    for rel in planted_files:
        p_bytes = (PLANTED_DIR / rel).read_bytes().replace(b"\r\n", b"\n")
        c_bytes = (CLEAN_DIR / rel).read_bytes().replace(b"\r\n", b"\n")
        if rel in intended_different:
            assert p_bytes != c_bytes, f"Expected {rel} to differ between twins"
        else:
            assert p_bytes == c_bytes, f"Expected {rel} to be byte-identical between twins"


def test_couponshop_requirements_and_dockerfile_byte_identical_and_pinned() -> None:
    """AC: Dockerfile and requirements.txt are byte-identical and all pins use ==."""
    p_req = (PLANTED_DIR / "requirements.txt").read_bytes().replace(b"\r\n", b"\n")
    c_req = (CLEAN_DIR / "requirements.txt").read_bytes().replace(b"\r\n", b"\n")
    assert p_req == c_req

    p_df = (PLANTED_DIR / "Dockerfile").read_bytes().replace(b"\r\n", b"\n")
    c_df = (CLEAN_DIR / "Dockerfile").read_bytes().replace(b"\r\n", b"\n")
    assert p_df == c_df

    for line in p_req.decode("utf-8").splitlines():
        line_clean = line.strip()
        if line_clean and not line_clean.startswith("#"):
            assert "==" in line_clean, f"Requirement {line_clean} is not strictly pinned with =="


def test_couponshop_payments_declares_idempotency_key_header() -> None:
    """AC: /payments declares Idempotency-Key header in OpenAPI."""
    import sys

    sys_path_orig = list(sys.path)
    try:
        sys.path.insert(0, str(PLANTED_DIR))
        for mod in list(sys.modules.keys()):
            if mod == "app" or mod.startswith("app."):
                del sys.modules[mod]
        import app.main

        openapi = app.main.app.openapi()
        paths = openapi.get("paths", {})
        assert "/payments" in paths
        payments_post = paths["/payments"].get("post", {})
        params = payments_post.get("parameters", [])

        found_header = False
        for p in params:
            if p.get("name") == "Idempotency-Key" and p.get("in") == "header":
                found_header = True
                assert p.get("required") is True
        assert found_header, "OpenAPI schema must declare Idempotency-Key header on /payments"
    finally:
        sys.path = sys_path_orig
        for mod in list(sys.modules.keys()):
            if mod == "app" or mod.startswith("app."):
                del sys.modules[mod]


def test_couponshop_init_db_idempotency_static_check() -> None:
    """AC: init_db contains no non-idempotent statements."""
    for twin_dir in (PLANTED_DIR, CLEAN_DIR):
        init_db_file = twin_dir / "app" / "init_db.py"
        content = init_db_file.read_text(encoding="utf-8")

        assert "DROP TABLE" not in content
        assert "TRUNCATE" not in content
        assert "WHERE NOT EXISTS" in content

    # Planted does not create unique index/constraint on key
    p_content = (PLANTED_DIR / "app" / "init_db.py").read_text(encoding="utf-8")
    assert "UNIQUE INDEX" not in p_content
    assert "UNIQUE CONSTRAINT" not in p_content

    # Clean does create unique index
    c_content = (CLEAN_DIR / "app" / "init_db.py").read_text(encoding="utf-8")
    assert "CREATE UNIQUE INDEX IF NOT EXISTS uq_idempotency_keys_key" in c_content
