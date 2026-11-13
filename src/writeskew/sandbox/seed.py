"""Boundary seeding for DockerSandbox (FR-10, S1-B-04, S2-B-03).

Puts checked database rows into the pre-run state where each race class can
show cleanly and repeatably:
  - ``limit_overrun`` (S1-B-04): lowers checked columns to one request's delta
    so two concurrent requests overrun the limit (``plan_limit_boundary``).
  - ``duplicate_creation`` (S2-B-03): deletes snapshot rows matching the
    dry-run's bound ``checked_columns`` values so the value does not exist
    before a burst (``plan_duplicate_creation``). Mutating request bodies to a
    fresh value belongs to the pipeline / Lane A (``SeedPlan`` in
    ``core/models.py`` has no request-body override field); deleting the matched
    rows lets all burst copies send the exact dry-run body against an empty
    slot.
  - ``lost_update`` (S2-B-03): keeps the existing row untouched with no limit
    (``Boundary.set == {}``), records ``started at <value>`` in
    ``Boundary.reason``, and verifies row existence on ``apply()``
    (``plan_lost_update``).

Pipeline order:
    snapshot -> dry run -> restore -> seed boundary -> identities -> runs

Pure vs I/O:
    - ``plan_limit_boundary``, ``plan_duplicate_creation``, ``plan_lost_update``,
      ``planner_for``, and ``build_seed_sql`` are pure (no DB/network/disk I/O).
    - ``read_before_values(sandbox, target, trace)`` reads pre-dry-run values from ``ws_snap_*``.
    - ``apply(sandbox, plan)`` runs deletes/updates and checks lost-update rows
      in one transaction.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from psycopg import sql
from pydantic import Field

from writeskew.core.models import (
    Boundary,
    BugClass,
    RequestTrace,
    SeedPlan,
    SqlEvent,
    SqlKind,
    Target,
)

if TYPE_CHECKING:
    from writeskew.core.interfaces import Sandbox

logger = logging.getLogger(__name__)

SNAPSHOT_PREFIX = "ws_snap_"
_LOST_UPDATE_UNKNOWN = "started at <unknown>"

# Regexes for parsing UPDATE / SELECT / INSERT statement components
_RE_UPDATE = re.compile(
    r"\bUPDATE\s+([`\"'\[]?[\w.]+[`\"'\]]?)\s+\bSET\b\s+(.*?)\s+\bWHERE\b\s+(.*?)(?:$|\bRETURNING\b|\bORDER\b|\bLIMIT\b)",
    re.IGNORECASE | re.DOTALL,
)
_RE_SELECT_FROM_WHERE = re.compile(
    r"\bSELECT\b.*?\bFROM\s+([`\"'\[]?[\w.]+[`\"'\]]?)\b(?:\s+(?:AS\s+)?[a-zA-Z_]\w*)?\s+\bWHERE\b\s+(.*?)(?:$|\bGROUP\s+BY\b|\bHAVING\b|\bORDER\s+BY\b|\bLIMIT\b|\bOFFSET\b|\bFOR\b|;)",
    re.IGNORECASE | re.DOTALL,
)
_RE_INSERT_HEAD = re.compile(
    r"\bINSERT\s+INTO\s+([`\"'\[]?[\w.]+[`\"'\]]?)\s*\(",
    re.IGNORECASE | re.DOTALL,
)
_RE_VALUES_START = re.compile(r"^\s*VALUES\s*\(", re.IGNORECASE | re.DOTALL)
_RE_IDENTIFIER = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")
_RE_TYPE_CAST = re.compile(r"(?:\s*::\s*[a-zA-Z_][a-zA-Z0-9_\[\]]*)+$")
_RE_PY_PARAM = re.compile(r"^%\(([^)]+)\)s$")
_RE_COLON_PARAM = re.compile(r"^:([a-zA-Z_][a-zA-Z0-9_]*)$")
_RE_DOLLAR_PARAM = re.compile(r"^\$([1-9]\d*)$")
_RE_STRING_LITERAL = re.compile(r"^'(?:[^']|'')*'$")
_RE_IS_NULL = re.compile(r"^([`\"'\[]?[\w.]+[`\"'\]]?)\s+IS\s+NULL$", re.IGNORECASE)
_RE_LOST_UPDATE_REASON_COL = re.compile(r"\blost update:\s*[a-zA-Z_]\w*\.([a-zA-Z_]\w*)\b")


class ClassSeedPlan(SeedPlan):
    """SeedPlan subclass carrying pre-run row deletions (``duplicate_creation``)."""

    deletes: list[Boundary] = Field(default_factory=list)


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


def _validate_target_table(name: str) -> None:
    """Ensure table name is a valid identifier and never a writeskew snapshot table."""
    _validate_sql_identifier(name)
    if name.startswith(SNAPSHOT_PREFIX):
        raise ValueError(f"Refusing to seed snapshot table: {name!r}")


def _strip_sql_comments(statement: str) -> str:
    """Remove SQL line and block comments cleanly."""
    return re.sub(r"--[^\n]*\n?|/\*.*?\*/", " ", statement, flags=re.DOTALL).strip()


def _split_outside_quotes(text: str, *, split_on_and: bool = False) -> list[str]:
    """Split SQL text on commas or top-level AND keywords outside quotes/parentheses."""
    parts: list[str] = []
    buf: list[str] = []
    in_single = False
    in_double = False
    depth = 0
    i = 0
    n = len(text)

    while i < n:
        ch = text[i]
        if in_single:
            buf.append(ch)
            if ch == "'" and i + 1 < n and text[i + 1] == "'":
                buf.append(text[i + 1])
                i += 2
                continue
            if ch == "'":
                in_single = False
            i += 1
            continue
        if in_double:
            buf.append(ch)
            if ch == '"' and i + 1 < n and text[i + 1] == '"':
                buf.append(text[i + 1])
                i += 2
                continue
            if ch == '"':
                in_double = False
            i += 1
            continue

        if ch == "'":
            in_single = True
            buf.append(ch)
            i += 1
        elif ch == '"':
            in_double = True
            buf.append(ch)
            i += 1
        elif ch == "(":
            depth += 1
            buf.append(ch)
            i += 1
        elif ch == ")":
            depth = max(0, depth - 1)
            buf.append(ch)
            i += 1
        elif depth == 0 and not split_on_and and ch == ",":
            parts.append("".join(buf).strip())
            buf = []
            i += 1
        elif (
            depth == 0
            and split_on_and
            and i + 3 <= n
            and text[i : i + 3].upper() == "AND"
            and (i == 0 or not (text[i - 1].isalnum() or text[i - 1] == "_"))
            and (i + 3 == n or not (text[i + 3].isalnum() or text[i + 3] == "_"))
        ):
            parts.append("".join(buf).strip())
            buf = []
            i += 3
        else:
            buf.append(ch)
            i += 1

    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


def _has_top_level_or(where_str: str) -> bool:
    """Return True if WHERE contains an unquoted top-level OR operator."""
    in_single = False
    in_double = False
    depth = 0
    i = 0
    n = len(where_str)

    while i < n:
        ch = where_str[i]
        if in_single:
            if ch == "'" and i + 1 < n and where_str[i + 1] == "'":
                i += 2
                continue
            if ch == "'":
                in_single = False
            i += 1
            continue
        if in_double:
            if ch == '"' and i + 1 < n and where_str[i + 1] == '"':
                i += 2
                continue
            if ch == '"':
                in_double = False
            i += 1
            continue

        if ch == "'":
            in_single = True
        elif ch == '"':
            in_double = True
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        elif (
            depth == 0
            and i + 2 <= n
            and where_str[i : i + 2].upper() == "OR"
            and (i == 0 or not (where_str[i - 1].isalnum() or where_str[i - 1] == "_"))
            and (i + 2 == n or not (where_str[i + 2].isalnum() or where_str[i + 2] == "_"))
        ):
            return True
        i += 1

    return False


def _strip_outer_parens(expr: str) -> str:
    """Remove matching outer parentheses wrapping an entire expression."""
    s = expr.strip()
    while len(s) >= 2 and s[0] == "(" and s[-1] == ")":
        depth = 0
        balanced = True
        in_single = False
        for idx, ch in enumerate(s):
            if ch == "'":
                in_single = not in_single
            elif not in_single:
                if ch == "(":
                    depth += 1
                elif ch == ")":
                    depth -= 1
                    if depth == 0 and idx < len(s) - 1:
                        balanced = False
                        break
        if balanced and depth == 0:
            s = s[1:-1].strip()
        else:
            break
    return s


def _parse_sql_number(val_str: str) -> int | float | Decimal | None:
    """Parse a numeric string into int, float, or Decimal."""
    val_clean = val_str.strip()
    try:
        if "." in val_clean:
            return float(val_clean)
        return int(val_clean)
    except ValueError:
        return None


def _extract_direct_value(
    expr: str,
    parameters: dict[str, Any] | list[Any] | tuple[Any, ...] | None,
    pos_idx: list[int] | None = None,
) -> tuple[bool, Any]:
    """Check if RHS is a direct bind parameter or scalar literal and return (is_direct, value).

    Rejects compound expressions such as ``balance + %(amount)s`` so atomic updates
    are never misread as direct bound writes.
    """
    expr_clean = _RE_TYPE_CAST.sub("", expr.strip()).strip()

    m_py = _RE_PY_PARAM.match(expr_clean)
    if m_py:
        p_name = m_py.group(1)
        if isinstance(parameters, dict) and p_name in parameters:
            return True, parameters[p_name]
        return True, None

    m_colon = _RE_COLON_PARAM.match(expr_clean)
    if m_colon:
        p_name = m_colon.group(1)
        if isinstance(parameters, dict) and p_name in parameters:
            return True, parameters[p_name]
        return True, None

    m_dollar = _RE_DOLLAR_PARAM.match(expr_clean)
    if m_dollar:
        idx = int(m_dollar.group(1)) - 1
        if isinstance(parameters, (list, tuple)) and 0 <= idx < len(parameters):
            return True, parameters[idx]
        return True, None

    if expr_clean in ("%s", "?"):
        if isinstance(parameters, (list, tuple)) and pos_idx is not None:
            idx = pos_idx[0]
            pos_idx[0] += 1
            if 0 <= idx < len(parameters):
                return True, parameters[idx]
        return True, None

    if expr_clean.upper() == "NULL":
        return True, None

    num = _parse_sql_number(expr_clean)
    if num is not None:
        return True, num

    if _RE_STRING_LITERAL.match(expr_clean):
        return True, expr_clean[1:-1].replace("''", "'")

    return False, None


def _extract_param_value(expr: str, parameters: dict[str, Any] | list[Any] | None) -> Any:
    """Extract concrete value from a direct bind expression or scalar literal."""
    is_direct, value = _extract_direct_value(expr, parameters)
    return value if is_direct else None


def _split_simple_equality(conjunct: str) -> tuple[str, str] | None:
    """Split ``col = rhs`` on plain ``=`` outside quotes, rejecting ``!=``, ``<=``, ``>=``."""
    in_single = False
    in_double = False
    depth = 0
    for i, ch in enumerate(conjunct):
        if in_single:
            if ch == "'" and i + 1 < len(conjunct) and conjunct[i + 1] == "'":
                continue
            if ch == "'":
                in_single = False
            continue
        if in_double:
            if ch == '"':
                in_double = False
            continue
        if ch == "'":
            in_single = True
        elif ch == '"':
            in_double = True
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        elif ch == "=" and depth == 0:
            prev_ch = conjunct[i - 1] if i > 0 else ""
            next_ch = conjunct[i + 1] if i + 1 < len(conjunct) else ""
            if prev_ch in ("!", "<", ">", "=") or next_ch == "=":
                return None
            return conjunct[:i].strip(), conjunct[i + 1 :].strip()
    return None


def _col_belongs_to_table(raw_col: str, target_table: str) -> tuple[bool, str]:
    """Return (belongs_to_target, bare_column_name) checking optional table qualifier."""
    cleaned = raw_col.strip().strip("`\"'[]")
    if "." in cleaned:
        prefix, _, col = cleaned.rpartition(".")
        tbl = _clean_table_name(prefix)
        col_clean = _clean_col_name(col)
        return tbl.lower() == target_table.lower(), col_clean
    return True, _clean_col_name(cleaned)


def _extract_where_eq_values(
    where_str: str,
    target_table: str,
    parameters: dict[str, Any] | list[Any] | tuple[Any, ...] | None,
    *,
    pos_idx: list[int] | None = None,
    include_nulls: bool = False,
) -> dict[str, Any] | None:
    """Extract WHERE equality bindings for ``target_table``, or None if unsafe OR."""
    if _has_top_level_or(where_str):
        return None

    conditions: dict[str, Any] = {}
    for raw_part in _split_outside_quotes(where_str, split_on_and=True):
        part = _strip_outer_parens(raw_part)
        if not part:
            continue
        m_null = _RE_IS_NULL.match(part)
        if m_null:
            belongs, col_name = _col_belongs_to_table(m_null.group(1), target_table)
            if belongs and include_nulls and _RE_IDENTIFIER.match(col_name):
                conditions[col_name] = None
            continue

        split_eq = _split_simple_equality(part)
        if not split_eq:
            continue
        col_part, val_part = split_eq
        belongs, col_name = _col_belongs_to_table(col_part, target_table)
        if not belongs or not _RE_IDENTIFIER.match(col_name):
            continue
        is_direct, val = _extract_direct_value(val_part, parameters, pos_idx=pos_idx)
        if not is_direct:
            continue
        if val is not None or include_nulls:
            conditions[col_name] = val

    return conditions


def _parse_update_event_detailed(
    event: SqlEvent,
) -> tuple[str, dict[str, Any], set[str], dict[str, Any]] | None:
    """Parse an UPDATE into (table, direct_sets, atomic_or_expr_cols, where_conditions)."""
    clean_sql = _strip_sql_comments(event.statement)
    match = _RE_UPDATE.search(clean_sql)
    if not match:
        return None

    table_name = _clean_table_name(match.group(1))
    set_str = match.group(2).strip()
    where_str = match.group(3).strip()
    params = event.parameters
    pos_idx = [0]

    direct_sets: dict[str, Any] = {}
    expr_cols: set[str] = set()
    for raw_part in _split_outside_quotes(set_str, split_on_and=False):
        if "=" not in raw_part:
            continue
        col_part, val_part = raw_part.split("=", 1)
        col_name = _clean_col_name(col_part)
        if not _RE_IDENTIFIER.match(col_name):
            continue
        is_direct, val = _extract_direct_value(val_part, params, pos_idx=pos_idx)
        if is_direct and val is not None:
            direct_sets[col_name] = val
        elif not is_direct:
            expr_cols.add(col_name)

    where_conditions = _extract_where_eq_values(
        where_str, table_name, params, pos_idx=pos_idx, include_nulls=False
    )
    if where_conditions is None:
        where_conditions = {}

    return table_name, direct_sets, expr_cols, where_conditions


def _parse_update_event(
    event: SqlEvent,
) -> tuple[str, dict[str, Any], dict[str, Any]] | None:
    """Parse an UPDATE SqlEvent into (table, set_assignments, where_conditions)."""
    detailed = _parse_update_event_detailed(event)
    if detailed is None:
        return None
    table_name, direct_sets, _, where_conditions = detailed
    return table_name, direct_sets, where_conditions


def _parse_select_where(event: SqlEvent, target_table: str) -> dict[str, Any] | None:
    """Parse WHERE equalities for ``target_table`` from a SELECT SqlEvent."""
    clean_sql = _strip_sql_comments(event.statement)
    match = _RE_SELECT_FROM_WHERE.search(clean_sql)
    if not match:
        return None

    from_table = _clean_table_name(match.group(1))
    event_tables = {t.lower() for t in event.tables}
    if from_table.lower() != target_table.lower() and target_table.lower() not in event_tables:
        return None

    where_str = match.group(2).strip()
    return _extract_where_eq_values(
        where_str,
        target_table,
        event.parameters,
        pos_idx=[0],
        include_nulls=True,
    )


def _extract_paren_content(text: str, open_idx: int) -> tuple[str, int] | None:
    """Extract balanced parenthesized substring given index just after '('."""
    depth = 1
    in_single = False
    in_double = False
    i = open_idx
    n = len(text)
    while i < n:
        ch = text[i]
        if in_single:
            if ch == "'" and i + 1 < n and text[i + 1] == "'":
                i += 2
                continue
            if ch == "'":
                in_single = False
        elif in_double:
            if ch == '"':
                in_double = False
        elif ch == "'":
            in_single = True
        elif ch == '"':
            in_double = True
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return text[open_idx:i], i + 1
        i += 1
    return None


def _parse_insert_values(event: SqlEvent, target_table: str) -> dict[str, Any] | None:
    """Parse column->value bindings from an INSERT INTO ``target_table`` SqlEvent."""
    clean_sql = _strip_sql_comments(event.statement)
    head = _RE_INSERT_HEAD.search(clean_sql)
    if not head:
        return None

    tbl = _clean_table_name(head.group(1))
    if tbl.lower() != target_table.lower():
        return None

    cols_extracted = _extract_paren_content(clean_sql, head.end())
    if cols_extracted is None:
        return None
    cols_body, after_cols = cols_extracted

    vals_head = _RE_VALUES_START.match(clean_sql[after_cols:])
    if not vals_head:
        return None
    vals_extracted = _extract_paren_content(clean_sql, after_cols + vals_head.end())
    if vals_extracted is None:
        return None
    vals_body, _ = vals_extracted

    cols = [_clean_col_name(c) for c in _split_outside_quotes(cols_body)]
    vals = _split_outside_quotes(vals_body)
    if len(cols) != len(vals):
        return None

    pos_idx = [0]
    parsed: dict[str, Any] = {}
    for col, expr in zip(cols, vals, strict=True):
        if not _RE_IDENTIFIER.match(col):
            continue
        is_direct, val = _extract_direct_value(expr, event.parameters, pos_idx=pos_idx)
        if is_direct:
            parsed[col] = val
    return parsed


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

    # 2b. Keyed by table.column@pk or column@pk (S2-A-03 format)
    for w_val in where.values():
        tbl_col_pk = f"{table}.{column}@{w_val}"
        if tbl_col_pk in before_values:
            return before_values[tbl_col_pk]
        col_pk = f"{column}@{w_val}"
        if col_pk in before_values:
            return before_values[col_pk]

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

    # 5. Keyed by tuple of sorted where items: {(('id', 3),): {'stock': 12}}
    where_tuple = tuple(sorted(where.items()))
    if where_tuple in before_values:
        cand = before_values[where_tuple]
        if isinstance(cand, dict) and column in cand:
            return cand[column]
        if isinstance(cand, (int, float, Decimal)) and not isinstance(cand, bool):
            return cand

    # 6. Keyed by (table, where_tuple): {("books", (('id', 3),)): {'stock': 12}}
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
    before_values: Any = None,
) -> SeedPlan:
    """Pure boundary planning function for limit overruns (FR-10, S1-B-04).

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


def plan_duplicate_creation(
    target: Target,
    trace: RequestTrace | list[SqlEvent],
    before_values: Any = None,
) -> ClassSeedPlan:
    """Pure boundary planning function for duplicate creation (FR-10, S2-B-03).

    Finds the dry-run SELECT on ``target.table`` whose WHERE filters bind every
    column in ``target.checked_columns`` (and confirms against any INSERT on the
    same table when present). Plans deleting those matching rows from the
    snapshot before a burst so all copies see an absent key.

    Refuses to emit a partial or bare DELETE when ``checked_columns`` is empty,
    any checked column is missing/NULL/OR-gated, or INSERT values disagree.
    """
    del before_values  # Unused for deletion planning; kept for uniform planner signature
    events = trace.events if isinstance(trace, RequestTrace) else list(trace)
    target_table = _clean_table_name(target.table)
    reasons: list[str] = []

    if not _RE_IDENTIFIER.match(target_table) or target_table.startswith(SNAPSHOT_PREFIX):
        reason = f"duplicate_creation: invalid or protected target table {target.table!r}"
        reasons.append(reason)
        plan = ClassSeedPlan(boundaries=[], deletes=[])
        object.__setattr__(plan, "_reasons", reasons)
        return plan

    checked_cols = sorted(
        {_clean_col_name(c) for c in target.checked_columns if _clean_col_name(c)}
    )
    if not checked_cols:
        reason = "duplicate_creation: checked_columns is empty; refusing bare DELETE without WHERE"
        reasons.append(reason)
        plan = ClassSeedPlan(boundaries=[], deletes=[])
        object.__setattr__(plan, "_reasons", reasons)
        return plan

    bad_cols = [c for c in checked_cols if not _RE_IDENTIFIER.match(c)]
    if bad_cols:
        reason = f"duplicate_creation: invalid checked column name(s) {bad_cols!r}"
        reasons.append(reason)
        plan = ClassSeedPlan(boundaries=[], deletes=[])
        object.__setattr__(plan, "_reasons", reasons)
        return plan

    insert_records: list[dict[str, Any]] = []
    for ev in events:
        kind_str = ev.kind.value if isinstance(ev.kind, SqlKind) else str(ev.kind).lower()
        if kind_str == "insert":
            ins = _parse_insert_values(ev, target_table)
            if ins is not None:
                insert_records.append(ins)

    planned_deletes: list[Boundary] = []
    seen_wheres: set[tuple[tuple[str, Any], ...]] = set()
    skip_notes: list[str] = []

    for ev in events:
        kind_str = ev.kind.value if isinstance(ev.kind, SqlKind) else str(ev.kind).lower()
        if kind_str != "select":
            continue

        where_map = _parse_select_where(ev, target_table)
        if where_map is None:
            continue

        missing_cols = [c for c in checked_cols if c not in where_map]
        if missing_cols:
            skip_notes.append(
                f"duplicate_creation: SELECT on {target_table} missing checked column(s) "
                f"{missing_cols!r}"
            )
            continue

        null_cols = [c for c in checked_cols if where_map[c] is None]
        if null_cols:
            skip_notes.append(
                f"duplicate_creation: checked column(s) {null_cols!r} bound to NULL; "
                "refusing DELETE"
            )
            continue

        bound_where = {c: where_map[c] for c in checked_cols}

        # Confirm against INSERT parameters when present
        mismatch = False
        for ins in insert_records:
            for c in checked_cols:
                if c in ins and ins[c] is not None and ins[c] != bound_where[c]:
                    skip_notes.append(
                        f"duplicate_creation: SELECT {c}={bound_where[c]!r} disagrees with "
                        f"INSERT {c}={ins[c]!r}; refusing DELETE"
                    )
                    mismatch = True
                    break
            if mismatch:
                break
        if mismatch:
            continue

        where_key = tuple(sorted(bound_where.items()))
        if where_key in seen_wheres:
            continue
        seen_wheres.add(where_key)

        where_desc = ", ".join(f"{k}={v!r}" for k, v in where_key)
        reason = f"duplicate creation: delete rows in {target_table} where {where_desc}"
        reasons.append(reason)
        planned_deletes.append(
            Boundary(
                table=target_table,
                where=dict(where_key),
                set={},
                reason=reason,
            )
        )

    if not planned_deletes:
        if skip_notes:
            reasons.extend(skip_notes)
        else:
            reasons.append(
                f"duplicate_creation: no SELECT on {target_table} binding checked columns "
                f"{checked_cols!r}"
            )

    planned_deletes.sort(key=lambda b: (b.table, tuple(sorted(b.where.items()))))
    plan = ClassSeedPlan(boundaries=[], deletes=planned_deletes)
    object.__setattr__(plan, "_reasons", reasons)
    return plan


def plan_lost_update(
    target: Target,
    trace: RequestTrace | list[SqlEvent],
    before_values: Any = None,
) -> SeedPlan:
    """Pure boundary planning function for lost updates (FR-10, S2-B-03).

    Finds the read-modify-write UPDATE on ``target.table`` (a direct parameter write
    rather than an atomic ``col = col + :x`` expression), keeps the starting value
    unchanged (``Boundary.set == {}``), and records ``started at <value>`` in
    ``Boundary.reason`` when supplied (or leaves ``started at <unknown>`` for
    ``apply()`` to fill from the live database row).
    """
    events = trace.events if isinstance(trace, RequestTrace) else list(trace)
    target_table = _clean_table_name(target.table)
    reasons: list[str] = []

    if not _RE_IDENTIFIER.match(target_table) or target_table.startswith(SNAPSHOT_PREFIX):
        reason = f"lost_update: invalid or protected target table {target.table!r}"
        reasons.append(reason)
        plan = SeedPlan(boundaries=[])
        object.__setattr__(plan, "_reasons", reasons)
        return plan

    update_records: list[tuple[dict[str, Any], set[str], dict[str, Any]]] = []
    for ev in events:
        kind_str = ev.kind.value if isinstance(ev.kind, SqlKind) else str(ev.kind).lower()
        if kind_str != "update":
            continue
        detailed = _parse_update_event_detailed(ev)
        if not detailed:
            continue
        tbl, direct_sets, expr_cols, wheres = detailed
        if tbl.lower() == target_table.lower():
            update_records.append((direct_sets, expr_cols, wheres))

    checked_cols = [_clean_col_name(c) for c in target.checked_columns if _clean_col_name(c)]
    if not checked_cols and update_records:
        all_cols: set[str] = set()
        for sets, _, _ in update_records:
            all_cols.update(sets.keys())
        checked_cols = sorted(all_cols)

    if not checked_cols:
        has_atomic = any(bool(expr_cols) for _, expr_cols, _ in update_records)
        reason = (
            f"lost_update: atomic expression UPDATE on {target_table}; "
            "no read-modify-write boundary"
            if has_atomic
            else f"lost_update: no UPDATE statement found on {target_table}"
        )
        reasons.append(reason)
        plan = SeedPlan(boundaries=[])
        object.__setattr__(plan, "_reasons", reasons)
        return plan

    boundaries: list[Boundary] = []
    seen_keys: set[tuple[str, tuple[tuple[str, Any], ...], str]] = set()

    for col in sorted(set(checked_cols)):
        if not _RE_IDENTIFIER.match(col):
            reasons.append(f"lost_update: invalid checked column {col!r}")
            continue

        direct_matches = [(s, w) for s, _, w in update_records if col in s and w]
        if not direct_matches:
            is_atomic = any(col in exprs for _, exprs, _ in update_records)
            if is_atomic:
                reason = (
                    f"{col}: atomic update in trace (not a read-modify-write lost update); "
                    "no boundary planned"
                )
            else:
                reason = f"{col}: no read-modify-write UPDATE found in trace writing '{col}'"
            reasons.append(reason)
            logger.info("Lost-update boundary skipped: %s", reason)
            continue

        for _set_dict, where_dict in direct_matches:
            where_tuple = tuple(sorted(where_dict.items()))
            dedup_key = (target_table, where_tuple, col)
            if dedup_key in seen_keys:
                continue
            seen_keys.add(dedup_key)

            before_val = _lookup_before_value(before_values, target_table, col, where_dict)
            if (
                before_val is not None
                and isinstance(before_val, (int, float, Decimal))
                and not isinstance(before_val, bool)
            ):
                start_phrase = f"started at {before_val}"
            else:
                start_phrase = _LOST_UPDATE_UNKNOWN

            where_desc = ", ".join(f"{k}={v!r}" for k, v in where_tuple)
            reason = f"lost update: {target_table}.{col} for {where_desc} {start_phrase}; no limit"
            reasons.append(reason)
            boundaries.append(
                Boundary(
                    table=target_table,
                    where=dict(where_tuple),
                    set={},
                    reason=reason,
                )
            )

    boundaries.sort(
        key=lambda b: (
            b.table,
            tuple(sorted(b.where.items())),
            b.reason,
        )
    )
    plan = SeedPlan(boundaries=boundaries)
    object.__setattr__(plan, "_reasons", reasons)
    return plan


def planner_for(
    likely_class: BugClass | str,
) -> Callable[[Target, RequestTrace | list[SqlEvent], Any], SeedPlan]:
    """Return the pure boundary planner function for ``likely_class``."""
    try:
        bug_cls = likely_class if isinstance(likely_class, BugClass) else BugClass(likely_class)
    except ValueError:
        raise ValueError(f"Unsupported bug class for boundary planning: {likely_class!r}") from None

    planners: dict[BugClass, Callable[[Target, RequestTrace | list[SqlEvent], Any], SeedPlan]] = {
        BugClass.LIMIT_OVERRUN: plan_limit_boundary,
        BugClass.DUPLICATE_CREATION: plan_duplicate_creation,
        BugClass.LOST_UPDATE: plan_lost_update,
    }
    if bug_cls not in planners:
        raise ValueError(f"No boundary planner implemented for bug class {bug_cls.value!r}")
    return planners[bug_cls]


def explain_limit_boundary(
    target: Target,
    trace: RequestTrace | list[SqlEvent],
    before_values: Any = None,
) -> list[str]:
    """Return human-readable explanations of all planned or skipped boundaries."""
    plan = plan_limit_boundary(target, trace, before_values)
    return getattr(plan, "_reasons", [b.reason for b in plan.boundaries])


def _build_seed_statements(plan: SeedPlan) -> list[str]:
    """Build validated individual SQL statements (DELETEs then UPDATEs) for a SeedPlan."""
    stmts: list[str] = []

    deletes = getattr(plan, "deletes", []) or []
    for d in deletes:
        _validate_target_table(d.table)
        if not d.where:
            raise ValueError(f"Refusing bare DELETE without WHERE on {d.table!r}")
        where_clauses: list[sql.Composable] = []
        for col, val in sorted(d.where.items()):
            _validate_sql_identifier(col)
            if val is None:
                raise ValueError(f"Refusing DELETE with NULL filter on {d.table}.{col}")
            where_clauses.append(sql.SQL("{} = {}").format(sql.Identifier(col), sql.Literal(val)))
        stmt = sql.SQL("DELETE FROM {} WHERE {};").format(
            sql.Identifier("public", d.table),
            sql.SQL(" AND ").join(where_clauses),
        )
        stmts.append(stmt.as_string(None))

    for b in plan.boundaries:
        _validate_target_table(b.table)
        set_clauses: list[sql.Composable] = []
        for col, val in sorted(b.set.items()):
            _validate_sql_identifier(col)
            set_clauses.append(sql.SQL("{} = {}").format(sql.Identifier(col), sql.Literal(val)))

        where_clauses_u: list[sql.Composable] = []
        for col, val in sorted(b.where.items()):
            _validate_sql_identifier(col)
            where_clauses_u.append(sql.SQL("{} = {}").format(sql.Identifier(col), sql.Literal(val)))

        if not set_clauses or not where_clauses_u:
            continue

        stmt = sql.SQL("UPDATE {} SET {} WHERE {};").format(
            sql.Identifier("public", b.table),
            sql.SQL(", ").join(set_clauses),
            sql.SQL(" AND ").join(where_clauses_u),
        )
        stmts.append(stmt.as_string(None))

    return stmts


def build_seed_sql(plan: SeedPlan) -> str:
    """Pure SQL builder generating an atomic transaction of boundary DELETEs and UPDATEs.

    Safely quotes identifiers and values using psycopg.sql.
    Empty plan returns an empty string (no-op).
    """
    stmts = _build_seed_statements(plan)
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


def _lost_update_select_sql(boundary: Boundary) -> str:
    """Build a SELECT * query checking existence of a lost-update boundary row."""
    _validate_target_table(boundary.table)
    where_clauses: list[sql.Composable] = []
    for col, val in sorted(boundary.where.items()):
        _validate_sql_identifier(col)
        where_clauses.append(sql.SQL("{} = {}").format(sql.Identifier(col), sql.Literal(val)))
    if not where_clauses:
        raise ValueError(f"Lost-update check boundary missing WHERE on {boundary.table!r}")
    return (
        sql.SQL("SELECT * FROM {} WHERE {} LIMIT 1")
        .format(sql.Identifier("public", boundary.table), sql.SQL(" AND ").join(where_clauses))
        .as_string(None)
    )


def _update_lost_update_reason_from_row(boundary: Boundary, row_dict: dict[str, Any]) -> None:
    """Populate 'started at <unknown>' in ``boundary.reason`` using ``row_dict``."""
    if _LOST_UPDATE_UNKNOWN not in boundary.reason:
        return
    m_col = _RE_LOST_UPDATE_REASON_COL.search(boundary.reason)
    col = m_col.group(1) if m_col else None
    if col and col in row_dict:
        val = row_dict[col]
        boundary.reason = boundary.reason.replace(_LOST_UPDATE_UNKNOWN, f"started at {val}")
    elif len(row_dict) == 1:
        val = next(iter(row_dict.values()))
        boundary.reason = boundary.reason.replace(_LOST_UPDATE_UNKNOWN, f"started at {val}")


def _row_to_dict(row: Any, description: Any) -> dict[str, Any]:
    """Normalize a cursor row + description into a column dict."""
    if isinstance(row, dict):
        return row
    if description:
        out: dict[str, Any] = {}
        for idx, desc in enumerate(description):
            name = getattr(desc, "name", None) or desc[0]
            out[name] = row[idx]
        return out
    return {}


def apply(
    sandbox: Sandbox,
    plan: SeedPlan,
    *,
    http_requester: Any = None,
) -> list[Boundary]:
    """Ensure user count and apply boundary DELETEs, UPDATEs, and row checks atomically.

    Returns:
        List of Boundary entries applied or verified in the sandbox database.
    """
    if plan.users:
        _ensure_plan_users(sandbox, plan.users, http_requester=http_requester)

    deletes = list(getattr(plan, "deletes", []) or [])
    if not plan.boundaries and not deletes:
        return []

    stmts = _build_seed_statements(plan)
    checks = [b for b in plan.boundaries if not b.set]
    for b in plan.boundaries:
        _validate_target_table(b.table)
        if not b.set and not b.where:
            raise ValueError(f"Lost-update boundary on {b.table!r} has empty WHERE")

    if not stmts and not checks:
        return []

    sql_script = "\n".join(["BEGIN;", *stmts, "COMMIT;"]) if stmts else ""

    if _can_exec_in_db(sandbox):
        from .snapshot import psql_command

        cmd = f"{psql_command(sandbox.db_dsn)} -A -t"
        if sql_script:
            sandbox.exec_in_db(cmd, input_data=sql_script)

        for b in checks:
            inner_sql = _lost_update_select_sql(b)
            json_sql = f"SELECT COALESCE(to_json(t)::text, '') FROM ({inner_sql}) t;"
            proc = sandbox.exec_in_db(cmd, input_data=json_sql)
            out = proc.stdout.strip()
            if not out:
                raise RuntimeError(
                    f"Lost-update target row does not exist in public.{b.table} for {b.where!r}"
                )
            row_dict = json.loads(out)
            _update_lost_update_reason_from_row(b, row_dict)

    elif hasattr(sandbox, "connect"):
        with sandbox.connect() as conn, conn.transaction():
            for stmt in stmts:
                conn.execute(stmt)
            for b in checks:
                cur = conn.execute(_lost_update_select_sql(b))
                row = cur.fetchone()
                if row is None:
                    raise RuntimeError(
                        f"Lost-update target row does not exist in public.{b.table} for {b.where!r}"
                    )
                row_dict = _row_to_dict(row, getattr(cur, "description", None))
                _update_lost_update_reason_from_row(b, row_dict)
    else:
        raise RuntimeError(f"Sandbox {sandbox} does not provide connect() or exec_in_db()")

    return [*plan.boundaries, *(d for d in deletes if d not in plan.boundaries)]
