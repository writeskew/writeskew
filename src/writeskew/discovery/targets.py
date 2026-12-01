"""Identify read-then-write race condition targets from dry-run traces (Lane A, FR-4)."""

from __future__ import annotations

import contextlib
import re
from collections.abc import Iterable
from typing import Any

from writeskew.core.models import (
    BugClass,
    CallSite,
    RequestTrace,
    Route,
    SqlEvent,
    SqlKind,
    Target,
)
from writeskew.discovery.catalog import Catalog

_RE_FOR_UPDATE = re.compile(
    r"\bFOR\s+(?:UPDATE|NO\s+KEY\s+UPDATE|SHARE|KEY\s+SHARE)\b", re.IGNORECASE
)
_RE_EXCLUSIVE_FOR_UPDATE = re.compile(r"\bFOR\s+(?:UPDATE|NO\s+KEY\s+UPDATE)\b", re.IGNORECASE)
_RE_SET_CLAUSE = re.compile(
    r"\bSET\s+(.*?)(?:\s+WHERE\b|\s+RETURNING\b|$)", re.IGNORECASE | re.DOTALL
)
_RE_WHERE_CLAUSE = re.compile(
    r"\bWHERE\b(.*?)(?:\b(?:GROUP\s+BY|HAVING|ORDER\s+BY|LIMIT|OFFSET|FOR)\b|$)",
    re.IGNORECASE | re.DOTALL,
)
_RE_ON_CONFLICT = re.compile(r"\bON\s+CONFLICT\b", re.IGNORECASE)
_RE_SERIALIZABLE = re.compile(
    r"\b(?:ISOLATION\s+LEVEL\s+SERIALIZABLE|SET\s+TRANSACTION\s+ISOLATION\s+LEVEL\s+SERIALIZABLE)\b",
    re.IGNORECASE,
)
_RE_ADVISORY_LOCK = re.compile(r"\bpg_(?:try_)?advisory_(?:xact_)?lock\b", re.IGNORECASE)
_RE_SKIP_LOCKED = re.compile(r"\bSKIP\s+LOCKED\b", re.IGNORECASE)
_RE_EQUALITY = re.compile(
    r"(?:([a-zA-Z_]\w*)\.)?([a-zA-Z_]\w*)\s*=\s*"
    r"(:[a-zA-Z_]\w*|%\([a-zA-Z_]\w*\)s|\$\d+|\d+(?:\.\d+)?|'[^']*'|\"[^\"]*\"|\btrue\b|\bfalse\b)",
    re.IGNORECASE,
)
_RE_SELECT_LIST = re.compile(r"^\s*SELECT\s+(.*?)\s+\bFROM\b", re.IGNORECASE | re.DOTALL)
_SQL_KEYWORDS = frozenset(
    {
        "not",
        "and",
        "or",
        "is",
        "null",
        "true",
        "false",
        "in",
        "like",
        "ilike",
        "between",
        "case",
        "when",
        "then",
        "else",
        "end",
        "exists",
    }
)


def _extract_select_columns(statement: str, table: str) -> set[str]:
    """Extract column names returned by a SELECT query for a specific table."""
    match = _RE_SELECT_LIST.search(statement)
    if not match:
        return set()

    select_items = match.group(1).split(",")
    cols: set[str] = set()
    for item in select_items:
        expr = item.split(" AS ", 1)[0].split(" as ", 1)[0].strip()
        if "." in expr:
            tbl_prefix, col_name = expr.split(".", 1)
            tbl_clean = tbl_prefix.strip("`\"'[]").lower()
            if tbl_clean == table.lower():
                cols.add(col_name.strip("`\"'[]"))
        else:
            col_clean = expr.strip("`\"'[]")
            if col_clean and not col_clean.startswith("*"):
                cols.add(col_clean)

    return cols


def _parse_set_clause(statement: str) -> list[tuple[str, str]]:
    """Parse column assignments from the SET clause of an UPDATE statement.

    Returns a list of (column_name, rhs_expression) pairs.
    """
    match = _RE_SET_CLAUSE.search(statement)
    if not match:
        return []

    set_body = match.group(1).strip()
    assignments: list[tuple[str, str]] = []
    raw_assignments = set_body.split(",")
    for assign in raw_assignments:
        if "=" in assign:
            left, _, right = assign.partition("=")
            col_name = left.strip().split(".")[-1].strip("`\"'[]")
            assignments.append((col_name, right.strip()))

    return assignments


def _is_atomic_assignment(col_name: str, rhs: str) -> bool:
    """Check if the RHS expression represents an atomic update (e.g. col = col - :x)."""
    pattern = rf"\b{re.escape(col_name)}\s*[-+*/]"
    return bool(re.search(pattern, rhs, re.IGNORECASE))


def _is_conditional_update(statement: str, columns: Iterable[str]) -> bool:
    """Check if the UPDATE statement has a condition on any of the columns (e.g. WHERE c >= :x)."""
    match = _RE_WHERE_CLAUSE.search(statement)
    if not match:
        return False
    where_body = match.group(1)
    for col in columns:
        col_clean = col.split(".")[-1].strip("`\"'[]")
        # Matches col >= ..., col > ..., col <= ..., col < ... or reversed operand order
        pattern = (
            rf"(?:\b{re.escape(col_clean)}\s*(?:>=|>|<=|<)|"
            rf"(?:>=|>|<=|<)\s*{re.escape(col_clean)}\b)"
        )
        if re.search(pattern, where_body, re.IGNORECASE):
            return True
    return False


def _extract_where_columns(statement: str, table: str) -> set[str]:
    """Extract column names filtered on in the WHERE clause of a statement for a specific table."""
    match = _RE_WHERE_CLAUSE.search(statement)
    if not match:
        return set()
    clause = match.group(1)
    cols: set[str] = set()
    pattern = re.compile(
        r"(?:([a-zA-Z_]\w*)\.)?([a-zA-Z_]\w*)\s*(?:=|!=|<>|\bIS\b|\bIN\b|\bLIKE\b|\bILIKE\b|\bBETWEEN\b|<|>|<=|>=)",
        re.IGNORECASE,
    )
    for m in pattern.finditer(clause):
        tbl_prefix, col = m.group(1), m.group(2)
        if tbl_prefix:
            if tbl_prefix.lower() == table.lower():
                cols.add(col.lower())
        else:
            if col.lower() not in _SQL_KEYWORDS:
                cols.add(col.lower())
    return cols


def _extract_equality_filters(
    statement: str,
    table: str,
    parameters: dict[str, Any] | list[Any] | None = None,
) -> dict[str, Any]:
    """Extract column equality values from the WHERE clause of a statement for a table."""
    match = _RE_WHERE_CLAUSE.search(statement)
    if not match:
        return {}

    clause = match.group(1)
    # Bail out if clause contains OR or NOT, as boolean logic can invalidate disjointness
    if re.search(r"\b(?:OR|NOT)\b", clause, re.IGNORECASE):
        return {}

    filters: dict[str, Any] = {}

    for m in _RE_EQUALITY.finditer(clause):
        tbl_prefix, col, rhs = m.group(1), m.group(2).lower(), m.group(3).strip()
        if tbl_prefix:
            if tbl_prefix.lower() != table.lower():
                continue
        elif col in _SQL_KEYWORDS:
            continue

        val: Any = None
        if rhs.startswith(":"):
            param_key = rhs[1:]
            if isinstance(parameters, dict) and param_key in parameters:
                val = parameters[param_key]
        elif rhs.startswith("%(") and rhs.endswith(")s"):
            param_key = rhs[2:-2]
            if isinstance(parameters, dict) and param_key in parameters:
                val = parameters[param_key]
        elif rhs.startswith("$") and rhs[1:].isdigit():
            idx = int(rhs[1:]) - 1
            if isinstance(parameters, (list, tuple)) and 0 <= idx < len(parameters):
                val = parameters[idx]
        elif rhs.startswith(("'", '"')) and rhs.endswith(("'", '"')):
            val = rhs[1:-1]
        elif rhs.lower() == "true":
            val = True
        elif rhs.lower() == "false":
            val = False
        elif rhs.isdigit():
            val = int(rhs)
        else:
            with contextlib.suppress(ValueError):
                val = float(rhs)

        if val is not None:
            if col in filters and filters[col] != val:
                return {}
            filters[col] = val

    return filters


def _are_disjoint_rows(
    read_ev: SqlEvent,
    write_ev: SqlEvent,
    table: str,
) -> bool:
    """Check if read_ev and write_ev filter on different keys/predicates for table."""
    read_filters = _extract_equality_filters(read_ev.statement, table, read_ev.parameters)
    write_filters = _extract_equality_filters(write_ev.statement, table, write_ev.parameters)

    common_cols = set(read_filters.keys()) & set(write_filters.keys())
    for col in common_cols:
        r_val = read_filters[col]
        w_val = write_filters[col]
        if r_val is not None and w_val is not None and r_val != w_val:
            return True
    return False


def _is_protected_by_earlier_exclusive_lock(
    events: list[SqlEvent],
    read_index: int,
    table: str,
    catalog: Catalog | None = None,
) -> bool:
    """Check if an earlier statement in transaction took an exclusive lock on table/parent."""
    parent_tables: set[str] = set()
    if catalog is not None:
        tbl_cat = catalog.table(table)
        if tbl_cat is not None:
            parent_tables = {fk.target_table.lower() for fk in tbl_cat.foreign_keys}

    for k in range(read_index):
        ev = events[k]
        if not _RE_EXCLUSIVE_FOR_UPDATE.search(ev.statement):
            continue
        if _RE_SKIP_LOCKED.search(ev.statement):
            continue
        locked_tables = {t.lower() for t in ev.tables}
        if table.lower() in locked_tables or bool(locked_tables & parent_tables):
            return True
    return False


def _is_retry_candidate(
    route: Route,
    trace: RequestTrace,
    table: str = "",
    where_cols: Iterable[str] = (),
) -> bool:
    """Determine whether the route / trace represents a retry candidate (FR-16, S3-A-02)."""
    if any(k.lower() == "idempotency-key" for k in route.headers):
        return True
    if getattr(trace, "stub_calls", 0) > 0:
        return True
    if "idempotency" in table.lower():
        return True
    return any("idempotency" in c.lower() for c in where_cols)


def generate_target_reason(
    table: str,
    likely_class: BugClass,
    checked_columns: list[str],
    read_site: CallSite | None,
    write_site: CallSite | None,
) -> str:
    """Generate a one-sentence plain-language reason for a Target (Lane A, S4-A-04).

    Follows Javeria's writing rules (src/writeskew/output/explain/README.md):
    - Short sentence, one idea (at most 22 words)
    - Active voice, present tense
    - Approved terms only (read, write, lock, unique constraint)
    - Location format: 'at <file>:<line> and writes it at :<line>' (if same file) or full path

    Example:
      "reads books.stock at app/checkout.py:23 and writes it at :29 with no lock in between"
    """
    if checked_columns:
        if len(checked_columns) == 1:
            target_what = checked_columns[0]
        elif len(checked_columns) == 2:
            target_what = f"{checked_columns[0]} and {checked_columns[1]}"
        else:
            target_what = f"{', '.join(checked_columns[:-1])} and {checked_columns[-1]}"
    else:
        target_what = table

    if read_site is not None and write_site is not None:
        read_loc = f"at {read_site.file}:{read_site.line}"
        if write_site.file == read_site.file:
            write_loc = f"at :{write_site.line}"
        else:
            write_loc = f"at {write_site.file}:{write_site.line}"
        middle = f" {read_loc} and writes it {write_loc}"
    elif read_site is not None:
        middle = f" at {read_site.file}:{read_site.line} and writes it"
    elif write_site is not None:
        middle = f" and writes it at {write_site.file}:{write_site.line}"
    else:
        middle = " and writes it"

    if likely_class in (BugClass.DUPLICATE_CREATION, BugClass.RETRY_DUPLICATION):
        protection = "with no unique constraint"
    else:
        protection = "with no lock in between"

    return f"reads {target_what}{middle} {protection}"


_HIGH_RISK_COLUMNS = frozenset(
    {
        "balance",
        "amount",
        "price",
        "stock",
        "quota",
        "seats",
        "used",
        "count",
        "credits",
        "cents",
        "paise",
        "wallet",
        "limit",
    }
)
_UNIQUE_INTENT_COLUMNS = frozenset({"email", "code", "slug", "username", "token", "sku"})
_CLASS_RISK = {
    BugClass.LIMIT_OVERRUN: 30,
    BugClass.RETRY_DUPLICATION: 20,
    BugClass.LOST_UPDATE: 15,
    BugClass.DUPLICATE_CREATION: 10,
}


def _matches_col_keyword(col: str, keywords: frozenset[str]) -> bool:
    name = col.split(".")[-1].lower()
    return name in keywords or any(
        name.endswith(f"_{kw}") or name.startswith(f"{kw}_") for kw in keywords
    )


def score_target_risk(
    *,
    table: str,
    likely_class: BugClass,
    checked_columns: list[str],
    trace: RequestTrace | None = None,
    catalog: Catalog | None = None,
) -> int:
    """Score Target risk (0–100) from column names, types, uniqueness, and stubs (FR-5, S3-A-90)."""
    score = _CLASS_RISK.get(likely_class, 10)

    if any(_matches_col_keyword(col, _HIGH_RISK_COLUMNS) for col in checked_columns):
        score += 40

    tbl_cat = catalog.table(table) if catalog is not None else None
    if any(_matches_col_keyword(col, _UNIQUE_INTENT_COLUMNS) for col in checked_columns):
        bare_cols = {col.split(".")[-1].lower() for col in checked_columns}
        is_unique = tbl_cat.is_unique(bare_cols, allow_superkey=True) if tbl_cat else False
        if not is_unique:
            score += 25

    if tbl_cat is not None:
        cols_iter = (
            tbl_cat.columns.values() if isinstance(tbl_cat.columns, dict) else tbl_cat.columns
        )
        col_map = {c.name.lower(): c for c in cols_iter if hasattr(c, "name")}
        if any(
            (info := col_map.get(col.split(".")[-1].lower())) is not None and info.is_numeric
            for col in checked_columns
        ):
            score += 15

    if trace is not None and getattr(trace, "stub_calls", 0) > 0:
        score += 20

    return min(100, score)


def find_targets(
    traces: list[RequestTrace],
    routes: list[Route],
    catalog: Catalog | None = None,
) -> list[Target]:
    """Find all read-then-write target routes with unprotected race windows."""
    targets: list[Target] = []
    route_map = {r.key: r for r in routes}
    seen_targets: set[tuple[str, str]] = set()

    for trace in traces:
        route = route_map.get(trace.route)
        if route is None:
            method, _, path = trace.route.partition(" ")
            route = Route(method=method, path=path, changes_data=True)

        # Group events by transaction: (connection_id, txn_seq)
        tx_events: dict[tuple[int, int], list[SqlEvent]] = {}
        for ev in trace.events:
            key = (ev.connection_id, ev.txn_seq)
            tx_events.setdefault(key, []).append(ev)

        for _tx_key, events in tx_events.items():
            # Protection 6: SERIALIZABLE transaction
            if any(_RE_SERIALIZABLE.search(ev.statement) for ev in events):
                continue

            for i, read_ev in enumerate(events):
                if read_ev.kind != SqlKind.SELECT:
                    continue

                # Protection 1: Row locking on the read
                if read_ev.for_update or _RE_FOR_UPDATE.search(read_ev.statement):
                    continue

                # Protection 7: Advisory lock acquired before read serializes executions
                if any(_RE_ADVISORY_LOCK.search(events[k].statement) for k in range(i)):
                    continue

                for write_ev in events[i + 1 :]:
                    if write_ev.kind == SqlKind.UPDATE:
                        # Find common tables
                        common_tables = set(read_ev.tables) & set(write_ev.tables)
                        for table in common_tables:
                            target_key = (route.key, table)
                            if target_key in seen_targets:
                                continue

                            # Protection 9: Earlier exclusive lock on table or parent table
                            if _is_protected_by_earlier_exclusive_lock(events, i, table, catalog):
                                continue

                            # Parse SET assignments
                            assignments = _parse_set_clause(write_ev.statement)
                            if not assignments:
                                continue

                            # Protection 2: All atomic assignments (e.g. stock = stock - 1)
                            if all(_is_atomic_assignment(col, rhs) for col, rhs in assignments):
                                continue

                            updated_cols = {col for col, _ in assignments}

                            # Protection 3: Conditional update (e.g. WHERE stock >= :qty)
                            if _is_conditional_update(write_ev.statement, updated_cols):
                                continue

                            # Protection 10: Read and write filter on different keys (disjoint rows)
                            if _are_disjoint_rows(read_ev, write_ev, table):
                                continue

                            # Protection 8: SKIP LOCKED on write prevents concurrent updates
                            if _RE_SKIP_LOCKED.search(write_ev.statement):
                                continue

                            # Checked columns: columns in UPDATE SET that SELECT also returned
                            selected_cols = _extract_select_columns(read_ev.statement, table)
                            checked_cols_set = updated_cols & selected_cols
                            if not checked_cols_set:
                                # Fallback to all updated columns if SELECT couldn't be parsed
                                checked_cols_set = updated_cols

                            checked_columns = [f"{table}.{c}" for c in sorted(checked_cols_set)]

                            # Determine likely bug class: limit_overrun if request also INSERTs into
                            # another table, else lost_update
                            has_insert_into_other = any(
                                ev.kind == SqlKind.INSERT
                                and any(t.lower() != table.lower() for t in ev.tables)
                                for ev in trace.events
                            )
                            likely_class = (
                                BugClass.LIMIT_OVERRUN
                                if has_insert_into_other
                                else BugClass.LOST_UPDATE
                            )

                            seen_targets.add(target_key)
                            reason = generate_target_reason(
                                table=table,
                                likely_class=likely_class,
                                checked_columns=checked_columns,
                                read_site=read_ev.call_site,
                                write_site=write_ev.call_site,
                            )
                            risk = score_target_risk(
                                table=table,
                                likely_class=likely_class,
                                checked_columns=checked_columns,
                                trace=trace,
                                catalog=catalog,
                            )
                            targets.append(
                                Target(
                                    route=route,
                                    table=table,
                                    likely_class=likely_class,
                                    read_sql=read_ev.statement,
                                    write_sql=write_ev.statement,
                                    read_site=read_ev.call_site,
                                    write_site=write_ev.call_site,
                                    checked_columns=checked_columns,
                                    risk=risk,
                                    reason=reason,
                                )
                            )

                    elif write_ev.kind == SqlKind.INSERT:
                        # Find common tables
                        common_tables = set(read_ev.tables) & set(write_ev.tables)
                        for table in common_tables:
                            target_key = (route.key, table)
                            if target_key in seen_targets:
                                continue

                            # Protection 9: Earlier exclusive lock on table or parent table
                            if _is_protected_by_earlier_exclusive_lock(events, i, table, catalog):
                                continue

                            # Protection 4: INSERT ... ON CONFLICT
                            if _RE_ON_CONFLICT.search(write_ev.statement):
                                continue

                            # Extract filter columns K from read_ev WHERE clause
                            where_cols = _extract_where_columns(read_ev.statement, table)
                            if not where_cols:
                                continue

                            # Protection 5: Unique constraint or unique index covering K
                            if catalog is not None:
                                tbl_cat = catalog.table(table)
                                if tbl_cat is not None:
                                    actual_cols = {
                                        c for c in where_cols if c in tbl_cat.column_names
                                    }
                                    if actual_cols:
                                        where_cols = actual_cols
                                    if tbl_cat.is_unique(where_cols, allow_superkey=True):
                                        continue

                            if _is_retry_candidate(route, trace, table, where_cols):
                                likely_class = BugClass.RETRY_DUPLICATION
                            else:
                                likely_class = BugClass.DUPLICATE_CREATION

                            checked_columns = [f"{table}.{c}" for c in sorted(where_cols)]

                            seen_targets.add(target_key)
                            reason = generate_target_reason(
                                table=table,
                                likely_class=likely_class,
                                checked_columns=checked_columns,
                                read_site=read_ev.call_site,
                                write_site=write_ev.call_site,
                            )
                            risk = score_target_risk(
                                table=table,
                                likely_class=likely_class,
                                checked_columns=checked_columns,
                                trace=trace,
                                catalog=catalog,
                            )
                            targets.append(
                                Target(
                                    route=route,
                                    table=table,
                                    likely_class=likely_class,
                                    read_sql=read_ev.statement,
                                    write_sql=write_ev.statement,
                                    read_site=read_ev.call_site,
                                    write_site=write_ev.call_site,
                                    checked_columns=checked_columns,
                                    risk=risk,
                                    reason=reason,
                                )
                            )

                    elif write_ev.kind == SqlKind.DELETE:
                        # Check-then-delete TOCTOU on common tables (#199)
                        common_tables = set(read_ev.tables) & set(write_ev.tables)
                        for table in common_tables:
                            target_key = (route.key, table)
                            if target_key in seen_targets:
                                continue

                            # Protection 9: Earlier exclusive lock on table or parent table
                            if _is_protected_by_earlier_exclusive_lock(events, i, table, catalog):
                                continue

                            # Protection 10: Read and delete filter on disjoint rows
                            if _are_disjoint_rows(read_ev, write_ev, table):
                                continue

                            # Protection 8: SKIP LOCKED on write prevents concurrent deletes
                            if _RE_SKIP_LOCKED.search(write_ev.statement):
                                continue

                            del_where = _extract_where_columns(write_ev.statement, table)
                            read_cols = _extract_select_columns(read_ev.statement, table)
                            checked_cols_set = read_cols | del_where
                            if catalog is not None:
                                tbl_cat = catalog.table(table)
                                if tbl_cat is not None:
                                    actual = {
                                        c for c in checked_cols_set if c in tbl_cat.column_names
                                    }
                                    if actual:
                                        checked_cols_set = actual

                            checked_columns = [f"{table}.{c}" for c in sorted(checked_cols_set)]
                            seen_targets.add(target_key)
                            reason = generate_target_reason(
                                table=table,
                                likely_class=BugClass.LOST_UPDATE,
                                checked_columns=checked_columns,
                                read_site=read_ev.call_site,
                                write_site=write_ev.call_site,
                            )
                            risk = score_target_risk(
                                table=table,
                                likely_class=BugClass.LOST_UPDATE,
                                checked_columns=checked_columns,
                                trace=trace,
                                catalog=catalog,
                            )
                            targets.append(
                                Target(
                                    route=route,
                                    table=table,
                                    likely_class=BugClass.LOST_UPDATE,
                                    read_sql=read_ev.statement,
                                    write_sql=write_ev.statement,
                                    read_site=read_ev.call_site,
                                    write_site=write_ev.call_site,
                                    checked_columns=checked_columns,
                                    risk=risk,
                                    reason=reason,
                                )
                            )

                # Check for idempotency key checked (SELECT) but never stored
                is_idempotency_read = (
                    "idempotency" in read_ev.statement.lower()
                    or any("idempotency" in t.lower() for t in read_ev.tables)
                    or any(
                        c in {"key", "idempotency_key"}
                        for t in read_ev.tables
                        for c in _extract_where_columns(read_ev.statement, t)
                    )
                )
                if is_idempotency_read:
                    has_insert_same_table = any(
                        we.kind == SqlKind.INSERT and set(we.tables) & set(read_ev.tables)
                        for we in events[i + 1 :]
                    )
                    if not has_insert_same_table:
                        for write_ev in events[i + 1 :]:
                            if write_ev.kind in (SqlKind.INSERT, SqlKind.UPDATE):
                                if write_ev.tables:
                                    target_table = write_ev.tables[0]
                                elif read_ev.tables:
                                    target_table = read_ev.tables[0]
                                else:
                                    target_table = "idempotency_keys"
                                target_key = (route.key, target_table)
                                if target_key not in seen_targets:
                                    seen_targets.add(target_key)
                                    where_cols = (
                                        _extract_where_columns(read_ev.statement, read_ev.tables[0])
                                        if read_ev.tables
                                        else set()
                                    )
                                    checked_cols = (
                                        [f"{read_ev.tables[0]}.{c}" for c in sorted(where_cols)]
                                        if read_ev.tables
                                        else []
                                    )
                                    reason = generate_target_reason(
                                        table=target_table,
                                        likely_class=BugClass.RETRY_DUPLICATION,
                                        checked_columns=checked_cols,
                                        read_site=read_ev.call_site,
                                        write_site=write_ev.call_site,
                                    )
                                    risk = score_target_risk(
                                        table=target_table,
                                        likely_class=BugClass.RETRY_DUPLICATION,
                                        checked_columns=checked_cols,
                                        trace=trace,
                                        catalog=catalog,
                                    )
                                    targets.append(
                                        Target(
                                            route=route,
                                            table=target_table,
                                            likely_class=BugClass.RETRY_DUPLICATION,
                                            read_sql=read_ev.statement,
                                            write_sql=write_ev.statement,
                                            read_site=read_ev.call_site,
                                            write_site=write_ev.call_site,
                                            checked_columns=checked_cols,
                                            risk=risk,
                                            reason=reason,
                                        )
                                    )
                                    break

    targets.sort(key=lambda t: t.risk, reverse=True)
    return targets
