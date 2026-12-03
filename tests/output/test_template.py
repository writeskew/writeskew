"""The HTML report template (S2-E-03): renders a ScanReport, is one file, matches the mock."""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path
from types import ModuleType

import pytest
from jinja2 import Environment, FileSystemLoader, StrictUndefined

from writeskew.core.models import EvidenceLevel, Finding, Rate, ScanReport, TimelineEvent
from writeskew.output.explain import explanation

ROOT = Path(__file__).resolve().parents[2]
TEMPLATES = ROOT / "src" / "writeskew" / "output" / "report" / "templates"
FIXTURE = ROOT / "tests" / "fixtures" / "scan_report_bookshop.json"
MOCK = ROOT / "design" / "report-mock"


def load_timeline_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("report_mock_timeline", MOCK / "timeline.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look the module up while it loads
    spec.loader.exec_module(module)
    return module


timeline_py = load_timeline_module()


def render(report: ScanReport) -> str:
    env = Environment(
        loader=FileSystemLoader(TEMPLATES), autoescape=True, undefined=StrictUndefined
    )
    return env.get_template("report.html.j2").render(report=report)


@pytest.fixture
def report() -> ScanReport:
    return ScanReport.model_validate_json(FIXTURE.read_text(encoding="utf-8"))


def visible_text(html: str) -> str:
    """The words a reader sees: the body, without tags, scripts or the screen-reader line."""
    body = html[html.index("<body>") :]
    body = re.sub(r"<script>.*?</script>", " ", body, flags=re.S)
    body = re.sub(r"<!--.*?-->", " ", body, flags=re.S)
    body = re.sub(r"</?span\b[^>]*>", "", body)  # the mock wraps single values in spans
    return " ".join(re.sub(r"<[^>]+>", " ", body).split())


def block(html: str, tag: str) -> str:
    return re.search(rf"<{tag}>.*?</{tag}>", html, re.S).group(0)  # type: ignore[union-attr]


def figure(html: str) -> str:
    found = re.search(r'<figure class="timeline".*?</figure>', html, re.S)
    assert found
    return re.sub(r">\s+<", "><", found.group(0)).strip()


def with_finding(report: ScanReport, **changes: object) -> ScanReport:
    finding = report.findings[0].model_copy(update=changes)
    return report.model_copy(update={"findings": [finding]})


def events(rows: list[tuple[float, int, str, str]]) -> list[TimelineEvent]:
    site = {"file": "app/checkout.py", "line": 23, "function": "checkout"}
    return [
        TimelineEvent.model_validate(
            {
                "t_ms": t,
                "request": request,
                "action": action,
                "detail": detail,
                "call_site": site if action in ("read", "write") else None,
            }
        )
        for t, request, action, detail in rows
    ]


def test_headline_rate_and_both_code_lines_appear(report: ScanReport) -> None:
    text = visible_text(render(report))
    assert "1 copy in stock, 20 buyers at once." in text
    assert "One at a time: 1 order." in text
    assert "At once: 14 orders." in text
    assert "9 of 10" in text
    assert "app/checkout.py:23" in text
    assert "app/checkout.py:37" in text


def test_the_reader_sees_the_same_words_as_the_mock(report: ScanReport) -> None:
    mock = (MOCK / "index.html").read_text(encoding="utf-8")
    assert visible_text(render(report)) == visible_text(mock)


def test_nothing_is_loaded_from_outside(report: ScanReport) -> None:
    html = render(report)
    assert not re.search(r"https?://", html)
    assert not re.search(r"""["'(]\s*//[^/\s]""", html)
    assert "@import" not in html
    assert not re.search(r"url\(\s*['\"]?(?!data:)", html)
    assert not re.search(r"<(link|iframe|img)\b", html)
    assert all(ref.startswith("#") for ref in re.findall(r'\b(?:src|href)="([^"]*)"', html))


def test_style_and_script_are_the_mocks(report: ScanReport) -> None:
    html = render(report)
    mock = (MOCK / "index.html").read_text(encoding="utf-8")
    assert block(html, "style") == block(mock, "style")
    assert block(html, "script") == block(mock, "script")


def test_timeline_is_the_one_timeline_py_makes(report: ScanReport) -> None:
    finding = report.findings[0]
    raw = [e.model_dump() for e in finding.timeline]
    assert figure(render(report)) == figure(timeline_py.render(raw))


@pytest.mark.parametrize(
    "rows",
    [
        pytest.param(
            [
                (t + i * 0.4, i, action, detail)
                for i in range(5)
                for t, action, detail in [
                    (0.0, "read", "reads stock = 1"),
                    (1.1, "write", f"writes stock = 0, adds order {i + 1}"),
                    (1.5, "commit", "commits"),
                    (2.0, "response", "201 Created"),
                ]
            ],
            id="five-buyers",
        ),
        pytest.param(
            [(0.0, 0, "read", "reads"), (1.0, 0, "commit", "commits")],
            id="one-buyer-no-overlap",
        ),
        pytest.param(
            [
                (0.0, 0, "read", "reads a long value here"),
                (0.01, 0, "write", "writes a long value here"),
                (0.02, 0, "commit", "commits"),
                (0.021, 0, "response", "201 Created"),
                (0.0, 1, "read", "reads a long value here"),
                (0.02, 1, "commit", "commits"),
            ],
            id="labels-with-no-room",
        ),
        pytest.param(
            [
                (10.0, 0, "read", "r"),
                (300.0, 1, "read", "r"),
                (250.0, 0, "commit", "c"),
                (450.0, 1, "commit", "c"),
            ],
            id="hundreds-of-ms",
        ),
    ],
)
def test_timeline_layout_matches_python_for_other_data(
    report: ScanReport, rows: list[tuple[float, int, str, str]]
) -> None:
    timeline = events(rows)
    html = render(with_finding(report, timeline=timeline))
    raw = [e.model_dump() for e in timeline]
    assert figure(html) == figure(timeline_py.render(raw))


def test_a_clean_scan_passes_and_the_cell_is_whole(report: ScanReport) -> None:
    html = render(report.model_copy(update={"findings": [], "passed": ["POST /checkout"]}))
    text = visible_text(html)
    assert "exit 0" in text
    assert "0 races found" in text
    assert "Nothing to fix. This is what writeskew checked:" in text
    assert "POST /checkout" in text
    assert '<svg class="break"' not in html


@pytest.mark.parametrize("bug_class", ["duplicate_creation", "lost_update", "retry_duplication"])
def test_every_bug_class_has_its_own_fix(report: ScanReport, bug_class: str) -> None:
    html = render(with_finding(report, bug_class=bug_class))
    assert bug_class in visible_text(html)
    assert (
        "Lock the row when you read it. Add FOR UPDATE to the read at line 23. The next buyer"
        not in visible_text(html)
    )


@pytest.mark.parametrize(
    ("level", "word", "means", "code"),
    [
        (EvidenceLevel.SUSPECTED, "Suspected", "a note, never fails the build", 0),
        (EvidenceLevel.FIX_VERIFIED, "Fix verified", "passes", 0),
    ],
)
def test_the_other_evidence_levels(
    report: ScanReport, level: EvidenceLevel, word: str, means: str, code: int
) -> None:
    html = render(with_finding(report, level=level, rate=Rate(violations=0, bursts=50)))
    text = visible_text(html)
    assert f"{word} {means}" in text
    assert f"exit {code}" in text
    assert '<svg class="break"' not in html


def test_optional_fields_can_be_missing(report: ScanReport) -> None:
    html = render(
        with_finding(
            report,
            read_site=None,
            write_site=None,
            read_sql=None,
            write_sql=None,
            smallest_n=None,
            boundary=[],
            timeline=[],
            explanation="",
            test_path=None,
        )
    )
    assert "Where the bug is" not in html
    assert '<figure class="timeline"' not in html
    assert "The failing test" not in html


def test_app_text_is_escaped(report: ScanReport) -> None:
    app = report.app.model_copy(update={"name": "<script>alert(1)</script>"})
    html = render(report.model_copy(update={"app": app}))
    assert "<script>alert(1)" not in html
    assert "&lt;script&gt;alert(1)" in html


def test_two_findings_do_not_share_ids(report: ScanReport) -> None:
    second: Finding = report.findings[0].model_copy(update={"id": "WS-002"})
    html = render(report.model_copy(update={"findings": [report.findings[0], second]}))
    ids = re.findall(r'\bid="([^"]+)"', html)
    assert len(ids) == len(set(ids))
    assert 'id="ws-002"' in html


def test_a_clean_scan_with_no_targets_says_there_was_nothing_to_send(report: ScanReport) -> None:
    text = visible_text(render(report.model_copy(update={"findings": [], "targets": 0})))
    assert "nothing to send at once" in text
    assert "No route needed a burst" in text
    assert "has the finding above" not in text


def test_the_findings_table_does_not_reuse_the_timeline_event_class(report: ScanReport) -> None:
    # The timeline places every `.ev` absolutely on wide screens: a table cell with that
    # class collapsed to zero width and its text ran into the next column.
    html = render(report)
    table = re.search(r'<table class="index">.*?</table>', html, re.S)
    assert table
    assert not re.search(r'class="[^"]*\bev\b', table.group(0))


def test_no_aria_label_on_elements_without_a_role(report: ScanReport) -> None:
    html = render(report)
    assert not re.search(r"<(div|span)\b(?![^>]*\brole=)[^>]*\baria-label=", html)


def test_regions_of_two_findings_have_different_names(report: ScanReport) -> None:
    second = report.findings[0].model_copy(update={"id": "WS-002"})
    html = render(report.model_copy(update={"findings": [report.findings[0], second]}))
    labels = re.findall(r'<section class="[^"]*" aria-labelledby="([^"]+)"', html)
    assert labels and len(labels) == len(set(labels))
    assert 'aria-labelledby="ws-002-id ws-002-where"' in html


def test_the_report_never_gives_the_detection_size_for_the_impact_burst(
    report: ScanReport,
) -> None:
    # Finding.n is the size of the small detection bursts. The difference and the timeline come
    # from the impact burst (20 requests by default), so "both buyers in the burst" and "2 requests
    # at once ... ends at 12" were wrong.
    page = with_finding(report, n=2)
    finding = page.findings[0]
    finding.explanation = explanation(finding)
    text = visible_text(render(page))
    assert "Showing 2 buyers from the burst." in text
    assert "both buyers in the burst" not in text
    assert "2 requests at once" not in text
    assert "2 different users" not in text and "2 requests from one user" not in text
