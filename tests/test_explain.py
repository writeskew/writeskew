"""The explanation templates (S1-E-03): structure, placeholders, writing rules, WS-001 text."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from writeskew.core.models import (
    BugClass,
    Difference,
    Finding,
    IdentityMode,
    NormalizedState,
)
from writeskew.output import explain

ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "src" / "writeskew" / "output" / "explain" / "README.md"
WS001 = Finding.model_validate_json((ROOT / "tests/fixtures/finding_ws001.json").read_text())

AVOID = re.compile(
    r"\b(concurren\w*|simultaneous\w*|parallel|atomic\w*|TOCTOU|mutex|semaphore|thread\w*"
    r"|isolation|serializable|MVCC|idempotent|persist\w*)\b",
    re.I,
)
MAX_WORDS = 22


def _sentences(text: str) -> list[str]:
    """Split prose at a full stop followed by a space; code spans keep their dots."""
    prose = re.sub(r"```.*?```", "", text, flags=re.S)
    prose = re.sub(r"^- \*\*(.+?)\*\*", r"\1", prose, flags=re.M)
    return [s for s in re.split(r"(?<=[.!?])\s+", prose.strip()) if s]


def _as(bug_class: BugClass, metric: str, serial: int, burst: int, **extra: object) -> Finding:
    """WS-001 turned into another class, with the difference that class would show."""
    diff = Difference(metric=metric, serial=serial, burst=burst)
    return WS001.model_copy(
        update={
            "bug_class": bug_class,
            "differences": [diff],
            "serial": NormalizedState(metrics={metric: serial}),
            "worst_burst": NormalizedState(metrics={metric: burst}),
            **extra,
        }
    )


EXAMPLES = {
    BugClass.LIMIT_OVERRUN: WS001,
    BugClass.DUPLICATE_CREATION: _as(
        BugClass.DUPLICATE_CREATION, "users.email.dupes", 0, 4, boundary=[]
    ),
    BugClass.LOST_UPDATE: _as(BugClass.LOST_UPDATE, "wallets.balance.sum", 200, 150, boundary=[]),
    BugClass.RETRY_DUPLICATION: _as(
        BugClass.RETRY_DUPLICATION,
        "stub.payments.calls",
        1,
        2,
        boundary=[],
        identity=IdentityMode.SAME_USER,
    ),
}


@pytest.mark.parametrize("bug_class", list(BugClass))
def test_every_class_has_a_template_with_the_four_sections(bug_class: BugClass) -> None:
    text = explain.template(bug_class)
    assert re.match(r"# [^\n]+: [^\n]+\n", text), "title: '# <Class name>: <plain name>'"
    assert re.findall(r"^## (.+)$", text, re.M) == list(explain.SECTIONS)
    example = explain.split(text)["example"]
    code = re.findall(r"```python\n(.*?)```", example, re.S)
    assert len(code) == 1 and len(code[0].strip().splitlines()) == 1, "one line of code"


def test_every_placeholder_is_a_finding_field_and_listed_in_the_readme() -> None:
    readme = README.read_text()
    listed = set(re.findall(r"^\| `\{(\w+)\}` \| `([\w\[\]0-9.]+)", readme, re.M))
    listed_names = {name for name, _ in listed}
    for name, field in listed:
        root = re.match(r"\w+", field).group(0)  # type: ignore[union-attr]
        assert root in Finding.model_fields, f"README maps {{{name}}} to unknown field {field}"
    assert listed_names == set(explain.PLACEHOLDERS)
    for bug_class in BugClass:
        used = explain.names_in(explain.template(bug_class))
        assert used <= set(explain.PLACEHOLDERS), f"{bug_class}: {used - set(explain.PLACEHOLDERS)}"


@pytest.mark.parametrize("bug_class", list(BugClass))
def test_each_template_fills_and_keeps_the_writing_rules(bug_class: BugClass) -> None:
    parts = explain.render(EXAMPLES[bug_class])
    for key, text in parts.items():
        assert "{" not in text and "}" not in text, f"{key}: unfilled placeholder"
    assert len(_sentences(parts["what"])) <= 3, parts["what"]
    assert len(_sentences(parts["why"])) == 2, parts["why"]
    assert "race window" in parts["why"]
    for key in ("what", "why", "fix"):
        for sentence in _sentences(parts[key]):
            words = len(sentence.split())
            assert words <= MAX_WORDS, f"{bug_class} {key}: {words} words: {sentence}"
    full = explain.template(bug_class)
    assert not AVOID.findall(re.sub(r"`[^`]*`", "", full)), AVOID.findall(full)


def test_ws001_filled_by_hand() -> None:
    assert explain.explanation(WS001) == (
        "Request A and request B both read `books.stock = 1` before either one saves. "
        "Each one sees enough, so each one goes ahead. "
        "When they arrive together, `orders.count` ends at 14, not 1. "
        "Between the read at line 23 and the save at line 37, other requests still see the "
        "old `stock`. That gap is the race window, and every request in it passes the check."
    )
    fix = explain.render(WS001)["fix"]
    assert "`FOR UPDATE` to the read at line 23" in fix
    assert "`stock = stock - amount` with `WHERE stock >= amount`" in fix


def test_other_classes_name_the_column_from_the_metric() -> None:
    dup = explain.render(EXAMPLES[BugClass.DUPLICATE_CREATION])
    assert 'UniqueConstraint("email")' in dup["example"]
    assert "`users.email`" in dup["fix"]
    lost = explain.render(EXAMPLES[BugClass.LOST_UPDATE])
    assert "row.balance = Row.balance + amount" in lost["example"]
    assert "ends at 150, not 200" in lost["what"]


def test_a_missing_value_raises_instead_of_printing_a_placeholder() -> None:
    no_boundary = WS001.model_copy(update={"boundary": []})
    with pytest.raises(ValueError, match="column, limit, table"):
        explain.render(no_boundary)


def test_lists_print_as_comma_separated_values() -> None:
    finding = _as(BugClass.RETRY_DUPLICATION, "response.codes", 0, 0, boundary=[])
    finding.differences = [Difference(metric="response.codes", serial=[201], burst=[201, 409])]
    values = explain.placeholders(finding)
    assert values["serial"] == "201" and values["burst"] == "201, 409"
    assert "metric_table" not in values


def test_templates_ship_inside_the_package() -> None:
    names = {p.name for p in Path(explain.__file__).parent.glob("*.md")}
    assert {f"{c.value}.md" for c in BugClass} <= names


def test_duplicate_creation_finds_column_when_count_diff_is_first() -> None:
    finding = WS001.model_copy(
        update={
            "id": "WS-002",
            "route": "POST /signup",
            "bug_class": BugClass.DUPLICATE_CREATION,
            "boundary": [],
            "read_sql": "SELECT id FROM users WHERE email = %(email)s",
            "write_sql": "INSERT INTO users (name, email) VALUES (%(name)s, %(email)s)",
            "differences": [
                Difference(metric="users.count", serial=51, burst=53),
                Difference(metric="users.name.dupes", serial=0, burst=2),
                Difference(metric="users.email.dupes", serial=0, burst=2),
            ],
        }
    )
    text = explain.explanation(finding)
    assert "`users.count` ends at 53, not 51" in text
    assert "`users.email`" in explain.render(finding)["fix"]
