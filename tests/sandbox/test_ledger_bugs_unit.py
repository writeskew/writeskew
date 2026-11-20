"""Unit tests for ledger racebench app bugs, schema, and idempotency (Lane B, S4-B-01).

No Docker daemon needed. Tests static properties of planted and clean ledger twins:
- bugs.yaml schema and entries
- file:line references in bugs.yaml
- code shapes: repository class, raw text() SQL, dependency row loading, transfer lost update
- every SQL statement on a single source line
- clean twin unique constraints and row locks
- byte-identity of shared files
- strict pinning in requirements.txt
- OpenAPI Idempotency-Key header declaration
- static idempotency of init_db
- PRD criterion: every bug class planted >= 3 times across public RaceBench
"""

from __future__ import annotations

import ast
from collections import Counter
from pathlib import Path

import yaml

from writeskew.core.models import BugClass

REPO_ROOT = Path(__file__).resolve().parents[2]
LEDGER_DIR = REPO_ROOT / "racebench" / "apps" / "ledger"
PLANTED_DIR = LEDGER_DIR / "planted"
CLEAN_DIR = LEDGER_DIR / "clean"


def test_ledger_bugs_yaml_schema_and_contents() -> None:
    """AC: bugs.yaml in the planted app lists exactly 6 bugs; clean is bugs: []."""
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
    assert len(bugs) == 6

    valid_classes = {b.value for b in BugClass}
    routes = []
    classes = {}
    for b in bugs:
        assert "route" in b
        assert "class" in b
        assert "read" in b
        assert "write" in b
        assert b["class"] in valid_classes
        routes.append(b["route"])
        classes[b["route"]] = b["class"]

    expected_routes = [
        "POST /withdrawals",
        "POST /accounts",
        "POST /invoices",
        "POST /transfers",
        "POST /payouts",
        "POST /notifications",
    ]
    assert routes == expected_routes
    assert classes["POST /withdrawals"] == "limit_overrun"
    assert classes["POST /accounts"] == "duplicate_creation"
    assert classes["POST /invoices"] == "duplicate_creation"
    assert classes["POST /transfers"] == "lost_update"
    assert classes["POST /payouts"] == "retry_duplication"
    assert classes["POST /notifications"] == "retry_duplication"


def test_ledger_bugs_yaml_read_write_lines_exist_and_match_statements() -> None:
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

        assert "execute(" in r_text, f"Read line {read_line_str} in {read_file} missing execute"
        assert "execute(" in w_text, f"Write line {write_line_str} in {write_file} missing execute"

        if route == "POST /withdrawals":
            assert "select" in r_text or "Account" in r_text
            assert "update" in w_text or "Account" in w_text
        elif route == "POST /accounts":
            assert "select" in r_text or "Account" in r_text
            assert "insert" in w_text or "Account" in w_text
        elif route == "POST /invoices":
            assert "check_sql" in r_text or "invoices" in r_text
            assert "insert_sql" in w_text or "invoices" in w_text
        elif route == "POST /transfers":
            assert "select" in r_text or "from_stmt" in r_text
            assert "update" in w_text or "update_from" in w_text
        elif route in ("POST /payouts", "POST /notifications"):
            assert "SELECT" in r_text or "check_sql" in r_text
            assert "INSERT" in w_text or "insert_sql" in w_text


def test_ledger_code_shapes_verification() -> None:
    """AC: App 3 uses the 5 requested code shapes:

    - repository class (AccountRepository in app/repository.py)
    - raw text() SQL in one route (app/routers/invoices.py)
    - session.execute(update(...)) with a computed value (withdrawals and transfers)
    - dependency that loads the row (app/dependencies.py: get_account_for_withdrawal)
    - background-free transfer between two accounts (app/routers/transfers.py: two updates).
    """
    repo_file = PLANTED_DIR / "app" / "repository.py"
    repo_content = repo_file.read_text(encoding="utf-8")
    assert "class AccountRepository" in repo_content
    assert "def find_by_account_number" in repo_content
    assert "def create" in repo_content

    invoices_file = PLANTED_DIR / "app" / "routers" / "invoices.py"
    invoices_content = invoices_file.read_text(encoding="utf-8")
    assert 'text("SELECT id FROM invoices WHERE reference = :ref")' in invoices_content
    assert "INSERT INTO invoices" in invoices_content

    dep_file = PLANTED_DIR / "app" / "dependencies.py"
    dep_content = dep_file.read_text(encoding="utf-8")
    assert "def get_account_for_withdrawal" in dep_content
    assert "select(Account)" in dep_content

    transfers_file = PLANTED_DIR / "app" / "routers" / "transfers.py"
    transfers_content = transfers_file.read_text(encoding="utf-8")
    expected_src_update = (
        "update(Account).where(Account.id == body.from_account_id).values(balance=new_from_balance)"
    )
    expected_dst_update = (
        "update(Account).where(Account.id == body.to_account_id).values(balance=new_to_balance)"
    )
    assert expected_src_update in transfers_content
    assert expected_dst_update in transfers_content


def test_ledger_every_sql_statement_on_one_line() -> None:
    """AC: Every SQL execute call sits on ONE source line across both twins."""
    files_to_check = [
        PLANTED_DIR / "app" / "repository.py",
        PLANTED_DIR / "app" / "dependencies.py",
        PLANTED_DIR / "app" / "routers" / "withdrawals.py",
        PLANTED_DIR / "app" / "routers" / "accounts.py",
        PLANTED_DIR / "app" / "routers" / "invoices.py",
        PLANTED_DIR / "app" / "routers" / "transfers.py",
        PLANTED_DIR / "app" / "routers" / "payouts.py",
        PLANTED_DIR / "app" / "routers" / "notifications.py",
        CLEAN_DIR / "app" / "repository.py",
        CLEAN_DIR / "app" / "dependencies.py",
        CLEAN_DIR / "app" / "routers" / "withdrawals.py",
        CLEAN_DIR / "app" / "routers" / "accounts.py",
        CLEAN_DIR / "app" / "routers" / "invoices.py",
        CLEAN_DIR / "app" / "routers" / "transfers.py",
        CLEAN_DIR / "app" / "routers" / "payouts.py",
        CLEAN_DIR / "app" / "routers" / "notifications.py",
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


def test_ledger_clean_twin_constraints_and_locking() -> None:
    """AC: Clean twin enforces unique constraints and row locks."""
    p_models = (PLANTED_DIR / "app" / "models.py").read_text(encoding="utf-8")
    c_models = (CLEAN_DIR / "app" / "models.py").read_text(encoding="utf-8")

    assert "unique=True" not in p_models.split("class Account")[1].split("class Transfer")[0]
    assert "unique=True" in c_models.split("class Account")[1].split("class Transfer")[0]

    assert "unique=True" not in p_models.split("class Invoice")[1].split("class IdempotencyKey")[0]
    assert "unique=True" in c_models.split("class Invoice")[1].split("class IdempotencyKey")[0]

    assert "unique=True" not in p_models.split("class IdempotencyKey")[1]
    assert "unique=True" in c_models.split("class IdempotencyKey")[1]

    # Row locking in clean
    clean_dep = (CLEAN_DIR / "app" / "dependencies.py").read_text(encoding="utf-8")
    assert "with_for_update()" in clean_dep

    clean_transfers = (CLEAN_DIR / "app" / "routers" / "transfers.py").read_text(encoding="utf-8")
    assert "with_for_update()" in clean_transfers


def test_ledger_byte_identical_files_except_intended() -> None:
    """AC: Shared files are byte-identical across twins (newlines normalized)."""
    intended_different = {
        "bugs.yaml",
        "app/models.py",
        "app/init_db.py",
        "app/repository.py",
        "app/dependencies.py",
        "app/routers/accounts.py",
        "app/routers/invoices.py",
        "app/routers/transfers.py",
        "app/routers/payouts.py",
        "app/routers/notifications.py",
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


def test_ledger_requirements_and_dockerfile_strictly_pinned() -> None:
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


def test_ledger_payouts_and_notifications_declare_idempotency_key_header() -> None:
    """AC: /payouts and /notifications declare Idempotency-Key header in OpenAPI."""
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

        for route_path in ("/payouts", "/notifications"):
            assert route_path in paths, f"{route_path} missing in OpenAPI paths"
            op = paths[route_path].get("post", {})
            params = op.get("parameters", [])
            found = False
            for p in params:
                if p.get("name") == "Idempotency-Key" and p.get("in") == "header":
                    found = True
                    assert p.get("required") is True
            assert found, f"OpenAPI schema must declare Idempotency-Key header on {route_path}"
    finally:
        sys.path = sys_path_orig
        for mod in list(sys.modules.keys()):
            if mod == "app" or mod.startswith("app."):
                del sys.modules[mod]


def test_ledger_init_db_idempotency_static_check() -> None:
    """AC: init_db contains no non-idempotent statements."""
    for twin_dir in (PLANTED_DIR, CLEAN_DIR):
        init_db_file = twin_dir / "app" / "init_db.py"
        content = init_db_file.read_text(encoding="utf-8")

        assert "DROP TABLE" not in content
        assert "TRUNCATE" not in content
        assert "WHERE NOT EXISTS" in content

    # Clean creates unique indexes
    c_content = (CLEAN_DIR / "app" / "init_db.py").read_text(encoding="utf-8")
    assert "CREATE UNIQUE INDEX IF NOT EXISTS uq_idempotency_keys_key" in c_content
    assert "CREATE UNIQUE INDEX IF NOT EXISTS uq_accounts_account_number" in c_content
    assert "CREATE UNIQUE INDEX IF NOT EXISTS uq_invoices_reference" in c_content


def test_public_racebench_each_class_planted_at_least_three_times() -> None:
    """AC: Every class planted >= 3 times across public RaceBench."""
    apps = ["bookshop", "couponshop", "ledger"]
    all_bugs = []
    for app_name in apps:
        yaml_path = REPO_ROOT / "racebench" / "apps" / app_name / "planted" / "bugs.yaml"
        assert yaml_path.exists(), f"{yaml_path} must exist"
        data = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
        all_bugs.extend(data["bugs"])

    counts = Counter(b["class"] for b in all_bugs)

    assert counts[BugClass.LIMIT_OVERRUN.value] >= 3, (
        f"limit_overrun has {counts[BugClass.LIMIT_OVERRUN.value]} bugs, need >= 3"
    )
    assert counts[BugClass.DUPLICATE_CREATION.value] >= 3, (
        f"duplicate_creation has {counts[BugClass.DUPLICATE_CREATION.value]} bugs, need >= 3"
    )
    assert counts[BugClass.LOST_UPDATE.value] >= 3, (
        f"lost_update has {counts[BugClass.LOST_UPDATE.value]} bugs, need >= 3"
    )
    assert counts[BugClass.RETRY_DUPLICATION.value] >= 3, (
        f"retry_duplication has {counts[BugClass.RETRY_DUPLICATION.value]} bugs, need >= 3"
    )
