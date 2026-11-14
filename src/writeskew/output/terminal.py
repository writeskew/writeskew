"""The terminal summary of a scan (S1-D-02, FR-22). Layout: docs/PRD.md, "Terminal output".

    writeskew 0.1.0   bookshop-api   FastAPI, SQLAlchemy 2, PostgreSQL 16
    Mapped 3 routes. 1 changes data. 1 reads, then writes, the same table.

    FAIL WS-001 POST /checkout   limit overrun   Reproduced 9 of 10 bursts
         1 copy in stock, 20 buyers at once.
         One at a time: 1 order. At once: 14 orders.
         read   app/checkout.py:23   SELECT ... FROM books WHERE books.id = %(pk_1)s
         write  app/checkout.py:37   UPDATE books SET stock=%(stock)s WHERE ...
         test   tests/writeskew/test_ws_001_checkout.py

    PASS POST /refund

    1 route passed. 1 suspected (see the report). Exit code 1.

Only a Reproduced finding gets a FAIL block. A Suspected one is counted, because it never
fails the build. Colour is only on FAIL and PASS, and only when use_color() allows it.
"""

from __future__ import annotations

import textwrap
from collections.abc import Mapping

from writeskew.core.models import CallSite, EvidenceLevel, Finding, ScanReport, TimelineEvent

RED, GREEN, RESET = "\x1b[1;31m", "\x1b[1;32m", "\x1b[0m"
INDENT = " " * len("FAIL ")
GAP = "   "


def use_color(env: Mapping[str, str], *, is_tty: bool) -> bool:
    """Colour on a terminal only, and never when NO_COLOR has a value (no-color.org)."""
    return is_tty and not env.get("NO_COLOR")


def render(report: ScanReport, *, color: bool = False) -> str:
    """The whole summary, ending in a newline. Pure: the CLI decides on colour and prints."""
    failed = [f for f in report.findings if f.level is EvidenceLevel.REPRODUCED]
    suspected = sum(f.level is EvidenceLevel.SUSPECTED for f in report.findings)
    width = max((len(f.route) for f in failed), default=0)
    blocks = [_header(report), *(_failed(f, width, color) for f in failed)]
    if report.passed:
        blocks.append("\n".join(f"{_label('PASS', GREEN, color)} {r}" for r in report.passed))
    blocks.append(_summary(report, suspected))
    return "\n\n".join(blocks) + "\n"


def _header(report: ScanReport) -> str:
    title = GAP.join([f"writeskew {report.tool_version}", report.app.name, report.app.stack])
    counts = (
        f"Mapped {_count(report.routes_total, 'route', 'routes')}. "
        f"{_count(report.routes_changing_data, 'changes data', 'change data')}. "
        f"{_count(report.targets, 'reads, then writes,', 'read, then write,')} the same table."
    )
    return f"{title}\n{counts}"


def _failed(finding: Finding, width: int, color: bool) -> str:
    title = GAP.join(
        [
            f"{_label('FAIL', RED, color)} {finding.id} {finding.route.ljust(width)}",
            finding.bug_class.value.replace("_", " "),
            f"{finding.level.value.capitalize()} {finding.rate}",
        ]
    )
    lines = [title, *(INDENT + line for line in _headline_lines(finding.headline))]
    code = [
        (name, _where(site), sql)
        for name, site, sql in [
            ("read", finding.read_site, finding.read_sql),
            ("write", finding.write_site, finding.write_sql),
        ]
        if site is not None or sql
    ]
    where_width = max((len(where) for _, where, _ in code), default=0)
    for name, where, sql in code:
        lines.append(f"{INDENT}{name:<5}  {where:<{where_width}}{GAP}{_one_line(sql)}".rstrip())
    if finding.test_path:
        lines.append(f"{INDENT}{'test':<5}  {finding.test_path}")
    return "\n".join(lines)


def _summary(report: ScanReport, suspected: int) -> str:
    parts = [f"{_count(len(report.passed), 'route', 'routes')} passed."]
    if suspected:
        parts.append(f"{suspected} suspected (see the report).")
    if report.nondeterministic:
        nondeterministic = _count(len(report.nondeterministic), "route", "routes")
        parts.append(f"{nondeterministic} not deterministic (see the report).")
    if getattr(report, "skipped", None):
        skipped = _count(len(report.skipped), "route", "routes")
        parts.append(f"{skipped} skipped (see the report).")
    parts.append(f"Exit code {report.exit_code}.")
    return " ".join(parts)


def _headline_lines(headline: str) -> list[str]:
    """The boundary on one line, the difference on the next (the PRD's two lines)."""
    first, sep, rest = headline.partition(". ")
    return [f"{first}.", rest] if sep and rest else [headline]


def _where(site: CallSite | None) -> str:
    return f"{site.file}:{site.line}" if site is not None else "unknown"


def _one_line(sql: str | None) -> str:
    return " ".join(sql.split()) if sql else ""


def _count(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _label(word: str, colour: str, on: bool) -> str:
    return f"{colour}{word}{RESET}" if on else word


def render_finding(finding: Finding, *, color: bool = False, max_width: int = 100) -> str:
    """Render one finding with its differences and buyer A | buyer B timeline (S2-D-01)."""
    badge = _finding_badge(finding.level, color)
    level_word = finding.level.value.replace("_", " ").capitalize()
    header = GAP.join(
        [
            f"{badge} {finding.id} {finding.route}",
            finding.bug_class.value.replace("_", " "),
            f"{level_word} {finding.rate}",
        ]
    )
    sections: list[str] = [_fit_ansi(header, max_width)]

    headline_lines: list[str] = []
    for line in _headline_lines(finding.headline):
        headline_lines.extend(
            textwrap.wrap(
                line,
                width=max_width,
                initial_indent=INDENT,
                subsequent_indent=INDENT,
            )
            or [INDENT]
        )
    sections.append("\n".join(headline_lines))

    code = [
        (name, _where(site), sql)
        for name, site, sql in [
            ("read", finding.read_site, finding.read_sql),
            ("write", finding.write_site, finding.write_sql),
        ]
        if site is not None or sql
    ]
    code_lines: list[str] = []
    where_width = max((len(where) for _, where, _ in code), default=0)
    for name, where, sql in code:
        line = f"{INDENT}{name:<5}  {where:<{where_width}}{GAP}{_one_line(sql)}".rstrip()
        code_lines.append(_fit(line, max_width))
    if finding.test_path:
        code_lines.append(_fit(f"{INDENT}{'test':<5}  {finding.test_path}", max_width))
    if code_lines:
        sections.append("\n".join(code_lines))

    if finding.differences:
        diff_lines = ["Differences:"]
        for diff in finding.differences:
            diff_lines.extend(
                textwrap.wrap(
                    str(diff),
                    width=max_width,
                    initial_indent="  ",
                    subsequent_indent="    ",
                )
            )
        sections.append("\n".join(diff_lines))

    if finding.timeline:
        sections.append(_render_timeline(finding.timeline, max_width=max_width))

    return "\n\n".join(sections) + "\n"


def _finding_badge(level: EvidenceLevel, color: bool) -> str:
    if level is EvidenceLevel.REPRODUCED:
        return _label("FAIL", RED, color)
    if level is EvidenceLevel.FIX_VERIFIED:
        return _label("PASS", GREEN, color)
    return "NOTE"


def _render_timeline(events: list[TimelineEvent], *, max_width: int) -> str:
    ordered = sorted(events, key=lambda e: e.t_ms)
    seen_reqs = list(dict.fromkeys(e.request for e in ordered))
    req_a = seen_reqs[0]
    req_b = seen_reqs[1] if len(seen_reqs) > 1 else None

    times = [_fmt_ms(e.t_ms) for e in ordered]
    time_w = max(9, *(len(t) for t in times))
    col_w = max(10, (max_width - time_w - 5) // 2)

    lines = [
        "Timeline:",
        f"{'t':<{time_w}}  {'buyer A':<{col_w}} | {'buyer B'}",
        f"{'-' * time_w}  {'-' * col_w}-+-{'-' * col_w}",
    ]
    for ev, ts in zip(ordered, times, strict=True):
        if ev.request != req_a and ev.request != req_b:
            continue
        cell = _timeline_cell(ev, col_w)
        if ev.request == req_a:
            row = f"{ts:<{time_w}}  {cell:<{col_w}} |"
        else:
            row = f"{ts:<{time_w}}  {'':<{col_w}} | {cell}"
        lines.append(row.rstrip())
    return "\n".join(lines)


def _timeline_cell(ev: TimelineEvent, col_w: int) -> str:
    if ev.call_site is not None:
        with_site = f"{ev.detail} ({ev.call_site})"
        if len(with_site) <= col_w:
            return with_site
    return _fit(ev.detail, col_w)


def _fmt_ms(t_ms: float) -> str:
    return f"{t_ms:.2f} ms" if t_ms < 1000 else f"{t_ms:.1f} ms"


def _fit(text: str, width: int) -> str:
    if len(text) <= width:
        return text
    return text[: max(0, width - 3)] + "..."


def _fit_ansi(text: str, width: int) -> str:
    visible = text.replace(RED, "").replace(GREEN, "").replace(RESET, "")
    if len(visible) <= width:
        return text
    return _fit(visible, width)
