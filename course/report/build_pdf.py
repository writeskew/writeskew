"""Assemble the 8-section writeskew CCA report into print HTML and export PDF.

Usage:
    uv run --group docs python course/report/build_pdf.py
    uv run --group docs python course/report/build_pdf.py --html-only /tmp/cca-report.html
"""

from __future__ import annotations

import argparse
import base64
import html
import os
import re
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
REPORT_DIR = Path(__file__).resolve().parent
PLANNING_DIR = REPO_ROOT / "course" / "planning"
EVIDENCE_DIR = REPO_ROOT / "course" / "evidence"
FONTS_DIR = REPO_ROOT / "site" / "fonts"
LOCKUP_SVG = REPO_ROOT / "design" / "brand" / "lockup.svg"
DEFAULT_OUTPUT_PDF = REPORT_DIR / "writeskew-cca-report.pdf"

GITHUB_REPO_URL = "https://github.com/writeskew/writeskew"
JIRA_BOARD_URL = "https://smrafi405.atlassian.net/jira/software/projects/SKEW/boards/1"

CHROME_CANDIDATES = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "google-chrome",
    "chromium",
)

# Maps source Markdown paths (relative to REPO_ROOT) to internal HTML anchors.
SECTION_ANCHORS: dict[str, str] = {
    "course/report/01-introduction.md": "sec-1",
    "course/report/02-requirements.md": "sec-2",
    "course/report/03-process-model.md": "sec-3",
    "course/planning/wbs.md": "sec-4-1",
    "course/planning/risk-register.md": "sec-4-3",
    "course/planning/responsibility-matrix.md": "sec-4-4",
    "course/report/05a-dfd.md": "sec-5a",
    "course/report/05b-data-dictionary.md": "sec-5b",
    "course/report/05c-sequence.md": "sec-5c",
    "course/report/05d-architecture.md": "sec-5d",
    "course/report/05e-consistency-review.md": "sec-5e",
    "course/report/06-tools.md": "sec-6",
    "course/report/07-ethics.md": "sec-7",
    "course/report/08-conclusion.md": "sec-8",
}

FIGURE_ANCHORS: dict[str, str] = {
    "course/diagrams/process-model.png": "fig-3-1",
    "course/planning/wbs.png": "fig-4-1",
    "course/planning/gantt.png": "fig-4-2",
    "course/diagrams/dfd-level-0.png": "fig-5-1",
    "course/diagrams/dfd-level-1.png": "fig-5-2",
    "course/diagrams/dfd-level-2.png": "fig-5-3",
    "course/diagrams/sequence-scan.png": "fig-5-3a",
    "course/diagrams/state-finding.png": "fig-5-3b",
    "course/diagrams/architecture.png": "fig-5-4",
    "course/evidence/jira-board.png": "fig-6-1",
    "course/evidence/jira-backlog.png": "fig-6-2",
    "course/evidence/jira-timeline.png": "fig-6-3",
    "course/evidence/jira-sprint-2-burndown.png": "fig-6-4",
    "course/evidence/jira-sprint-3-burndown.png": "fig-6-5",
    "course/evidence/jira-sprint-report.png": "fig-6-6",
    "course/evidence/github-repo-home.png": "fig-6-7",
    "course/evidence/github-tree.png": "fig-6-8",
    "course/evidence/github-commits.png": "fig-6-9",
    "course/evidence/github-reviewed-pr.png": "fig-6-10",
    "course/evidence/github-ci-checks.png": "fig-6-11",
}

LIST_OF_FIGURES: list[tuple[str, str, str]] = [
    ("Figure 3.1", "writeskew Scrum Process Model (v0.1)", "fig-3-1"),
    ("Figure 4.1", "writeskew v0.1 Work Breakdown Structure (WBS)", "fig-4-1"),
    ("Figure 4.2", "writeskew v0.1 Gantt Project Schedule (1 Nov – 6 Dec 2026)", "fig-4-2"),
    ("Figure 5.1", "writeskew DFD Level 0: System Context Diagram (v0.1)", "fig-5-1"),
    ("Figure 5.2", "writeskew DFD Level 1: Scan Pipeline Architecture (v0.1)", "fig-5-2"),
    ("Figure 5.3", "writeskew DFD Level 2: Discovery Decomposition (Process 1.0)", "fig-5-3"),
    ("Figure 5.3a", "writeskew scan: Transaction Sequence & Alternative Flows", "fig-5-3a"),
    ("Figure 5.3b", "writeskew Finding Lifecycle & State Transitions", "fig-5-3b"),
    ("Figure 5.4", "writeskew Architecture and Deployment Model (v0.1)", "fig-5-4"),
    ("Figure 6.1", "The Jira board for Sprint 5 (To Do, In Progress, In Review, Done)", "fig-6-1"),
    ("Figure 6.2", "The Jira backlog: five sprints and stretch tasks", "fig-6-2"),
    ("Figure 6.3", "The Jira Timeline view (Gantt chart by lane epic)", "fig-6-3"),
    ("Figure 6.4", "Sprint 2 burndown chart", "fig-6-4"),
    ("Figure 6.5", "Sprint 3 burndown chart", "fig-6-5"),
    ("Figure 6.6", "Sprint 3 report: completed and not-completed issues", "fig-6-6"),
    ("Figure 6.7", "The GitHub repository home page", "fig-6-7"),
    ("Figure 6.8", "The GitHub repository folder tree", "fig-6-8"),
    ("Figure 6.9", "The commit history of main in late November", "fig-6-9"),
    ("Figure 6.10", "A reviewed pull request on GitHub", "fig-6-10"),
    ("Figure 6.11", "The eight CI checks on a pull request, all passing", "fig-6-11"),
]

TOC_ITEMS: list[tuple[str, str, int]] = [
    ("1. Introduction", "sec-1", 1),
    ("2. Requirements and Traceability", "sec-2", 1),
    ("3. Process Model", "sec-3", 1),
    ("4. Project Planning & Scheduling", "sec-4", 1),
    ("4.1 Work Breakdown Structure (WBS)", "sec-4-1", 2),
    ("4.2 Project Schedule (Gantt Chart)", "sec-4-2", 2),
    ("4.3 Project Risk Register", "sec-4-3", 2),
    ("4.4 RACI Responsibility Assignment Matrix", "sec-4-4", 2),
    ("5. System Design Models", "sec-5", 1),
    ("5.1 Data Flow Diagrams (DFD Level 0, 1, and 2)", "sec-5a", 2),
    ("5.2 Data Dictionary", "sec-5b", 2),
    ("5.3 Sequence Diagram and Finding State Transitions", "sec-5c", 2),
    ("5.4 System Architecture and Deployment Model", "sec-5d", 2),
    ("5.5 Consistency Review", "sec-5e", 2),
    ("6. Tools, Collaboration and Contribution Evidence", "sec-6", 1),
    ("7. Ethics, Safety, Licensing, and Professional Responsibility", "sec-7", 1),
    ("8. Conclusion, Limitations, and References", "sec-8", 1),
]

LINK_RE = re.compile(r"(!?)\[([^\]]*)\]\(([^)]+)\)")
CODE_SPAN_RE = re.compile(r"(```[\s\S]*?```|`[^`\n]+`)")
MATH_RE = re.compile(r"\$([^$\n]+)\$")


@dataclass(frozen=True)
class TeamMember:
    name: str
    github: str
    roles: str
    lanes: str


TEAM_MEMBERS: tuple[TeamMember, ...] = (
    TeamMember(
        name="Shaik Mohammed Mustaqeem Rafi",
        github="@Mustaqeem-Rafi",
        roles="Product Owner, Maintainer",
        lanes="Lane C (Execution & Oracle), Lane D (Output & Agents)",
    ),
    TeamMember(
        name="Tejas",
        github="@theo-73",
        roles="Maintainer",
        lanes="Lane A (Discovery)",
    ),
    TeamMember(
        name="Pawan",
        github="@Pawanrudupa",
        roles="Maintainer, Held-Out Author",
        lanes="Lane B (Sandbox, CI & RaceBench)",
    ),
    TeamMember(
        name="Javeria Taj",
        github="@Javeria-taj",
        roles="Lead Designer, Maintainer",
        lanes="Lane E (Experience)",
    ),
)


def _data_uri(path: Path, mime: str) -> str:
    payload = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{payload}"


def _convert_inline_math(text: str) -> str:
    """Replace LaTeX inline $...$ outside code spans with plain HTML entities."""

    def _replace_math(match: re.Match[str]) -> str:
        expr = match.group(1)
        expr = (
            expr.replace(r"\ge", "≥")
            .replace(r"\le", "≤")
            .replace(r"\times", "×")
            .replace(r"\mu", "μ")
            .replace(r"\%", "%")
            .strip()
        )
        if expr in {"N", "P", "I"}:
            return f"<em>{expr}</em>"
        expr = re.sub(r"\b([NPI])\b", r"<em>\1</em>", expr)
        return expr

    parts = CODE_SPAN_RE.split(text)
    for i in range(0, len(parts), 2):
        parts[i] = MATH_RE.sub(_replace_math, parts[i])
    return "".join(parts)


def _rewrite_links(text: str, source_file: Path) -> str:
    """Embed local images as data URIs and rewrite relative links deterministically."""

    def _replace(match: re.Match[str]) -> str:
        is_img, label, target = match.groups()
        if target.startswith(("http://", "https://", "mailto:", "#")):
            return match.group(0)

        clean_target, _, fragment = target.partition("#")
        if not clean_target:
            return match.group(0)

        resolved = (source_file.parent / clean_target).resolve()
        if not resolved.exists():
            raise ValueError(f"Broken relative link in {source_file}: {target!r} -> {resolved}")

        rel_posix = resolved.relative_to(REPO_ROOT.resolve()).as_posix()

        if is_img:
            if resolved.suffix.lower() != ".png":
                raise ValueError(f"Unsupported image format in {source_file}: {target!r}")
            uri = _data_uri(resolved, "image/png")
            fig_id = FIGURE_ANCHORS.get(rel_posix, "")
            id_attr = f' id="{fig_id}"' if fig_id else ""
            alt_attr = html.escape(label, quote=True)
            return f'<img{id_attr} src="{uri}" alt="{alt_attr}" class="report-figure" />'

        if rel_posix in SECTION_ANCHORS:
            return f"[{label}](#{SECTION_ANCHORS[rel_posix]})"

        if rel_posix in FIGURE_ANCHORS:
            return f"[{label}](#{FIGURE_ANCHORS[rel_posix]})"

        kind = "tree" if resolved.is_dir() else "blob"
        suffix = f"#{fragment}" if fragment else ""
        return f"[{label}]({GITHUB_REPO_URL}/{kind}/main/{rel_posix}{suffix})"

    return LINK_RE.sub(_replace, text)


def _strip_first_h1(md_text: str) -> str:
    lines = md_text.splitlines()
    for idx, line in enumerate(lines):
        if line.startswith("# "):
            del lines[idx]
            if idx < len(lines) and not lines[idx].strip():
                del lines[idx]
            break
    return "\n".join(lines)


def _shift_headings(md_text: str, delta: int) -> str:
    """Shift ATX headings outside fenced code blocks down by `delta` levels."""
    in_fence = False
    out: list[str] = []
    for line in md_text.splitlines():
        stripped = line.lstrip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            out.append(line)
            continue
        if not in_fence and re.match(r"^#{1,5}\s", line):
            hashes, rest = line.split(" ", 1)
            new_level = min(6, len(hashes) + delta)
            out.append(f"{'#' * new_level} {rest}")
        else:
            out.append(line)
    return "\n".join(out)


def _render_md(md_text: str, source_file: Path) -> str:
    import markdown

    prepared = _convert_inline_math(_rewrite_links(md_text, source_file))
    return markdown.markdown(
        prepared,
        extensions=["tables", "fenced_code", "sane_lists"],
    )


def _section_4_html() -> str:
    """Build Section 4 from course/planning/{wbs,gantt,risk-register,responsibility-matrix}."""
    wbs_img = _data_uri(PLANNING_DIR / "wbs.png", "image/png")
    gantt_img = _data_uri(PLANNING_DIR / "gantt.png", "image/png")
    wbs_source = f"{GITHUB_REPO_URL}/blob/main/course/planning/wbs.drawio"
    gantt_source = f"{GITHUB_REPO_URL}/blob/main/course/planning/gantt.drawio"

    wbs_md = _strip_first_h1((PLANNING_DIR / "wbs.md").read_text(encoding="utf-8"))
    wbs_body = _render_md(wbs_md, PLANNING_DIR / "wbs.md")

    risk_md = _shift_headings(
        _strip_first_h1((PLANNING_DIR / "risk-register.md").read_text(encoding="utf-8")),
        delta=1,
    )
    risk_body = _render_md(risk_md, PLANNING_DIR / "risk-register.md")

    raci_md = _shift_headings(
        _strip_first_h1((PLANNING_DIR / "responsibility-matrix.md").read_text(encoding="utf-8")),
        delta=1,
    )
    raci_body = _render_md(raci_md, PLANNING_DIR / "responsibility-matrix.md")

    return f"""
<section id="sec-4" class="report-section">
  <h1>4. Project Planning &amp; Scheduling</h1>

  <div id="sec-4-1" class="subsection">
    <h2>4.1 Work Breakdown Structure (WBS)</h2>
    <figure id="fig-4-1">
      <img src="{wbs_img}"
           alt="Figure 4.1 — writeskew v0.1 Work Breakdown Structure (WBS)"
           class="report-figure" />
      <figcaption><em>Figure 4.1 — writeskew v0.1 Work Breakdown Structure (WBS):
        97 scheduled tasks across 29 work packages, exported from
        <a href="{wbs_source}">wbs.drawio</a>.</em></figcaption>
    </figure>
    {wbs_body}
  </div>

  <div id="sec-4-2" class="subsection">
    <h2>4.2 Project Schedule (Gantt Chart)</h2>
    <figure id="fig-4-2">
      <img src="{gantt_img}"
           alt="Figure 4.2 — writeskew v0.1 Gantt Project Schedule (1 Nov – 6 Dec 2026)"
           class="report-figure" />
      <figcaption><em>Figure 4.2 — writeskew v0.1 Gantt Project Schedule across Sprints 0–5
        (1 Nov – 6 Dec 2026), exported from
        <a href="{gantt_source}">gantt.drawio</a>.</em></figcaption>
    </figure>
  </div>

  <div id="sec-4-3" class="subsection">
    <h2>4.3 Project Risk Register</h2>
    {risk_body}
  </div>

  <div id="sec-4-4" class="subsection">
    <h2>4.4 RACI Responsibility Assignment Matrix</h2>
    {raci_body}
  </div>
</section>
"""


def _section_5_html() -> str:
    parts = [
        ("sec-5a", REPORT_DIR / "05a-dfd.md", False),
        ("sec-5b", REPORT_DIR / "05b-data-dictionary.md", True),
        ("sec-5c", REPORT_DIR / "05c-sequence.md", True),
        ("sec-5d", REPORT_DIR / "05d-architecture.md", True),
        ("sec-5e", REPORT_DIR / "05e-consistency-review.md", True),
    ]
    blocks: list[str] = []
    for anchor, path, strip_h1 in parts:
        text = path.read_text(encoding="utf-8")
        if strip_h1:
            text = _strip_first_h1(text)
        rendered = _render_md(text, path)
        blocks.append(f'<div id="{anchor}" class="subsection">\n{rendered}\n</div>')
    return f'<section id="sec-5" class="report-section">\n{"".join(blocks)}\n</section>'


def _cover_and_toc_html() -> str:
    lockup_markup = LOCKUP_SVG.read_text(encoding="utf-8")
    team_rows = "\n".join(
        f"<tr><td><strong>{html.escape(m.name)}</strong></td>"
        f"<td><code>{html.escape(m.github)}</code></td>"
        f"<td>{html.escape(m.roles)}</td>"
        f"<td>{html.escape(m.lanes)}</td></tr>"
        for m in TEAM_MEMBERS
    )
    toc_rows = "\n".join(
        f'<li class="toc-lvl-{lvl}"><a href="#{anchor}">{html.escape(title)}</a></li>'
        for title, anchor, lvl in TOC_ITEMS
    )
    fig_rows = "\n".join(
        f'<li><a href="#{anchor}"><strong>{html.escape(num)}:</strong> '
        f"{html.escape(title)}</a></li>"
        for num, title, anchor in LIST_OF_FIGURES
    )
    return f"""
<section class="cover-page">
  <div class="cover-lockup">{lockup_markup}</div>
  <p class="cover-kicker">Software Engineering · Continuous Comprehensive Assessment (CCA)</p>
  <h1 class="cover-title">writeskew — Project Report (v0.1.0)</h1>
  <p class="cover-subtitle">
    Automatic Concurrency Race-Condition Detection, Serial-Equivalence Proof, and Regression Testing
  </p>

  <table class="meta-table">
    <tbody>
      <tr>
        <th>Course</th>
        <td>Software Engineering — Continuous Comprehensive Assessment (CCA)</td>
      </tr>
      <tr>
        <th>Release</th>
        <td><code>writeskew v0.1.0</code>
        (Demo: 6 December 2026 · Report assembled: 5 December 2026)</td>
      </tr>
      <tr><th>License</th><td>Apache-2.0</td></tr>
      <tr><th>GitHub Repository</th><td><a href="{GITHUB_REPO_URL}">{GITHUB_REPO_URL}</a></td></tr>
      <tr><th>Jira Board (SKEW)</th><td><a href="{JIRA_BOARD_URL}">{JIRA_BOARD_URL}</a></td></tr>
    </tbody>
  </table>

  <h2 class="cover-team-heading">Team Members &amp; Roles</h2>
  <table class="team-table">
    <thead>
      <tr><th>Member</th><th>GitHub</th><th>Roles</th><th>Owned Lanes</th></tr>
    </thead>
    <tbody>
      {team_rows}
    </tbody>
  </table>
</section>

<section class="toc-page">
  <h2>Table of Contents</h2>
  <ul class="toc-list">
    {toc_rows}
  </ul>

  <h2>List of Figures</h2>
  <ul class="lof-list">
    {fig_rows}
  </ul>
</section>
"""


def _font_face_css() -> str:
    faces = [
        ("Atkinson Hyperlegible Next", 400, FONTS_DIR / "next-400.woff2"),
        ("Atkinson Hyperlegible Next", 700, FONTS_DIR / "next-700.woff2"),
        ("Atkinson Hyperlegible Next", 800, FONTS_DIR / "next-800.woff2"),
        ("Atkinson Hyperlegible Mono", 400, FONTS_DIR / "mono-400.woff2"),
        ("Atkinson Hyperlegible Mono", 700, FONTS_DIR / "mono-700.woff2"),
    ]
    blocks: list[str] = []
    for family, weight, path in faces:
        if not path.is_file():
            continue
        uri = _data_uri(path, "font/woff2")
        blocks.append(
            f"@font-face {{ font-family: '{family}'; font-weight: {weight}; "
            f"font-style: normal; src: url('{uri}') format('woff2'); }}"
        )
    return "\n".join(blocks)


def _report_css() -> str:
    fonts = _font_face_css()
    return f"""
{fonts}

:root {{
  --paper: #FFFFFF;
  --paper-warm: #F7F4EE;
  --paper-sunken: #EEEAE2;
  --rule: #DDD7CC;
  --rule-strong: #80786B;
  --ink: #1A1D21;
  --ink-muted: #57524A;
  --buyer-a: #C2259E;
  --buyer-b: #D4670A;
  --pass: #08716B;
  --font-sans: "Atkinson Hyperlegible Next", ui-sans-serif, system-ui, -apple-system,
    "Segoe UI", Arial, sans-serif;
  --font-mono: "Atkinson Hyperlegible Mono", ui-monospace, SFMono-Regular, Menlo,
    Consolas, monospace;
}}

@page {{
  size: A4;
  margin: 16mm 14mm 18mm 14mm;
}}

* {{
  box-sizing: border-box;
}}

body {{
  margin: 0;
  padding: 0;
  background: var(--paper);
  color: var(--ink);
  font-family: var(--font-sans);
  font-size: 9.8pt;
  line-height: 1.5;
  font-variant-numeric: tabular-nums;
}}

a {{
  color: #0B5394;
  text-decoration: underline;
  text-underline-offset: 2px;
  overflow-wrap: anywhere;
}}

code, pre {{
  font-family: var(--font-mono);
  font-size: 8.4pt;
}}

code {{
  background: var(--paper-sunken);
  padding: 0.1em 0.3em;
  border-radius: 3px;
  overflow-wrap: anywhere;
}}

pre {{
  background: var(--paper-warm);
  border: 1px solid var(--rule);
  border-left: 3px solid var(--rule-strong);
  border-radius: 4px;
  padding: 8px 10px;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  page-break-inside: avoid;
}}

pre code {{
  background: transparent;
  padding: 0;
}}

h1, h2, h3, h4 {{
  color: var(--ink);
  break-after: avoid;
  page-break-after: avoid;
}}

h1 {{
  font-size: 18pt;
  font-weight: 800;
  border-bottom: 2px solid var(--ink);
  padding-bottom: 5px;
  margin: 0 0 12px 0;
}}

h2 {{
  font-size: 13pt;
  font-weight: 700;
  border-bottom: 1px solid var(--rule);
  padding-bottom: 3px;
  margin: 18px 0 8px 0;
}}

h3 {{
  font-size: 11pt;
  font-weight: 700;
  margin: 14px 0 6px 0;
}}

h4 {{
  font-size: 10pt;
  font-weight: 700;
  color: var(--ink-muted);
  margin: 10px 0 4px 0;
}}

p, ul, ol {{
  margin: 6px 0 8px 0;
}}

blockquote {{
  margin: 10px 0;
  padding: 8px 12px;
  background: var(--paper-warm);
  border-left: 3px solid var(--buyer-a);
  color: var(--ink);
}}

hr {{
  border: 0;
  border-top: 1px solid var(--rule);
  margin: 14px 0;
}}

table {{
  width: 100%;
  border-collapse: collapse;
  margin: 8px 0 12px 0;
  font-size: 8.4pt;
  line-height: 1.38;
}}

thead {{
  display: table-header-group;
}}

tr {{
  break-inside: avoid;
  page-break-inside: avoid;
}}

th, td {{
  border: 1px solid var(--rule);
  padding: 5px 7px;
  text-align: left;
  vertical-align: top;
  overflow-wrap: anywhere;
}}

th {{
  background: var(--paper-warm);
  font-weight: 700;
}}

figure {{
  margin: 10px 0 14px 0;
  padding: 8px;
  border: 1px solid var(--rule);
  background: var(--paper);
  text-align: center;
  break-inside: avoid;
  page-break-inside: avoid;
}}

img.report-figure {{
  display: block;
  margin: 0 auto;
  max-width: 100%;
  max-height: 175mm;
  width: auto;
  height: auto;
  object-fit: contain;
}}

figcaption {{
  margin-top: 6px;
  font-size: 8.6pt;
  color: var(--ink-muted);
  text-align: left;
}}

.cover-page {{
  page-break-after: always;
  padding-top: 12mm;
}}

.cover-lockup svg {{
  height: 44px;
  width: auto;
  margin-bottom: 14mm;
}}

.cover-kicker {{
  text-transform: uppercase;
  letter-spacing: 0.06em;
  font-size: 8.5pt;
  font-weight: 700;
  color: var(--buyer-a);
  margin: 0 0 6px 0;
}}

.cover-title {{
  font-size: 23pt;
  border-bottom: 3px solid var(--ink);
  padding-bottom: 8px;
  margin-bottom: 8px;
}}

.cover-subtitle {{
  font-size: 11.5pt;
  color: var(--ink-muted);
  margin: 0 0 12mm 0;
}}

.cover-team-heading {{
  margin-top: 10mm;
}}

.meta-table th {{
  width: 26%;
}}

.toc-page {{
  page-break-after: always;
}}

.toc-list, .lof-list {{
  list-style: none;
  padding-left: 0;
}}

.toc-list li, .lof-list li {{
  padding: 3px 0;
  border-bottom: 1px dotted var(--rule);
}}

.toc-list li.toc-lvl-1 {{
  font-weight: 700;
  margin-top: 4px;
}}

.toc-list li.toc-lvl-2 {{
  padding-left: 18px;
  font-size: 9.2pt;
}}

.toc-note {{
  margin-top: 10px;
  font-size: 8.8pt;
  color: var(--ink-muted);
}}

.report-section {{
  page-break-before: always;
}}
"""


def build_html() -> str:
    """Assemble the full 8-section CCA report as self-contained HTML."""
    sections = [
        ("sec-1", REPORT_DIR / "01-introduction.md"),
        ("sec-2", REPORT_DIR / "02-requirements.md"),
        ("sec-3", REPORT_DIR / "03-process-model.md"),
    ]
    body_parts: list[str] = [_cover_and_toc_html()]
    for anchor, path in sections:
        rendered = _render_md(path.read_text(encoding="utf-8"), path)
        body_parts.append(f'<section id="{anchor}" class="report-section">\n{rendered}\n</section>')

    body_parts.append(_section_4_html())
    body_parts.append(_section_5_html())

    tail_sections = [
        ("sec-6", REPORT_DIR / "06-tools.md"),
        ("sec-7", REPORT_DIR / "07-ethics.md"),
        ("sec-8", REPORT_DIR / "08-conclusion.md"),
    ]
    for anchor, path in tail_sections:
        rendered = _render_md(path.read_text(encoding="utf-8"), path)
        body_parts.append(f'<section id="{anchor}" class="report-section">\n{rendered}\n</section>')

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <title>writeskew — Continuous Comprehensive Assessment (CCA) Report (v0.1.0)</title>
  <style>
{_report_css()}
  </style>
</head>
<body>
{"".join(body_parts)}
</body>
</html>
"""


def _find_chrome() -> str:
    for candidate in CHROME_CANDIDATES:
        if "/" in candidate:
            if Path(candidate).is_file():
                return candidate
        else:
            found = subprocess.run(["which", candidate], capture_output=True, text=True)
            if found.returncode == 0 and found.stdout.strip():
                return found.stdout.strip()
    raise FileNotFoundError("Google Chrome / Chromium binary not found for PDF rendering.")


def build_pdf(output_pdf: Path = DEFAULT_OUTPUT_PDF) -> Path:
    """Render the assembled CCA report HTML to a print PDF via headless Chrome."""
    html_text = build_html()
    chrome = _find_chrome()
    output_pdf.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as tmpdir:
        html_path = Path(tmpdir) / "cca-report.html"
        html_path.write_text(html_text, encoding="utf-8")
        cmd = [
            chrome,
            "--headless=new",
            "--disable-gpu",
            "--no-pdf-header-footer",
            f"--print-to-pdf={output_pdf.resolve()}",
            html_path.resolve().as_uri(),
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if result.returncode != 0 or not output_pdf.is_file():
            raise RuntimeError(
                f"Chrome PDF export failed (exit {result.returncode}): {result.stderr.strip()}"
            )
    return output_pdf


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_PDF,
        help="Destination PDF path (default: course/report/writeskew-cca-report.pdf).",
    )
    parser.add_argument(
        "--html-only",
        type=Path,
        default=None,
        help="Write the assembled HTML to this path and skip PDF rendering.",
    )
    args = parser.parse_args()

    if args.html_only is not None:
        args.html_only.parent.mkdir(parents=True, exist_ok=True)
        args.html_only.write_text(build_html(), encoding="utf-8")
        print(f"Wrote HTML: {args.html_only} ({args.html_only.stat().st_size} bytes)")
        return 0

    pdf_path = build_pdf(args.output)
    size_mb = os.path.getsize(pdf_path) / (1024 * 1024)
    print(f"Wrote PDF: {pdf_path} ({size_mb:.2f} MiB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
