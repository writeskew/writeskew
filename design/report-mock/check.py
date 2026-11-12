"""Check the report mock against the fixture (task S1-E-02).

    uv run python design/report-mock/check.py

Six checks, exit 1 if any fails:

1. Every element with a ``data-src`` attribute shows exactly the fixture value at that path
   (after the ``data-fmt`` formatting below). This is how "no invented numbers" is proved.
2. The tokens pasted into the page are identical to design/tokens.css.
3. Nothing in the file points outside it: no http(s) or protocol-relative URL, no src or
   href other than an in-page anchor, no @import, no url() other than data:.
4. The drawn cells count what the fixture counts: the burst cells and the order tally.
5. The fonts are embedded (every @font-face is a real base64 woff2) and the page stays small.
6. The timeline in the page is exactly what timeline.py makes from the fixture, its events are
   in time order, and the overlap rule and a five-buyer layout behave.

Paths: ``findings[0].rate.violations``. A bracket with a number is a list index (``[-1]`` is
the last); any other bracket is a dict key, for metric names with dots:
``findings[0].serial.metrics[orders.count]``. Paths that start with ``@`` are values the
report derives from the fixture: ``@exit_code`` (ScanReport.exit_code) and
``@readonly_routes`` (routes_total - routes_changing_data).
"""

from __future__ import annotations

import base64
import json
import re
import sys
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import timeline

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PAGE = HERE / "index.html"
FIXTURE = ROOT / "tests" / "fixtures" / "scan_report_bookshop.json"
TOKENS = ROOT / "design" / "tokens.css"
MAX_PAGE_BYTES = 150_000

VOID = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "source",
    "track",
    "wbr",
    "path",
    "circle",
}


class _Collect(HTMLParser):
    """Collect (data-src, data-fmt, text content) for every element that has data-src."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.depth = 0
        self.open: list[dict[str, Any]] = []
        self.found: list[dict[str, Any]] = []
        self.refs: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        for key in ("src", "href"):
            if a.get(key) is not None:
                self.refs.append(a[key] or "")
        if tag in VOID:
            return
        self.depth += 1
        if "data-src" in a:
            rec = {
                "src": a["data-src"],
                "fmt": a.get("data-fmt"),
                "depth": self.depth,
                "text": [],
                "line": self.getpos()[0],
            }
            self.open.append(rec)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        for key in ("src", "href"):
            if a.get(key) is not None:
                self.refs.append(a[key] or "")

    def handle_endtag(self, tag: str) -> None:
        if tag in VOID:
            return
        if self.open and self.open[-1]["depth"] == self.depth:
            self.found.append(self.open.pop())
        self.depth -= 1

    def handle_data(self, data: str) -> None:
        for rec in self.open:
            rec["text"].append(data)


_STEP = re.compile(r"\.?([A-Za-z_][\w]*)|\[([^\]]+)\]")


def resolve(report: dict[str, Any], path: str) -> Any:
    if path == "@exit_code":
        return 1 if any(f["level"] == "reproduced" for f in report["findings"]) else 0
    if path == "@readonly_routes":
        return report["routes_total"] - report["routes_changing_data"]
    value: Any = report
    pos = 0
    while pos < len(path):
        m = _STEP.match(path, pos)
        if not m:
            raise KeyError(f"bad path {path!r} at {pos}")
        name, bracket = m.groups()
        if name is not None:
            value = value[name]
        elif re.fullmatch(r"-?\d+", bracket):
            value = value[int(bracket)]
        else:
            value = value[bracket]
        pos = m.end()
    return value


def fmt(value: Any, how: str | None) -> str:
    if how is None:
        return str(value)
    if how == "len":
        return str(len(value))
    if how == "title":
        return str(value).replace("_", " ").capitalize()
    if how == "rupees":
        rupees, paise = divmod(int(value), 100)
        return f"₹{rupees:,}" + (f".{paise:02d}" if paise else "")
    if how == "utc":
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return f"{dt.day} {dt:%b %Y, %H:%M} UTC"
    if how == "list":
        return ", ".join(str(v) for v in value)
    if how == "delta":
        return str(value["burst"] - value["serial"])
    if how == "delta_rupees":
        return fmt(value["burst"] - value["serial"], "rupees")
    if how == "buyers":
        return str(len({e["request"] for e in value}))
    raise ValueError(f"unknown data-fmt {how!r}")


def _norm(text: str) -> str:
    return " ".join(text.split())


def check_fields(html: str, report: dict[str, Any]) -> tuple[list[str], int, list[str]]:
    p = _Collect()
    p.feed(html)
    errors: list[str] = []
    for rec in p.found:
        shown = _norm("".join(rec["text"]))
        try:
            want = _norm(fmt(resolve(report, rec["src"]), rec["fmt"]))
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            errors.append(f"line {rec['line']}: {rec['src']}: cannot resolve ({exc})")
            continue
        if shown != want:
            where = f"line {rec['line']}: {rec['src']}"
            errors.append(f"{where}: page shows {shown!r}, fixture {want!r}")
    if p.open:
        errors.append(f"unclosed data-src elements: {[r['src'] for r in p.open]}")
    return errors, len(p.found), p.refs


def check_tokens(html: str) -> list[str]:
    m = re.search(r"/\* tokens\.css: begin[^*]*\*/\n(.*?)\n/\* tokens\.css: end \*/", html, re.S)
    if not m:
        return ["tokens block markers not found"]
    if m.group(1).strip() != TOKENS.read_text().strip():
        return ["pasted tokens differ from design/tokens.css: paste them again"]
    return []


def check_offline(html: str, refs: list[str]) -> list[str]:
    errors = []
    for ref in refs:
        if not ref.startswith("#"):
            errors.append(f"src/href points outside the page: {ref!r}")
    for pattern, what in [
        (r"https?://", "an http(s) URL"),
        (r"""["'(]\s*//[^/\s]""", "a protocol-relative URL"),
        (r"@import", "an @import"),
        (r"url\(\s*['\"]?(?!data:)", "a url() that is not data:"),
    ]:
        for m in re.finditer(pattern, html):
            line = html.count("\n", 0, m.start()) + 1
            errors.append(f"line {line}: {what}")
    return errors


def _count(html: str, ol_class: str, li_class: str) -> int:
    m = re.search(rf'<ol class="{ol_class}"[^>]*>(.*?)</ol>', html, re.S)
    return len(re.findall(rf'<li class="{li_class}">', m.group(1))) if m else -1


def check_cells(html: str, report: dict[str, Any]) -> list[str]:
    f = report["findings"][0]
    orders = f["differences"][0]
    want = {
        ("cells", "broke"): f["rate"]["violations"],
        ("cells", "held"): f["rate"]["bursts"] - f["rate"]["violations"],
        ("tally", "ok"): orders["serial"],
        ("tally", "broke"): orders["burst"] - orders["serial"],
    }
    return [
        f"{ol} cells of class {li}: page has {_count(html, ol, li)}, fixture says {n}"
        for (ol, li), n in want.items()
        if _count(html, ol, li) != n
    ]


def check_fonts(html: str) -> list[str]:
    faces = re.findall(r"@font-face\{[^}]*\}", html)
    if not faces:
        return ["no @font-face: run design/report-mock/fonts.py"]
    errors = []
    for rule in faces:
        m = re.search(r"url\(data:font/woff2;base64,([A-Za-z0-9+/=]+)\)", rule)
        if not m or base64.b64decode(m.group(1))[:4] != b"wOF2":
            errors.append(f"not an embedded woff2: {rule[:70]}")
    size = len(html.encode())
    if size > MAX_PAGE_BYTES:
        errors.append(f"page is {size} bytes, the budget is {MAX_PAGE_BYTES}")
    return errors


def _five_buyers() -> list[dict[str, Any]]:
    """Invented times, to exercise the layout only. Never shown as a result."""
    events = []
    for request in range(5):
        t = request * 0.5
        for offset, action in [(0.0, "read"), (1.0, "write"), (1.5, "commit"), (2.0, "response")]:
            events.append(
                {"t_ms": t + offset, "request": request, "action": action, "detail": action}
            )
    return events


def check_timeline(html: str, report: dict[str, Any]) -> list[str]:
    finding = report["findings"][0]
    errors = []
    fragment = timeline.render(finding["timeline"], finding["n"])
    if timeline.splice(html, fragment) != html:
        errors.append("the timeline differs from the fixture: run design/report-mock/timeline.py")
    moments = [float(t) for t in re.findall(r'class="ev [^"]*" style="--t:([\d.]+);', html)]
    if not moments or moments != sorted(moments):
        errors.append("timeline events are not in time order")
    if timeline.overlaps([(0.0, 2.4), (0.12, 2.61)]) != [(0.12, 2.4)]:
        errors.append("overlap of two windows is wrong")
    if timeline.overlaps([(0.0, 1.0), (2.0, 3.0)]):
        errors.append("two windows that do not touch must have no overlap")
    five = timeline.render(_five_buyers(), 20)
    for name in "ABCDE":
        if f'<span class="tl-name" style="--lane:{ord(name) - 65}">Buyer {name}</span>' not in five:
            errors.append(f"five buyers: no lane for Buyer {name}")
    return errors


def main() -> int:
    html = PAGE.read_text()
    report = json.loads(FIXTURE.read_text())
    field_errors, n, refs = check_fields(html, report)
    errors = (
        field_errors
        + check_tokens(html)
        + check_offline(html, refs)
        + check_cells(html, report)
        + check_fonts(html)
        + check_timeline(html, report)
    )
    for e in errors:
        print("FAIL", e)
    if errors:
        return 1
    print(f"OK  {n} values match {FIXTURE.relative_to(ROOT)}")
    print("OK  tokens identical to design/tokens.css")
    print("OK  no reference outside the file")
    print("OK  drawn cells match the fixture counts")
    print(f"OK  fonts embedded, page is {len(html.encode())} bytes")
    print("OK  timeline matches the fixture, in time order; overlap and five lanes behave")
    return 0


if __name__ == "__main__":
    sys.exit(main())
