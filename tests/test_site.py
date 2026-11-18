"""The landing page (site/, task S3-E-01): shared tokens, no external requests, sound structure."""

from __future__ import annotations

import re
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"


class Page(HTMLParser):
    """Collects the tags and attributes the checks below need."""

    def __init__(self) -> None:
        super().__init__()
        self.tags: list[str] = []
        self.loads: list[str] = []  # URLs the browser fetches by itself
        self.html_lang: str | None = None
        self.description = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        self.tags.append(tag)
        if tag == "html":
            self.html_lang = a.get("lang")
        if tag == "meta" and a.get("name") == "description" and a.get("content"):
            self.description = True
        if tag in {"script", "img", "iframe", "source", "audio", "video"} and a.get("src"):
            self.loads.append(a["src"] or "")
        if tag == "link" and a.get("href") and a.get("rel") != "canonical":
            self.loads.append(a["href"] or "")


def page() -> Page:
    p = Page()
    p.feed((SITE / "index.html").read_text())
    return p


def test_site_tokens_are_the_design_tokens() -> None:
    # The site deploys from site/ alone, so it carries a copy. It must never drift.
    assert (SITE / "tokens.css").read_text() == (ROOT / "design" / "tokens.css").read_text()


def test_page_loads_nothing_from_another_host() -> None:
    loads = page().loads
    assert loads, "expected the stylesheets and icons"
    outside = [u for u in loads if re.match(r"^(https?:)?//", u)]
    assert outside == []
    css = (SITE / "styles.css").read_text()
    assert not re.search(r"url\(\s*['\"]?(https?:)?//", css)
    assert "@import" not in css


def test_every_local_file_the_page_loads_exists() -> None:
    for url in page().loads:
        assert (SITE / url).is_file(), url
    css = (SITE / "styles.css").read_text()
    for url in re.findall(r"url\(\"?([^\")]+)\"?\)", css):
        assert (SITE / url).is_file(), url


def test_page_structure() -> None:
    p = page()
    assert p.html_lang == "en"
    assert p.description
    assert p.tags.count("h1") == 1
    for landmark in ("header", "nav", "main", "footer"):
        assert landmark in p.tags, landmark


def test_name_is_lower_case() -> None:
    text = re.sub(r"<[^>]+>", " ", (SITE / "index.html").read_text())
    assert not re.search(r"\b(WriteSkew|Writeskew|WRITESKEW)\b", text)


def test_real_bursts_on_the_page_are_the_measured_ones() -> None:
    # S3-E-02: "no exaggeration". The strip under figure 2 must be the captured bursts.
    import json

    data = json.loads((ROOT / "design" / "brand" / "gen" / "data" / "race.json").read_text())
    html = (SITE / "index.html").read_text()
    label = re.search(r'aria-label="Orders in each of 10 real bursts: ([0-9, ]+)"', html)
    assert label, "the real-burst strip is missing"
    shown = [int(n) for n in label[1].split(", ")]
    assert shown == data["orders_per_burst"]
    columns = re.findall(
        r'<span class="cells">((?:<i></i>)*)</span><span class="n">(\d+)</span>', html
    )
    assert [(c.count("<i></i>"), int(n)) for c, n in columns] == [(n, n) for n in shown]
