"""Tests for the Claude Code skill (`skills/writeskew/SKILL.md`) and `docs/agents.md` (S4-D-02)."""

from __future__ import annotations

import re
from pathlib import Path

import yaml

from writeskew.core.models import BugClass

ROOT = Path(__file__).resolve().parents[2]
SKILL_PATH = ROOT / "skills" / "writeskew" / "SKILL.md"
AGENTS_DOC_PATH = ROOT / "docs" / "agents.md"


def test_skill_frontmatter_and_required_guidance() -> None:
    assert SKILL_PATH.is_file(), f"missing {SKILL_PATH}"
    text = SKILL_PATH.read_text(encoding="utf-8")

    match = re.match(r"^---\n(.*?)\n---\n", text, flags=re.S)
    assert match is not None, "SKILL.md must begin with YAML frontmatter"
    meta = yaml.safe_load(match.group(1))
    assert meta["name"] == "writeskew"
    assert isinstance(meta.get("description"), str) and meta["description"].strip()

    for tool in (
        "writeskew_scan",
        "writeskew_list_findings",
        "writeskew_get_finding",
        "writeskew_verify",
    ):
        assert tool in text

    for level in ("reproduced", "suspected", "fix_verified"):
        assert level in text

    for bug_class in BugClass:
        assert bug_class.value in text
        template_rel = f"src/writeskew/output/explain/{bug_class.value}.md"
        assert template_rel in text
        assert (ROOT / template_rel).is_file()

    assert "fix_verified" in text and "0 of 50 bursts" in text


def test_agents_doc_has_claude_and_cursor_setup_and_transcript() -> None:
    assert AGENTS_DOC_PATH.is_file(), f"missing {AGENTS_DOC_PATH}"
    text = AGENTS_DOC_PATH.read_text(encoding="utf-8")

    assert "Not built yet" not in text
    assert "claude mcp add writeskew -- writeskew mcp" in text
    assert ".mcp.json" in text
    assert ".cursor/mcp.json" in text
    assert "../skills/writeskew/SKILL.md" in text

    for tool in (
        "writeskew_scan",
        "writeskew_list_findings",
        "writeskew_get_finding",
        "writeskew_verify",
    ):
        assert tool in text

    assert "Human interventions:** `0`" in text
    assert "WS-001" in text and "WS-002" in text and "WS-003" in text
    assert "fix_verified" in text and "0 of 50 bursts" in text
