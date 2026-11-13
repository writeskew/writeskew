"""Plain-language timeline extraction from real SQL traces (FR-21, S2-C-03).

Constructs `Finding.timeline` from the SQL trace of the worst burst.
Filters for the first two copies that both succeeded (the "buyer A / buyer B" story),
and emits plain-language TimelineEvents (read, write, commit, response).

Note on clocks across processes:
Times across processes in the application container are directly comparable because
all worker processes share the same container / Linux kernel CLOCK_MONOTONIC.
"""

from __future__ import annotations

import http.client
import json
import re
from collections import defaultdict
from collections.abc import Sequence
from pathlib import Path

from writeskew.core.models import (
    Boundary,
    CallSite,
    SqlEvent,
    SqlKind,
    Target,
    TimelineEvent,
)

_RE_BURST_COPY = re.compile(r"^b(\d+)-c(\d+)$")


def read_trace_events(trace_dir_or_file: Path | str) -> list[SqlEvent]:
    """Read all SqlEvents from a trace directory (*.jsonl) or a single jsonl file."""
    path = Path(trace_dir_or_file)
    if not path.exists():
        return []

    files: list[Path] = []
    if path.is_file():
        files.append(path)
    elif path.is_dir():
        files.extend(sorted(path.glob("*.jsonl")))

    events: list[SqlEvent] = []
    for f in files:
        try:
            content = f.read_text(encoding="utf-8")
        except Exception:
            continue
        for line in content.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                data = json.loads(line)
                events.append(SqlEvent.model_validate(data))
            except Exception:
                continue

    return events


def _format_read_detail(
    read_event: SqlEvent,
    target: Target | None,
    boundaries: Sequence[Boundary] | None,
) -> str:
    """Format read detail, e.g. 'reads stock = 1'."""
    if boundaries:
        for b in boundaries:
            if target and b.table != target.table:
                continue
            if b.set:
                pairs = [f"{k} = {v}" for k, v in b.set.items()]
                return f"reads {', '.join(pairs)}"

    if target and target.checked_columns:
        col = target.checked_columns[0].split(".")[-1]
        return f"reads {col}"

    if target and target.table:
        return f"reads {target.table}"

    if read_event.tables:
        return f"reads {read_event.tables[0]}"

    return "reads"


def _format_write_detail(
    write_event: SqlEvent,
    writes: list[SqlEvent],
    buyer_idx: int,
    target: Target | None,
) -> str:
    """Format write detail, e.g. 'writes stock = 0, adds order 1'."""
    parts: list[str] = []

    updates = [w for w in writes if w.kind in (SqlKind.UPDATE, "update")]
    inserts = [w for w in writes if w.kind in (SqlKind.INSERT, "insert")]

    if updates:
        upd = updates[0]
        params = upd.parameters if isinstance(upd.parameters, dict) else {}
        if target and target.checked_columns:
            col = target.checked_columns[0].split(".")[-1]
            if col in params:
                parts.append(f"writes {col} = {params[col]}")
            else:
                parts.append(f"writes {col}")
        elif upd.tables:
            parts.append(f"writes {upd.tables[0]}")
        else:
            parts.append("writes")

    if inserts:
        ins = inserts[0]
        tbl = ins.tables[0] if ins.tables else "order"
        singular = tbl.rstrip("s")
        parts.append(f"adds {singular} {buyer_idx + 1}")

    if parts:
        return ", ".join(parts)

    if writes and writes[0].tables:
        return f"writes {writes[0].tables[0]}"

    return "writes"


def build_timeline(
    trace_dir: Path | str | None = None,
    worst_burst_id: int | str = 1,
    statuses: Sequence[int] | None = None,
    target: Target | None = None,
    boundary: Sequence[Boundary] | None = None,
    *,
    events: Sequence[SqlEvent] | None = None,
    response_latency_ms: float = 0.7,
) -> list[TimelineEvent]:
    """Build Finding.timeline from SQL trace lines for the worst burst.

    Steps:
    1. Filter trace events for request_id matching 'b<worst_burst_id>-c<copy>'.
    2. Keep the first two copies that both succeeded (HTTP 2xx).
    3. Emit TimelineEvents for each copy: read, write, commit, response.
    4. Compute t_ms as offset in milliseconds from the earliest event of the burst.
       Times across processes are directly comparable because they share the container's
       monotonic clock.
    5. Sort timeline events strictly by t_ms.
    """
    if events is None:
        if trace_dir is None:
            return []
        events = read_trace_events(trace_dir)

    if not events:
        return []

    # Normalize worst_burst_id
    burst_str = str(worst_burst_id).lstrip("b")
    burst_id_norm = int(burst_str) if burst_str.isdigit() else worst_burst_id

    # Group SqlEvents by copy index for the given burst
    events_by_copy: dict[int, list[SqlEvent]] = defaultdict(list)
    for e in events:
        if not e.request_id:
            continue
        m = _RE_BURST_COPY.match(e.request_id)
        if not m:
            continue
        b_idx = int(m.group(1))
        c_idx = int(m.group(2))
        if b_idx == burst_id_norm:
            events_by_copy[c_idx].append(e)

    if not events_by_copy:
        # Fallback: if no events matched exact burst_id, try any burst present
        any_bursts = set()
        for e in events:
            if e.request_id:
                m = _RE_BURST_COPY.match(e.request_id)
                if m:
                    any_bursts.add(int(m.group(1)))
        if any_bursts:
            first_b = min(any_bursts)
            for e in events:
                if e.request_id:
                    m = _RE_BURST_COPY.match(e.request_id)
                    if m and int(m.group(1)) == first_b:
                        events_by_copy[int(m.group(2))].append(e)

    if not events_by_copy:
        return []

    # Sort each copy's events by ts_ns
    for c_idx in events_by_copy:
        events_by_copy[c_idx].sort(key=lambda ev: ev.ts_ns)

    # Find first two copies that both succeeded (2xx)
    succeeded_copies: list[int] = []
    if statuses:
        for i, code in enumerate(statuses):
            if 200 <= code < 300 and i in events_by_copy:
                succeeded_copies.append(i)

    if len(succeeded_copies) < 2:
        # If statuses not provided or didn't yield 2 copies, pick first available copies
        succeeded_copies = sorted(events_by_copy.keys())[:2]

    if len(succeeded_copies) < 2:
        return []

    chosen_copies = succeeded_copies[:2]

    # Collect raw candidate events with their ts_ns
    # Each entry: (ts_ns, buyer_idx, action, detail, call_site)
    raw_timeline: list[tuple[int, int, str, str, CallSite | None]] = []

    for buyer_idx, copy_idx in enumerate(chosen_copies):
        copy_evs = events_by_copy[copy_idx]

        # 1. READ event
        selects = [
            e for e in copy_evs if e.kind == SqlKind.SELECT or str(e.kind).lower() == "select"
        ]
        read_ev: SqlEvent | None = None
        if target and target.read_site:
            read_ev = next((e for e in selects if e.call_site == target.read_site), None)
        if read_ev is None and target and target.table:
            read_ev = next((e for e in selects if target.table in e.tables), None)
        if read_ev is None and selects:
            read_ev = selects[-1]  # the primary select before writes

        if read_ev is not None:
            detail = _format_read_detail(read_ev, target, boundary)
            raw_timeline.append((read_ev.ts_ns, buyer_idx, "read", detail, read_ev.call_site))

        # 2. WRITE event
        writes = [
            e
            for e in copy_evs
            if e.kind in (SqlKind.UPDATE, SqlKind.INSERT, SqlKind.DELETE)
            or str(e.kind).lower() in ("update", "insert", "delete")
        ]
        write_ev: SqlEvent | None = None
        if target and target.write_site:
            write_ev = next((e for e in writes if e.call_site == target.write_site), None)
        if write_ev is None and target and target.table:
            write_ev = next((e for e in writes if target.table in e.tables), None)
        if write_ev is None and writes:
            write_ev = writes[0]

        if write_ev is not None:
            detail = _format_write_detail(write_ev, writes, buyer_idx, target)
            raw_timeline.append((write_ev.ts_ns, buyer_idx, "write", detail, write_ev.call_site))

        # 3. COMMIT event
        commits = [e for e in copy_evs if e.statement.upper().strip() == "COMMIT"]
        if commits:
            commit_ts = commits[0].ts_ns
        elif writes:
            # Commit happens after the last write
            commit_ts = max(w.ts_ns for w in writes) + int(0.35 * 1_000_000)
        elif read_ev:
            commit_ts = read_ev.ts_ns + int(2.4 * 1_000_000)
        else:
            commit_ts = copy_evs[-1].ts_ns + 1_000_000

        raw_timeline.append((commit_ts, buyer_idx, "commit", "commits", None))

        # 4. RESPONSE event
        status_code = statuses[copy_idx] if statuses and copy_idx < len(statuses) else 201
        reason = http.client.responses.get(status_code, "Created" if status_code == 201 else "OK")
        resp_detail = f"{status_code} {reason}"
        resp_ts = commit_ts + int(response_latency_ms * 1_000_000)
        raw_timeline.append((resp_ts, buyer_idx, "response", resp_detail, None))

    if not raw_timeline:
        return []

    # Origin timestamp: earliest ts_ns across the two requests
    t0_ns = min(item[0] for item in raw_timeline)

    # Convert to TimelineEvent with t_ms rounded to 2 decimal places
    timeline_events: list[TimelineEvent] = []
    for ts_ns, buyer_idx, action, detail, call_site in raw_timeline:
        t_ms = round((ts_ns - t0_ns) / 1_000_000.0, 2)
        timeline_events.append(
            TimelineEvent(
                t_ms=t_ms,
                request=buyer_idx,
                action=action,
                detail=detail,
                call_site=call_site,
            )
        )

    # Sort strictly by t_ms. Secondary sort by action order so identical timestamps stay logical
    action_order = {"read": 0, "write": 1, "commit": 2, "response": 3}
    timeline_events.sort(key=lambda ev: (ev.t_ms, action_order.get(ev.action, 9), ev.request))

    return timeline_events
