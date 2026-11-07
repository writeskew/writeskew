"""Identify read-then-write race condition targets from dry-run traces (Lane A, FR-4)."""

from __future__ import annotations

import re

from writeskew.core.models import BugClass, RequestTrace, Route, SqlEvent, SqlKind, Target

_RE_FOR_UPDATE = re.compile(
    r"\bFOR\s+(?:UPDATE|NO\s+KEY\s+UPDATE|SHARE|KEY\s+SHARE)\b", re.IGNORECASE
)
_RE_SET_CLAUSE = re.compile(
    r"\bSET\s+(.*?)(?:\s+WHERE\b|\s+RETURNING\b|$)", re.IGNORECASE | re.DOTALL
)
_RE_SELECT_LIST = re.compile(r"^\s*SELECT\s+(.*?)\s+\bFROM\b", re.IGNORECASE | re.DOTALL)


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


def find_targets(traces: list[RequestTrace], routes: list[Route]) -> list[Target]:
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
            for i, read_ev in enumerate(events):
                if read_ev.kind != SqlKind.SELECT:
                    continue

                # Check if SELECT is protected by row locking
                if read_ev.for_update or _RE_FOR_UPDATE.search(read_ev.statement):
                    continue

                for write_ev in events[i + 1 :]:
                    if write_ev.kind != SqlKind.UPDATE:
                        continue

                    # Find common tables
                    common_tables = set(read_ev.tables) & set(write_ev.tables)
                    for table in common_tables:
                        target_key = (route.key, table)
                        if target_key in seen_targets:
                            continue

                        # Parse SET assignments
                        assignments = _parse_set_clause(write_ev.statement)
                        if not assignments:
                            continue

                        # Check if all assignments are atomic updates (e.g. stock = stock - 1)
                        all_atomic = all(
                            _is_atomic_assignment(col, rhs) for col, rhs in assignments
                        )
                        if all_atomic:
                            continue

                        # Checked columns: columns in UPDATE SET that SELECT also returned
                        updated_cols = {col for col, _ in assignments}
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
                                risk=0,
                            )
                        )

    return targets
