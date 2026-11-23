"""The docs site (task S4-E-01): config, navigation and the build hook."""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"


def config() -> dict:
    return yaml.safe_load((ROOT / "mkdocs.yml").read_text())


def nav_pages(items: list) -> list[str]:
    out: list[str] = []
    for item in items:
        value = next(iter(item.values())) if isinstance(item, dict) else item
        out += nav_pages(value) if isinstance(value, list) else [value]
    return out


def test_build_never_writes_into_the_landing_page() -> None:
    # MkDocs empties its output folder before a build. Its default, site/, is the landing page.
    site_dir = (ROOT / config().get("site_dir", "site")).resolve()
    assert site_dir != (ROOT / "site").resolve()
    assert not site_dir.is_relative_to(ROOT / "site")
    assert site_dir.is_relative_to(ROOT / "build"), "build/ is in .gitignore"


def test_main_nav_is_the_planned_one() -> None:
    top = [next(iter(i)) for i in config()["nav"]]
    assert top == [
        "Home",
        "Getting started",
        "How it works",
        "Reading a finding",
        "Safety",
        "CLI reference",
        "For AI agents",
        "RaceBench",
        "FAQ",
        "Contributing",
        "Project",
    ]


def test_every_nav_page_exists_and_every_adr_is_listed() -> None:
    pages = nav_pages(config()["nav"])
    for page in pages:
        assert (DOCS / page).is_file(), page
    adrs = sorted(p.relative_to(DOCS).as_posix() for p in (DOCS / "adr").glob("[0-9]*.md"))
    assert [a for a in adrs if not a.endswith("0000-template.md")] == sorted(
        p for p in pages if p.startswith("adr/")
    )


def test_theme_makes_no_requests_to_other_hosts() -> None:
    assert config()["theme"]["font"] is False  # Material would load Google Fonts
    css = (DOCS / "assets" / "docs.css").read_text()
    assert not re.search(r"url\(\s*['\"]?(https?:)?//", css)
    assert "@import" not in css


def hook():  # type: ignore[no-untyped-def]
    pytest.importorskip("mkdocs", reason="docs group: uv run --group docs pytest")
    path = DOCS / ".hooks" / "writeskew_docs.py"
    spec = importlib.util.spec_from_file_location("writeskew_docs", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["writeskew_docs"] = module
    spec.loader.exec_module(module)
    return module


def test_brand_files_come_from_design_and_site() -> None:
    for src in hook().BRAND_FILES.values():
        assert (ROOT / src).is_file(), src


def test_links_outside_docs_go_to_github() -> None:
    h = hook()
    text = "[models](../src/writeskew/core/models.py) [adr](adr/0003-burst-defaults.md#why) [x](#a)"
    out = h.relink(text, DOCS, DOCS)
    assert "(https://github.com/writeskew/writeskew/blob/main/src/writeskew/core/models.py)" in out
    assert "(adr/0003-burst-defaults.md#why)" in out
    assert "[x](#a)" in out
    # An included file links relative to itself; the page shows it from docs/.
    out = h.relink("[the plan](scrum/README.md) [arch](docs/architecture.md)", ROOT, DOCS)
    assert "(https://github.com/writeskew/writeskew/blob/main/scrum/README.md)" in out
    assert "(architecture.md)" in out


def test_cli_reference_lists_the_public_commands_and_marks_the_unbuilt_ones() -> None:
    md = hook().cli_reference()
    for name in ("scan", "show", "report", "doctor"):
        assert f"## `writeskew {name}`" in md
    assert "_inner" not in md
    assert "`--route`" in md
    scan = md.split("## `writeskew scan`")[1].split("\n## ")[0]
    assert "Not built yet" not in scan  # scan is built; only its --changed option is not


def test_fix_advice_comes_from_the_explanation_templates() -> None:
    # S4-E-02: the docs give the same fixes as the report, filled in.
    h = hook()
    md = h.explain_fix("limit_overrun", {"table": "books", "column": "stock", "read_line": "23"})
    assert "**Lock the row when you read it.**" in md
    assert "at line 23" in md and "{" not in md
    assert "IdempotencyKey" in h.explain_fix("retry_duplication", {})
    with pytest.raises(ValueError, match="metric_column"):
        h.explain_fix("lost_update", {"metric_table": "wallets", "read_line": "22"})


def test_every_explain_fix_on_the_pages_has_its_values() -> None:
    h = hook()
    for page in DOCS.glob("*.md"):
        for m in h.EXPLAIN_FIX.finditer(page.read_text()):
            values = dict(v.split("=", 1) for v in m["values"].split())
            h.explain_fix(m["cls"], values)  # raises if a placeholder has no value
