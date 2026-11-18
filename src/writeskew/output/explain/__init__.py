"""Plain-language explanations of a finding: one template per bug class (FR-21, S1-E-03).

The words belong to lane E. The writing rules and the placeholder list are in README.md next
to this file; each template is ``<bug_class>.md``.

    parts = render(finding)   # {"title", "what", "why", "fix", "example"}, all filled in
    text = explanation(finding)   # "what" + "why": the value for Finding.explanation
"""

from __future__ import annotations

import re
import string
from importlib.resources import files

from writeskew.core.models import BugClass, Finding

# Template heading -> key in the dict that render() returns. Every template has all four.
SECTIONS = {
    "What happened": "what",
    "Why": "why",
    "How to fix": "fix",
    "Fix example": "example",
}

# Every placeholder a template may use, and the Finding field it comes from (README.md
# repeats this list; a test checks that the two agree).
PLACEHOLDERS = {
    "id": "id",
    "route": "route",
    "n": "n",
    "rate": "rate",
    "smallest_n": "smallest_n",
    "table": "boundary[0].table",
    "column": "boundary[0].set (the first key)",
    "limit": "boundary[0].set (the first value)",
    "file": "read_site.file (or write_site.file)",
    "read_line": "read_site.line",
    "write_line": "write_site.line",
    "metric": "differences[0].metric",
    "metric_table": "differences[0].metric (the part before the first dot)",
    "metric_column": "differences[0].metric (the middle of <table>.<column>.sum or .dupes)",
    "serial": "differences[0].serial",
    "burst": "differences[0].burst",
}

_NOT_TABLES = {"response", "stub"}  # metric prefixes that are not database tables


def template(bug_class: BugClass) -> str:
    """The raw template for one bug class."""
    return files(__package__).joinpath(f"{bug_class.value}.md").read_text(encoding="utf-8")


def names_in(text: str) -> set[str]:
    """The placeholder names a template uses."""
    return {name for _, name, _, _ in string.Formatter().parse(text) if name}


def placeholders(finding: Finding) -> dict[str, str]:
    """The placeholder values this finding can fill. A value the finding lacks is left out."""
    values: dict[str, object] = {
        "id": finding.id,
        "route": finding.route,
        "n": finding.n,
        "rate": finding.rate,
    }
    if finding.smallest_n is not None:
        values["smallest_n"] = finding.smallest_n
    if finding.boundary and finding.boundary[0].set:
        boundary = finding.boundary[0]
        column, limit = next(iter(boundary.set.items()))
        values |= {"table": boundary.table, "column": column, "limit": limit}
    site = finding.read_site or finding.write_site
    if site is not None:
        values["file"] = site.file
    if finding.read_site is not None:
        values["read_line"] = finding.read_site.line
    if finding.write_site is not None:
        values["write_line"] = finding.write_site.line
    if finding.differences:
        d = finding.differences[0]
        values |= {"metric": d.metric, "serial": _show(d.serial), "burst": _show(d.burst)}
        parts = d.metric.split(".")
        if parts[0] not in _NOT_TABLES:
            values["metric_table"] = parts[0]
            if len(parts) == 3 and parts[2] in {"sum", "dupes"}:
                values["metric_column"] = parts[1]
        if "metric_column" not in values:
            read_sql = finding.read_sql or ""
            for other in finding.differences:
                other_parts = other.metric.split(".")
                if (
                    len(other_parts) == 3
                    and other_parts[0] not in _NOT_TABLES
                    and other_parts[2] in {"sum", "dupes"}
                ):
                    if "metric_table" not in values:
                        values["metric_table"] = other_parts[0]
                    if "metric_column" not in values or (read_sql and other_parts[1] in read_sql):
                        values["metric_table"] = other_parts[0]
                        values["metric_column"] = other_parts[1]
    return {key: str(value) for key, value in values.items()}


def render(finding: Finding) -> dict[str, str]:
    """Fill the finding's template. Raises ValueError if the finding lacks a placeholder."""
    text = template(finding.bug_class)
    values = placeholders(finding)
    missing = sorted(names_in(text) - values.keys())
    if missing:
        raise ValueError(
            f"{finding.id}: the {finding.bug_class.value} explanation needs "
            f"{', '.join(missing)}, and this finding has no value for it"
        )
    return split(text.format_map(values))


def explanation(finding: Finding) -> str:
    """What happened, then why: the text for Finding.explanation."""
    parts = render(finding)
    return f"{parts['what']} {parts['why']}"


def split(text: str) -> dict[str, str]:
    """Cut a template into its title and sections, with the headings removed."""
    title = re.search(r"^# (.+)$", text, re.M)
    parts = {"title": title.group(1).strip() if title else ""}
    chunks = re.split(r"^## (.+)$", text, flags=re.M)
    for heading, body in zip(chunks[1::2], chunks[2::2], strict=True):
        key = SECTIONS.get(heading.strip())
        if key is None:
            raise ValueError(f"unknown section {heading!r}; use one of {list(SECTIONS)}")
        parts[key] = body.strip()
    return parts


def _show(value: int | float | list[int]) -> str:
    return ", ".join(str(v) for v in value) if isinstance(value, list) else str(value)
