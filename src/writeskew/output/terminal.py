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

from collections.abc import Mapping

from writeskew.core.models import CallSite, EvidenceLevel, Finding, ScanReport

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
