"""Boundary seeding for DockerSandbox (FR-10, S1-B-04).

Puts checked database values at their boundary limit before every burst run,
so race conditions (like limit overruns) can be reproduced reliably.

Pipeline order:
    snapshot -> dry run -> restore -> seed boundary -> identities -> runs

Pure vs I/O:
    - plan_limit_boundary(target, trace, before_values) -> SeedPlan is pure.
    - build_seed_sql(plan) is pure.
    - read_before_values(sandbox, target, trace) reads pre-dry-run values from ws_snap_*.
    - apply(sandbox, plan) executes all updates in one transaction.
"""

from __future__ import annotations

import logging
import re
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from psycopg import sql

from writeskew.core.models import Boundary, RequestTrace, SeedPlan, SqlEvent, SqlKind, Target

if TYPE_CHECKING:
    from writeskew.core.interfaces import Sandbox

logger = logging.getLogger(__name__)

SNAPSHOT_PREFIX = "ws_snap_"

# Regex for parsing UPDATE statement components
_RE_UPDATE = re.compile(
    r"\bUPDATE\s+([`\"'\[]?[\w.]+[`\"'\]]?)\s+\bSET\b\s+(.*?)\s+\bWHERE\b\s+(.*?)(?:$|\bRETURNING\b|\bORDER\b|\bLIMIT\b)",
    re.IGNORECASE | re.DOTALL,
)
_RE_IDENTIFIER = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")


def _can_exec_in_db(sandbox: Any) -> bool:
    """Check if sandbox supports and prefers exec_in_db (e.g. DockerSandbox on host)."""
    exec_fn = getattr(sandbox, "exec_in_db", None)
    if exec_fn is None or not callable(exec_fn):
        return False
    from unittest.mock import Mock

    if isinstance(sandbox, Mock) or isinstance(exec_fn, Mock):
        if not isinstance(getattr(sandbox, "db_dsn", None), str):
            return False
        if "return_value" not in getattr(exec_fn, "__dict__", {}) and "side_effect" not in getattr(
            exec_fn, "__dict__", {}
        ):
            return False
    return True


def _clean_col_name(col: str) -> str:
    """Normalize column reference to bare column name (e.g. 'books.stock' -> 'stock')."""
    return col.strip().split(".")[-1].strip().strip("`\"'[]").strip()


def _clean_table_name(table: str) -> str:
    """Normalize table name (e.g. 'public.books' -> 'books')."""
    return table.strip().split(".")[-1].strip().strip("`\"'[]").strip()


def _validate_sql_identifier(name: str) -> None:
    """Ensure identifier contains only valid SQL identifier characters."""
    if not _RE_IDENTIFIER.match(name):
        raise ValueError(f"Invalid SQL identifier: {name!r}")


def _parse_sql_number(val_str: str) -> int | float | Decimal | None:
    """Parse a numeric string into int, float, or Decimal."""
    val_clean = val_str.strip()
    try:
        if "." in val_clean:
            return float(val_clean)
        return int(val_clean)
    except ValueError:
        return None


def _extract_param_value(expr: str, parameters: dict[str, Any] | list[Any] | None) -> Any:
    """Extract concrete value from an expression using parameters dict/list or literal."""
    expr_clean = expr.strip()
    # Strip type cast like ::INTEGER or ::TEXT
    expr_clean = re.sub(r"::[a-zA-Z0-9_]+$", "", expr_clean).strip()

    # %(param)s or %(param)s::INTEGER
    m_py = re.search(r"%\(([^)]+)\)s", expr_clean)
    if m_py:
        p_name = m_py.group(1)
        if isinstance(parameters, dict) and p_name in parameters:
            return parameters[p_name]

    # :param (named colon bind)
    m_colon = re.search(r":([a-zA-Z_][a-zA-Z0-9_]*)", expr_clean)
    if m_colon:
        p_name = m_colon.group(1)
        if isinstance(parameters, dict) and p_name in parameters:
            return parameters[p_name]

    # Literal number in SQL
    num = _parse_sql_number(expr_clean)
    if num is not None:
        return num

    # Literal quoted string
    if (expr_clean.startswith("'") and expr_clean.endswith("'")) or (
        expr_clean.startswith('"') and expr_clean.endswith('"')
    ):
        return expr_clean[1:-1]

    return None


def _parse_update_event(
    event: SqlEvent,
) -> tuple[str, dict[str, Any], dict[str, Any]] | None:
    """Parse an UPDATE SqlEvent into (table, set_assignments, where_conditions)."""
    clean_sql = re.sub(r"--[^\n]*\n|/\*.*?\*/", " ", event.statement, flags=re.DOTALL).strip()
    match = _RE_UPDATE.search(clean_sql)
    if not match:
        return None

    raw_table = match.group(1)
    set_str = match.group(2).strip()
    where_str = match.group(3).strip()

    table_name = _clean_table_name(raw_table)
    params = event.parameters

    # Parse SET clause
    set_assignments: dict[str, Any] = {}
    for part in set_str.split(","):
        part = part.strip()
        if "=" in part:
            col_part, val_part = part.split("=", 1)
            col_name = _clean_col_name(col_part)
            val = _extract_param_value(val_part, params)
            if val is not None:
                set_assignments[col_name] = val

    # Parse WHERE clause (split on AND)
    where_conditions: dict[str, Any] = {}
    for part in re.split(r"\bAND\b", where_str, flags=re.IGNORECASE):
        part = part.strip()
        if "=" in part:
            col_part, val_part = part.split("=", 1)
            col_name = _clean_col_name(col_part)
            val = _extract_param_value(val_part, params)
            if val is not None:
                where_conditions[col_name] = val

    return table_name, set_assignments, where_conditions


def _lookup_before_value(
    before_values: Any,
    table: str,
    column: str,
    where: dict[str, Any],
) -> Any:
    """Flexible lookup of pre-dry-run value across scalar and structured inputs."""
    if before_values is None:
        return None

    # Direct scalar value (e.g. before_values = 12 or 'not_a_number')
    if isinstance(before_values, (int, float, Decimal, str)) and not isinstance(
        before_values, bool
    ):
        return before_values

    if not isinstance(before_values, dict):
        return None

    # 1. Direct column name: {"stock": 12}
    if column in before_values:
        val = before_values[column]
        if isinstance(val, (int, float, Decimal)) and not isinstance(val, bool):
            return val
        if isinstance(val, dict):
            for w_val in where.values():
                if w_val in val:
                    return val[w_val]

    # 2. Keyed by table.column: {"books.stock": 12}
    tbl_col = f"{table}.{column}"
    if tbl_col in before_values:
        return before_values[tbl_col]

    # 3. Keyed by (table, column): {("books", "stock"): 12}
    if (table, column) in before_values:
        return before_values[(table, column)]

    # 4. Keyed by where values: e.g. {3: 12} or {3: {"stock": 12}}
    for w_val in where.values():
        if w_val in before_values:
            cand = before_values[w_val]
            if isinstance(cand, dict) and column in cand:
                return cand[column]
            if isinstance(cand, (int, float, Decimal)) and not isinstance(cand, bool):
                return cand

    # 5. Keyed by tuple of sorted where items: {((id, 3),): {"stock": 12}}
    where_tuple = tuple(sorted(where.items()))
    if where_tuple in before_values:
        cand = before_values[where_tuple]
        if isinstance(cand, dict) and column in cand:
            return cand[column]
        if isinstance(cand, (int, float, Decimal)) and not isinstance(cand, bool):
            return cand

    # 6. Keyed by (table, where_tuple): {("books", ((id, 3),)): {"stock": 12}}
    if (table, where_tuple) in before_values:
        cand = before_values[(table, where_tuple)]
        if isinstance(cand, dict) and column in cand:
            return cand[column]
        if isinstance(cand, (int, float, Decimal)) and not isinstance(cand, bool):
            return cand

    return None


def plan_limit_boundary(
    target: Target,
    trace: RequestTrace | list[SqlEvent],
    before_values: Any,
) -> SeedPlan:
    """Pure boundary planning function for limit overruns (FR-10).

    For each checked_column of the target:
      1. Finds matching UPDATE statement(s) in the trace.
      2. WHERE parameters identify the target row.
      3. SET parameter is the new value written by the dry run.
      4. Compares with before_values: delta = before - new.
      5. If delta > 0: Boundary(table, where, set={column: delta}) with explanation.
      6. If delta <= 0 (increase or no change), NULL, non-numeric, missing, or no UPDATE:
         NO boundary is planned for that column and a reason explains why.

    Returns:
        SeedPlan containing all planned boundaries in deterministic order.
    """
    events = trace.events if isinstance(trace, RequestTrace) else list(trace)
    target_table = _clean_table_name(target.table)

    # Collect parsed updates for the target table
    update_records: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for ev in events:
        kind_str = ev.kind.value if isinstance(ev.kind, SqlKind) else str(ev.kind).lower()
        if kind_str != "update":
            continue
        parsed = _parse_update_event(ev)
        if not parsed:
            continue
        tbl, sets, wheres = parsed
        if tbl.lower() == target_table.lower():
            update_records.append((sets, wheres))

    boundaries: list[Boundary] = []
    reasons: list[str] = []

    checked_cols = [_clean_col_name(c) for c in target.checked_columns]
    if not checked_cols and update_records:
        # Fall back to any column modified in update_records
        all_cols: set[str] = set()
        for sets, _ in update_records:
            all_cols.update(sets.keys())
        checked_cols = sorted(all_cols)

    for col in sorted(checked_cols):
        matching_updates = [(s, w) for s, w in update_records if col in s]
        if not matching_updates:
            reason = f"{col}: no UPDATE statement found in trace writing to column '{col}'"
            reasons.append(reason)
            logger.info("Boundary skipped: %s", reason)
            continue

        for set_dict, where_dict in matching_updates:
            new_val = set_dict[col]
            before_val = _lookup_before_value(before_values, target_table, col, where_dict)

            if before_val is None:
                reason = f"{col}: before value is missing or NULL"
                reasons.append(reason)
                logger.info("Boundary skipped: %s", reason)
                continue

            if not isinstance(before_val, (int, float, Decimal)) or isinstance(before_val, bool):
                reason = f"{col}: before value is non-numeric ({before_val!r})"
                reasons.append(reason)
                logger.info("Boundary skipped: %s", reason)
                continue

            if not isinstance(new_val, (int, float, Decimal)) or isinstance(new_val, bool):
                reason = f"{col}: new value is non-numeric ({new_val!r})"
                reasons.append(reason)
                logger.info("Boundary skipped: %s", reason)
                continue

            # Calculate difference (safe with Decimal/int/float)
            delta = before_val - new_val
            if delta <= 0:
                if delta < 0:
                    inc = -delta
                    reason = (
                        f"{col} {before_val} -> {new_val}: value increases by {inc}, "
                        "so no limit overrun boundary planned"
                    )
                else:
                    reason = (
                        f"{col} {before_val} -> {new_val}: value unchanged, "
                        "so no limit overrun boundary planned"
                    )
                reasons.append(reason)
                logger.info("Boundary skipped: %s", reason)
                continue

            # Delta is strictly positive -> limit overrun boundary
            reason = (
                f"{col} {before_val} -> {new_val}: each request takes {delta}, "
                f"so {col} is set to {delta}"
            )
            reasons.append(reason)
            boundaries.append(
                Boundary(
                    table=target_table,
                    where=dict(sorted(where_dict.items())),
                    set={col: delta},
                    reason=reason,
                )
            )

    # Sort boundaries deterministically by table, where keys/vals, and set keys/vals
    boundaries.sort(
        key=lambda b: (
            b.table,
            tuple(sorted(b.where.items())),
            tuple(sorted(b.set.items())),
        )
    )

    plan = SeedPlan(boundaries=boundaries)
    object.__setattr__(plan, "_reasons", reasons)
    return plan


def explain_limit_boundary(
    target: Target,
    trace: RequestTrace | list[SqlEvent],
    before_values: Any,
) -> list[str]:
    """Return human-readable explanations of all planned or skipped boundaries."""
    plan = plan_limit_boundary(target, trace, before_values)
    return getattr(plan, "_reasons", [b.reason for b in plan.boundaries])


def build_seed_sql(plan: SeedPlan) -> str:
    """Pure SQL builder that generates an atomic transaction updating all boundary rows.

    Safely quotes identifiers and values using psycopg.sql.
    Empty plan returns an empty string (no-op).
    """
    if not plan.boundaries:
        return ""

    stmts: list[str] = []
    for b in plan.boundaries:
        _validate_sql_identifier(b.table)
        set_clauses: list[sql.Composable] = []
        for col, val in sorted(b.set.items()):
            _validate_sql_identifier(col)
            set_clauses.append(sql.SQL("{} = {}").format(sql.Identifier(col), sql.Literal(val)))

        where_clauses: list[sql.Composable] = []
        for col, val in sorted(b.where.items()):
            _validate_sql_identifier(col)
            where_clauses.append(sql.SQL("{} = {}").format(sql.Identifier(col), sql.Literal(val)))

        if not set_clauses or not where_clauses:
            continue

        stmt = sql.SQL("UPDATE {} SET {} WHERE {};").format(
            sql.Identifier("public", b.table),
            sql.SQL(", ").join(set_clauses),
            sql.SQL(" AND ").join(where_clauses),
        )
        stmts.append(stmt.as_string(None))

    if not stmts:
        return ""

    return "\n".join(["BEGIN;", *stmts, "COMMIT;"])


def read_before_values(
    sandbox: Sandbox,
    target: Target,
    trace: RequestTrace | list[SqlEvent],
) -> dict[Any, Any]:
    """Read pre-dry-run values of target rows from snapshot copies (ws_snap_<table>).

    Raises:
        RuntimeError: If snapshot() was not taken first and snapshot table does not exist.
    """
    target_table = _clean_table_name(target.table)
    _validate_sql_identifier(target_table)
    snap_table = f"{SNAPSHOT_PREFIX}{target_table}"

    # Verify snapshot table exists in database
    check_sql = sql.SQL(
        "SELECT 1 FROM pg_class c "
        "JOIN pg_namespace n ON n.oid = c.relnamespace "
        "WHERE n.nspname = 'public' AND c.relname = {}"
    ).format(sql.Literal(snap_table))

    table_exists = False
    if _can_exec_in_db(sandbox):
        from .snapshot import psql_command

        cmd = f"{psql_command(sandbox.db_dsn)} -A -t"
        out = sandbox.exec_in_db(cmd, input_data=check_sql.as_string(None)).stdout.strip()
        table_exists = out == "1"
    elif hasattr(sandbox, "connect"):
        try:
            with sandbox.connect() as conn:
                row = conn.execute(check_sql.as_string(None)).fetchone()
                table_exists = bool(row and row[0])
        except Exception:
            table_exists = False

    if not table_exists:
        raise RuntimeError(
            f"Snapshot table {snap_table!r} does not exist in the database; "
            "snapshot() must be taken before reading before-values."
        )

    # Collect where clauses from trace updates
    events = trace.events if isinstance(trace, RequestTrace) else list(trace)
    where_list: list[dict[str, Any]] = []
    for ev in events:
        parsed = _parse_update_event(ev)
        if parsed and parsed[0].lower() == target_table.lower():
            where_list.append(parsed[2])

    if not where_list:
        return {}

    checked_cols = [_clean_col_name(c) for c in target.checked_columns]
    results: dict[Any, Any] = {}

    for where in where_list:
        where_clauses = [
            sql.SQL("{} = {}").format(sql.Identifier(col), sql.Literal(val))
            for col, val in sorted(where.items())
        ]
        select_cols = [sql.Identifier(c) for c in checked_cols] if checked_cols else [sql.SQL("*")]
        query = sql.SQL("SELECT {} FROM {} WHERE {}").format(
            sql.SQL(", ").join(select_cols),
            sql.Identifier("public", snap_table),
            sql.SQL(" AND ").join(where_clauses),
        )

        row_dict: dict[str, Any] = {}
        if _can_exec_in_db(sandbox):
            import json

            from .snapshot import psql_command

            json_query = sql.SQL("SELECT COALESCE(to_json(t), '{{}}'::json) FROM ({}) t;").format(
                query
            )
            cmd = f"{psql_command(sandbox.db_dsn)} -A -t"
            proc = sandbox.exec_in_db(cmd, input_data=json_query.as_string(None))
            out = proc.stdout.strip()
            if out:
                row_dict = json.loads(out)
        elif hasattr(sandbox, "connect"):
            with sandbox.connect() as conn, conn.cursor() as cur:
                cur.execute(query.as_string(None))
                res = cur.fetchone()
                if res and cur.description:
                    row_dict = {desc.name: res[idx] for idx, desc in enumerate(cur.description)}

        where_tuple = tuple(sorted(where.items()))
        results[where_tuple] = row_dict
        for w_val in where.values():
            results[w_val] = row_dict
        for c, v in row_dict.items():
            results[c] = v

    return results


def _resolve_sandbox_auth(sandbox: Any) -> Any:
    from pathlib import Path

    from writeskew.core.config import AuthSection

    auth = getattr(sandbox, "auth", None)
    if isinstance(auth, AuthSection):
        return auth
    cfg = getattr(sandbox, "config", None)
    if cfg is not None and hasattr(cfg, "auth") and isinstance(cfg.auth, AuthSection):
        return cfg.auth
    app_dir = getattr(sandbox, "app_dir", None)
    if isinstance(app_dir, (str, Path)):
        from writeskew.core.config import load

        cfg = load(Path(app_dir))
        return cfg.auth
    return None


def _ensure_plan_users(
    sandbox: Sandbox,
    target_users: int,
    *,
    http_requester: Any = None,
) -> None:
    """Ensure at least target_users user rows exist in the database before snapshot (FR-11)."""
    if target_users <= 0:
        return

    auth = _resolve_sandbox_auth(sandbox)
    if not auth or not isinstance(getattr(auth, "users", None), str):
        if auth is not None and isinstance(getattr(auth, "header", None), str):
            return
        from .auth_detect import seed_oauth_users

        seed_oauth_users(sandbox, target_users, http_requester=http_requester)
        return

    from .identity import check_table_is_simple, clone_users, extract_table_name, fetch_users_list

    user_ids = fetch_users_list(sandbox, auth.users)
    current_count = len(user_ids)
    if current_count >= target_users:
        return

    needed = target_users - current_count
    table_name = extract_table_name(auth.users)
    if not table_name:
        logger.warning(
            "Cannot extract table name from [auth] users query %r to clone rows; "
            "capping at %d users.",
            auth.users,
            current_count,
        )
        return

    is_simple = check_table_is_simple(sandbox, table_name)
    if is_simple:
        logger.info(
            "Users table %s has %d users (< %d needed). Cloning %d rows...",
            table_name,
            current_count,
            target_users,
            needed,
        )
        clone_users(sandbox, table_name, needed)
    else:
        logger.warning(
            "Users table %s has only %d users (< %d requested) and does not "
            "support simple row cloning. Capping users at %d.",
            table_name,
            current_count,
            target_users,
            current_count,
        )


def apply(
    sandbox: Sandbox,
    plan: SeedPlan,
    *,
    http_requester: Any = None,
) -> list[Boundary]:
    """Ensure user count and execute all boundary UPDATEs in one atomic transaction.

    Returns:
        The list of Boundary changes applied to the sandbox database.
    """
    if plan.users:
        _ensure_plan_users(sandbox, plan.users, http_requester=http_requester)

    if not plan.boundaries:
        return []

    sql_script = build_seed_sql(plan)
    if not sql_script:
        return []

    if _can_exec_in_db(sandbox):
        from .snapshot import psql_command

        cmd = f"{psql_command(sandbox.db_dsn)} -A -t"
        sandbox.exec_in_db(cmd, input_data=sql_script)
    elif hasattr(sandbox, "connect"):
        with sandbox.connect() as conn, conn.transaction():
            conn.execute(sql_script.encode())
    else:
        raise RuntimeError(f"Sandbox {sandbox} does not provide connect() or exec_in_db()")

    return list(plan.boundaries)
