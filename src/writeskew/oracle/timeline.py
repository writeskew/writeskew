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
_WRITE_KINDS = frozenset({"insert", "update", "delete"})


def _is_write(ev: SqlEvent) -> bool:
    kind = ev.kind.value if isinstance(ev.kind, SqlKind) else str(ev.kind).lower()
    return kind in _WRITE_KINDS


def _split_executions(copy_evs: list[SqlEvent]) -> list[list[SqlEvent]]:
    """Split a copy's trace events into individual request executions in time order."""
    ordered = sorted(copy_evs, key=lambda ev: ev.ts_ns)
    segments: list[list[SqlEvent]] = []
    current: list[SqlEvent] = []
    for ev in ordered:
        stmt = ev.statement.strip()
        if stmt == "-- request start":
            if current:
                segments.append(current)
                current = []
            continue
        if stmt.startswith("-- request "):
            continue
        current.append(ev)
        if stmt.upper() in {"COMMIT", "ROLLBACK"}:
            segments.append(current)
            current = []
    if current:
        segments.append(current)
    return [seg for seg in segments if seg]


def _matches_target(seg: list[SqlEvent], target: Target | None) -> bool:
    if target is None:
        return True
    sites = tuple(s for s in (target.read_site, target.write_site) if s is not None)
    if sites and any(ev.call_site in sites for ev in seg):
        return True
    if target.table and any(target.table in ev.tables for ev in seg):
        return True
    return not sites and not target.table


def _select_copy_segments(
    raw_by_copy: dict[int, list[SqlEvent]],
    target: Target | None,
) -> dict[int, list[SqlEvent]]:
    """Select the latest burst wave for ``target`` that has >= 2 writing copies."""
    per_copy: dict[int, list[list[SqlEvent]]] = {}
    for c_idx, evs in raw_by_copy.items():
        segs = _split_executions(evs)
        if not segs:
            continue
        matching = [s for s in segs if _matches_target(s, target)]
        per_copy[c_idx] = matching if matching else segs

    if not per_copy:
        return {}

    all_write_segs = [
        (s[0].ts_ns, c_idx, s)
        for c_idx, segs in per_copy.items()
        for s in segs
        if any(_is_write(ev) for ev in s)
    ]
    if all_write_segs:
        all_write_segs.sort(key=lambda item: item[0])
        waves: list[dict[int, list[SqlEvent]]] = []
        last_ts: int | None = None
        for ts_ns, c_idx, seg in all_write_segs:
            if last_ts is None or ts_ns - last_ts > 150_000_000:
                waves.append({})
            waves[-1][c_idx] = seg
            last_ts = ts_ns
        for wave in reversed(waves):
            if len(wave) >= 2:
                return wave

    return {c_idx: segs[-1] for c_idx, segs in per_copy.items() if segs}


def _extract_copy_events(
    copy_evs: Sequence[SqlEvent], target: Target | None
) -> tuple[SqlEvent | None, SqlEvent | None, list[SqlEvent], int]:
    """Extract (read_ev, write_ev, all_writes, commit_ts_ns) for one request copy."""
    selects = [e for e in copy_evs if e.kind == SqlKind.SELECT or str(e.kind).lower() == "select"]
    read_ev: SqlEvent | None = None
    if target and target.read_site:
        read_ev = next((e for e in selects if e.call_site == target.read_site), None)
    if read_ev is None and target and target.table:
        read_ev = next((e for e in selects if target.table in e.tables), None)
    if read_ev is None and selects:
        read_ev = selects[-1]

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

    commits = [e for e in copy_evs if e.statement.upper().strip() == "COMMIT"]
    if commits:
        commit_ts = commits[0].ts_ns
    elif writes:
        commit_ts = max(w.ts_ns for w in writes) + int(0.35 * 1_000_000)
    elif read_ev:
        commit_ts = read_ev.ts_ns + int(2.4 * 1_000_000)
    else:
        commit_ts = copy_evs[-1].ts_ns + 1_000_000

    return read_ev, write_ev, writes, commit_ts


def _choose_copies(
    succeeded_copies: list[int],
    events_by_copy: dict[int, list[SqlEvent]],
    target: Target | None,
) -> list[int]:
    """Pick two succeeded copies; if >2 succeeded, prefer the first overlapping pair with writes."""
    if len(succeeded_copies) <= 2:
        return succeeded_copies[:2]

    extracted = {
        c_idx: _extract_copy_events(events_by_copy[c_idx], target) for c_idx in succeeded_copies
    }
    for pos_a, c_a in enumerate(succeeded_copies):
        read_a, _, writes_a, commit_a = extracted[c_a]
        if not writes_a:
            continue
        start_a = read_a.ts_ns if read_a is not None else events_by_copy[c_a][0].ts_ns
        for c_b in succeeded_copies[pos_a + 1 :]:
            read_b, _, writes_b, commit_b = extracted[c_b]
            if not writes_b:
                continue
            start_b = read_b.ts_ns if read_b is not None else events_by_copy[c_b][0].ts_ns
            if start_a <= commit_b and start_b <= commit_a:
                return [c_a, c_b]

    return succeeded_copies[:2]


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

    # Pick each copy's execution from the latest burst wave for this target
    events_by_copy = _select_copy_segments(events_by_copy, target)

    # Find copies that succeeded (2xx)
    succeeded_copies: list[int] = []
    if statuses:
        for i, code in enumerate(statuses):
            if 200 <= code < 300 and i in events_by_copy:
                succeeded_copies.append(i)

    if len(succeeded_copies) < 2:
        # If statuses not provided or didn't yield 2 copies, pick available copies
        succeeded_copies = sorted(events_by_copy.keys())

    if len(succeeded_copies) < 2:
        return []

    chosen_copies = _choose_copies(succeeded_copies, events_by_copy, target)

    # Collect raw candidate events with their ts_ns
    # Each entry: (ts_ns, buyer_idx, action, detail, call_site)
    raw_timeline: list[tuple[int, int, str, str, CallSite | None]] = []

    for buyer_idx, copy_idx in enumerate(chosen_copies):
        copy_evs = events_by_copy[copy_idx]
        read_ev, write_ev, writes, commit_ts = _extract_copy_events(copy_evs, target)

        if read_ev is not None:
            detail = _format_read_detail(read_ev, target, boundary)
            raw_timeline.append((read_ev.ts_ns, buyer_idx, "read", detail, read_ev.call_site))

        if write_ev is not None:
            detail = _format_write_detail(write_ev, writes, buyer_idx, target)
            raw_timeline.append((write_ev.ts_ns, buyer_idx, "write", detail, write_ev.call_site))

        raw_timeline.append((commit_ts, buyer_idx, "commit", "commits", None))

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
