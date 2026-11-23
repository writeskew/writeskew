"""The work breakdown structure and the Gantt chart for the CCA report (task S3-E-04).

Both diagrams are built from scrum/sprints/*.yaml, so they cannot drift from the plan:

    uv run python course/planning/diagrams.py           # wbs.drawio, gantt.drawio, wbs.md
    uv run python course/planning/diagrams.py --png     # also wbs.png and gantt.png

--png needs Node and Playwright with Chromium, which are not project dependencies
(see design/brand/gen/README.md). Set NODE_PATH to the node_modules that holds playwright.

One layout feeds two writers: the .drawio file (open and edit it in diagrams.net) and an HTML
page that is screenshotted at 2x for the PNG. If you edit a .drawio by hand, export the PNG
from diagrams.net instead (File > Export as > PNG, zoom 200 %), and know that the next run of
this script will overwrite the hand edit.
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
FONTS = ROOT / "site" / "fonts"

# Overprint tokens, light theme (design/tokens.css). Brand inks mark lanes; text stays ink.
PAPER = "#F7F4EE"
RAISED = "#FDFBF7"
SUNKEN = "#EEEAE2"
RULE = "#DDD7CC"
RULE_STRONG = "#80786B"
INK = "#1A1D21"
INK_MUTED = "#57524A"
INK_SUBTLE = "#6B655B"

SANS = "Atkinson Hyperlegible Next"
MONO = "Atkinson Hyperlegible Mono"
SANS_CSS = f"'{SANS}', Helvetica, Arial, sans-serif"
MONO_CSS = f"'{MONO}', Menlo, monospace"
# diagrams.net loads these when the file is opened, so the editor shows the brand fonts.
FONT_SOURCE = {
    SANS: "https%3A%2F%2Ffonts.googleapis.com%2Fcss%3Ffamily%3DAtkinson%2BHyperlegible%2BNext",
    MONO: "https%3A%2F%2Ffonts.googleapis.com%2Fcss%3Ffamily%3DAtkinson%2BHyperlegible%2BMono",
}


@dataclass(frozen=True)
class Branch:
    code: str
    name: str
    who: str
    ink: str  # the lane's colour; the same lane colours as the DFDs in course/diagrams/
    wash: str
    packages: tuple[tuple[str, tuple[str, ...]], ...]


# Level 2 and level 3. Every planned task in scrum/sprints/ sits in exactly one package;
# check_coverage() fails otherwise. Stretch tasks are not part of the baseline.
BRANCHES: tuple[Branch, ...] = (
    Branch(
        "1.1",
        "Discovery",
        "Lane A · Tejas",
        "#C2259E",
        "#F3E3E8",
        (
            ("Routes and dry run", ("S0-A-01", "S1-A-01", "S1-A-03", "S2-A-04")),
            ("SQL hook, sync and async", ("S1-A-02", "S3-A-01")),
            ("Target rules", ("S1-A-04", "S2-A-01", "S2-A-02", "S2-A-03", "S3-A-02", "S3-A-04")),
            ("Code attribution", ("S3-A-03", "S4-A-02", "S4-A-04")),
            (
                "Real-world apps and hunt",
                ("S4-A-01", "S4-A-03", "S5-A-01", "S5-A-02", "S5-A-03", "S5-A-04"),
            ),
        ),
    ),
    Branch(
        "1.2",
        "Sandbox, CI and RaceBench",
        "Lane B · Pawan",
        "#D4670A",
        "#F4E9DC",
        (
            ("Docker sandbox and safety", ("S0-B-01", "S1-B-01", "S1-B-03", "S1-B-05")),
            ("Snapshots, seeding and identities", ("S1-B-02", "S1-B-04", "S2-B-02", "S2-B-03")),
            ("RaceBench apps and stubs", ("S2-B-01", "S3-B-01", "S3-B-02", "S4-B-01")),
            (
                "Measurement and held-out set",
                ("S2-B-04", "S3-B-03", "S4-B-02", "S4-B-03", "S5-B-01"),
            ),
            ("Bug hunt and release", ("S4-B-04", "S5-B-02", "S5-B-03", "S5-B-04")),
        ),
    ),
    Branch(
        "1.3",
        "Execution and oracle",
        "Lane C · Rafi",
        "#D93D57",
        "#F5E5E2",
        (
            ("Contracts and burst engine", ("S0-C-01", "S1-C-01", "S1-C-02")),
            ("Oracle and evidence", ("S1-C-03", "S2-C-01", "S2-C-02", "S3-C-01")),
            ("Detection policy and tuning", ("S3-C-02", "S5-C-01")),
            ("Timeline and verify", ("S2-C-03", "S4-C-01")),
        ),
    ),
    Branch(
        "1.4",
        "Output and agents",
        "Lane D · Rafi",
        "#08716B",
        "#E4EAE4",
        (
            ("Scan CLI and pipeline", ("S1-D-01", "S1-D-02")),
            ("HTML report and show", ("S2-D-01", "S3-D-02")),
            ("Generated pytest tests", ("S3-D-01", "S4-D-03")),
            ("MCP server and agent skill", ("S4-D-01", "S4-D-02")),
            ("Bug hunt, release and demo", ("S5-D-01", "S5-D-02", "S5-D-03", "S5-D-04")),
        ),
    ),
    Branch(
        "1.5",
        "Experience",
        "Lane E · Javeria",
        INK,
        SUNKEN,
        (
            ("Brand and design tokens", ("S0-E-01", "S1-E-01", "S3-E-03")),
            ("HTML report design", ("S1-E-02", "S2-E-01", "S2-E-02", "S2-E-03", "S4-E-03")),
            ("Explanations and docs", ("S1-E-03", "S4-E-01", "S4-E-02")),
            ("Site and README hero", ("S1-E-04", "S2-E-04", "S3-E-01", "S3-E-02", "S5-E-02")),
            ("Demo and launch media", ("S4-E-04", "S5-E-01", "S5-E-03", "S5-E-04")),
        ),
    ),
    Branch(
        "1.6",
        "Course deliverables",
        "CCA · all four",
        RULE_STRONG,
        RAISED,
        (
            ("Report, process model and PDF", ("S3-D-03", "S5-D-05")),
            ("WBS, Gantt, risks and RACI", ("S3-E-04", "S3-B-04")),
            ("DFDs and design models", ("S3-A-05", "S4-A-05", "S4-D-05", "S4-B-05")),
            ("Tools, evidence and review", ("S4-E-05", "S5-A-05")),
            ("Slides and viva", ("S5-E-05", "S5-B-05")),
        ),
    ),
)

# The gates in a few words each; the full text is in scrum/sprints/sprint-<n>.yaml.
GATE_SHORT = {
    0: "Spike runs on 3 machines; contracts v0.1 accepted",
    1: "WS-001 found end to end by the real tool; clean twin gives 0",
    2: "Three bug classes found; first single-file HTML report",
    3: "Async app and retry duplication found; generated test fails on the bug",
    4: "Fix verified in 50 bursts; MCP agent loop; RaceBench measured",
    5: "Measured on the held-out set; 0.1.0 released on PyPI",
}
# Sprint names that do not fit the Gantt's label column.
SPRINT_SHORT = {3: "Retries, async, first test"}
FREEZE = dt.date(2026, 12, 3)
DEMO = dt.date(2026, 12, 6)


# ------------------------------------------------------------------------------- the plan


@dataclass(frozen=True)
class Task:
    id: str
    title: str
    start: dt.date
    due: dt.date


@dataclass(frozen=True)
class Sprint:
    n: int
    name: str
    start: dt.date
    end: dt.date
    gate: str


def load_plan() -> tuple[list[Sprint], dict[str, Task]]:
    sprints: list[Sprint] = []
    tasks: dict[str, Task] = {}
    for path in sorted((ROOT / "scrum" / "sprints").glob("sprint-*.yaml")):
        d = yaml.safe_load(path.read_text())
        sprints.append(Sprint(d["sprint"], d["name"], d["start"], d["end"], d["gate"]))
        for t in d["tasks"]:
            tasks[t["id"]] = Task(t["id"], t["title"], t["start"], t["due"])
    return sorted(sprints, key=lambda s: s.n), tasks


def check_coverage(tasks: dict[str, Task]) -> None:
    """Every planned task in exactly one work package, and no package names a task twice."""
    placed = [tid for b in BRANCHES for _, ids in b.packages for tid in ids]
    twice = sorted({t for t in placed if placed.count(t) > 1})
    unknown = sorted(set(placed) - set(tasks))
    missing = sorted(set(tasks) - set(placed))
    problems = [
        f"{label}: {', '.join(ids)}"
        for label, ids in (
            ("in two packages", twice),
            ("not in the plan", unknown),
            ("in no package", missing),
        )
        if ids
    ]
    if problems:
        raise SystemExit("WBS does not match scrum/sprints/: " + "; ".join(problems))


def days(tasks: dict[str, Task], ids: tuple[str, ...]) -> list[dt.date]:
    out: set[dt.date] = set()
    for tid in ids:
        d = tasks[tid].start
        while d <= tasks[tid].due:
            out.add(d)
            d += dt.timedelta(days=1)
    return sorted(out)


def span(first: dt.date, last: dt.date) -> str:
    """'2–6 Nov', '28 Nov – 5 Dec' or '21 Nov'."""
    if first == last:
        return f"{first.day} {first:%b}"
    if first.month == last.month:
        return f"{first.day}–{last.day} {last:%b}"
    return f"{first.day} {first:%b} – {last.day} {last:%b}"


# ------------------------------------------------------------------------- shapes and writers


@dataclass
class Box:
    x: float
    y: float
    w: float
    h: float
    label: str = ""  # HTML, the same in both writers
    fill: str = "none"
    stroke: str = "none"
    stroke_w: float = 1
    pad: tuple[float, float] = (0, 0)  # left/right, top
    align: str = "left"
    valign: str = "top"
    kind: str = "rect"  # rect | diamond
    dashed: bool = False


@dataclass
class Line:
    points: list[tuple[float, float]]
    stroke: str = RULE_STRONG
    width: float = 1.5
    dashed: bool = False


@dataclass
class Canvas:
    w: int
    h: int
    shapes: list[Box | Line] = field(default_factory=list)

    def add(self, s: Box | Line) -> None:
        self.shapes.append(s)


def span_html(
    text: str,
    size: float,
    *,
    weight: int = 400,
    color: str = INK,
    mono: bool = False,
    nowrap: bool = False,
) -> str:
    family = MONO if mono else SANS
    keep = "white-space:nowrap;" if nowrap else ""
    return (
        f'<span style="font-family:{family};font-size:{size}px;font-weight:{weight};'
        f'color:{color};line-height:1.2;{keep}">{html.escape(text)}</span>'
    )


def lines_html(*parts: str) -> str:
    return "<br>".join(parts)


def drawio(canvas: Canvas, name: str, diagram_id: str) -> str:
    cells = ['        <mxCell id="0"/>', '        <mxCell id="1" parent="0"/>']
    for i, s in enumerate(canvas.shapes, start=2):
        if isinstance(s, Box):
            style = (
                {
                    "rect": "rounded=0;",
                    "diamond": "rhombus;",
                }[s.kind]
                + ";".join(
                    [
                        "whiteSpace=wrap",
                        "html=1",
                        f"fillColor={s.fill}",
                        f"strokeColor={s.stroke}",
                        f"strokeWidth={s.stroke_w}",
                        f"align={s.align}",
                        f"verticalAlign={s.valign}",
                        "spacing=0",
                        f"spacingLeft={s.pad[0]}",
                        f"spacingRight={s.pad[0]}",
                        f"spacingTop={s.pad[1]}",
                        f"fontFamily={SANS}",
                        f"fontSource={FONT_SOURCE[SANS]}",
                        f"fontColor={INK}",
                        "fontSize=12",
                        "dashed=1" if s.dashed else "dashed=0",
                    ]
                )
                + ";"
            )
            cells.append(
                f'        <mxCell id="c{i}" value="{html.escape(s.label, quote=True)}" '
                f'style="{style}" vertex="1" parent="1">\n'
                f'          <mxGeometry x="{s.x:g}" y="{s.y:g}" width="{s.w:g}" height="{s.h:g}" '
                f'as="geometry"/>\n        </mxCell>'
            )
        else:
            (x1, y1), (x2, y2) = s.points[0], s.points[-1]
            mid = "".join(f'<mxPoint x="{x:g}" y="{y:g}"/>' for x, y in s.points[1:-1])
            style = (
                f"endArrow=none;html=1;rounded=0;strokeColor={s.stroke};"
                f"strokeWidth={s.width:g};dashed={1 if s.dashed else 0};"
            )
            cells.append(
                f'        <mxCell id="c{i}" style="{style}" edge="1" parent="1">\n'
                f'          <mxGeometry relative="1" as="geometry">'
                f'<mxPoint x="{x1:g}" y="{y1:g}" as="sourcePoint"/>'
                f'<mxPoint x="{x2:g}" y="{y2:g}" as="targetPoint"/>'
                + (f'<Array as="points">{mid}</Array>' if mid else "")
                + "</mxGeometry>\n        </mxCell>"
            )
    body = "\n".join(cells)
    return (
        '<mxfile host="app.diagrams.net" agent="writeskew course/planning/diagrams.py" '
        'version="24.7.17" type="device">\n'
        f'  <diagram id="{diagram_id}" name="{html.escape(name, quote=True)}">\n'
        f'    <mxGraphModel dx="{canvas.w}" dy="{canvas.h}" grid="1" gridSize="10" guides="1" '
        'tooltips="1" connect="1" arrows="1" fold="1" page="1" pageScale="1" '
        f'pageWidth="{canvas.w}" pageHeight="{canvas.h}" background="{PAPER}" math="0" '
        'shadow="0">\n      <root>\n'
        f"{body}\n      </root>\n    </mxGraphModel>\n  </diagram>\n</mxfile>\n"
    )


def page_html(canvas: Canvas) -> str:
    fonts = "\n".join(
        f"@font-face{{font-family:'{fam}';font-weight:{w};"
        f"src:url('{(FONTS / f).as_uri()}') format('woff2')}}"
        for fam, w, f in (
            (SANS, 400, "next-400.woff2"),
            (SANS, 700, "next-700.woff2"),
            (SANS, 800, "next-800.woff2"),
            (MONO, 400, "mono-400.woff2"),
            (MONO, 700, "mono-700.woff2"),
        )
    )
    # One element per shape, in order, so later shapes paint over earlier ones as in draw.io.
    divs = []
    svg_open = f'<svg width="{canvas.w}" height="{canvas.h}">'
    for s in canvas.shapes:
        if isinstance(s, Line):
            pts = " ".join(f"{x:g},{y:g}" for x, y in s.points)
            dash = ' stroke-dasharray="6 5"' if s.dashed else ""
            divs.append(
                f'{svg_open}<polyline points="{pts}" fill="none" stroke="{s.stroke}" '
                f'stroke-width="{s.width:g}"{dash}/></svg>'
            )
        elif s.kind == "diamond":
            cx, cy = s.x + s.w / 2, s.y + s.h / 2
            pts = f"{cx:g},{s.y:g} {s.x + s.w:g},{cy:g} {cx:g},{s.y + s.h:g} {s.x:g},{cy:g}"
            divs.append(
                f'{svg_open}<polygon points="{pts}" fill="{s.fill}" '
                f'stroke="{s.stroke}" stroke-width="{s.stroke_w:g}"/></svg>'
            )
        else:
            border = (
                f"border:{s.stroke_w:g}px {'dashed' if s.dashed else 'solid'} {s.stroke};"
                if s.stroke != "none"
                else ""
            )
            jc = {"top": "flex-start", "middle": "center", "bottom": "flex-end"}[s.valign]
            divs.append(
                f'<div class="box" style="left:{s.x:g}px;top:{s.y:g}px;width:{s.w:g}px;'
                f"height:{s.h:g}px;background:{s.fill if s.fill != 'none' else 'transparent'};"
                f"{border}padding:{s.pad[1]:g}px {s.pad[0]:g}px 0;text-align:{s.align};"
                f'justify-content:{jc}"><div>{s.label}</div></div>'
            )
    return f"""<!doctype html><meta charset="utf-8"><style>
{fonts}
html,body{{margin:0;background:{PAPER}}}
.c{{position:relative;width:{canvas.w}px;height:{canvas.h}px;overflow:hidden}}
.box{{position:absolute;box-sizing:border-box;display:flex;flex-direction:column;
  overflow:hidden;font-family:{SANS_CSS};font-size:12px;line-height:1.2;color:{INK};
  overflow-wrap:break-word}}
svg{{position:absolute;inset:0}}
</style><div class="c">{"".join(divs)}</div>
<script>
document.fonts.ready.then(() => {{
  const over = [...document.querySelectorAll('.box')].filter(
    (b) => b.scrollHeight > b.clientHeight + 1 || b.scrollWidth > b.clientWidth + 1);
  over.forEach((b) => console.error('overflow: ' + b.textContent.slice(0, 60)));
  document.body.dataset.overflow = over.length;
  document.body.dataset.ready = '1';
}});
</script>"""


RENDER_JS = r"""
const { chromium } = require('playwright');
const [input, output, w, h] = process.argv.slice(1);
(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: +w, height: +h }, deviceScaleFactor: 2 });
  const errors = [];
  page.on('console', (m) => m.type() === 'error' && errors.push(m.text()));
  await page.goto('file://' + input);
  await page.waitForFunction(() => document.body.dataset.ready === '1');
  await page.screenshot({ path: output });
  await browser.close();
  if (errors.length) { console.error(errors.join('\n')); process.exit(1); }
})();
"""


def render_png(canvas: Canvas, out: Path) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / "page.html"
        page.write_text(page_html(canvas))
        subprocess.run(
            ["node", "-e", RENDER_JS, str(page), str(out), str(canvas.w), str(canvas.h)],
            check=True,
        )


def title_block(c: Canvas, figure: str, subtitle: str) -> None:
    c.add(Box(40, 28, c.w - 80, 40, span_html(figure, 32, weight=800)))
    c.add(Box(40, 74, c.w - 80, 56, span_html(subtitle, 20, color=INK_MUTED)))


# ---------------------------------------------------------------------------------- the WBS

W_WBS = 1320
COL_GAP = 14
MARGIN = 32


def wbs(tasks: dict[str, Task]) -> Canvas:
    n = len(BRANCHES)
    col_w = (W_WBS - 2 * MARGIN - (n - 1) * COL_GAP) / n
    root_y, bus_y, branch_y, branch_h = 150, 246, 272, 150
    pkg_h, pkg_gap, indent = 150, 14, 12
    tallest = max(len(b.packages) for b in BRANCHES)
    first_pkg_y = branch_y + branch_h + 26
    legend_y = first_pkg_y + tallest * (pkg_h + pkg_gap) + 16
    c = Canvas(W_WBS, int(legend_y + 112))
    planned = sum(len(ids) for b in BRANCHES for _, ids in b.packages)
    packages = sum(len(b.packages) for b in BRANCHES)
    title_block(
        c,
        "Figure 4.1 — writeskew v0.1: work breakdown structure",
        f"Three levels: the product, its five lanes and the course deliverables, then "
        f"{packages} work packages that hold all {planned} planned tasks.",
    )

    root_w = 380
    c.add(
        Box(
            (W_WBS - root_w) / 2,
            root_y,
            root_w,
            70,
            lines_html(
                span_html("1", 17, weight=700, color=PAPER, mono=True),
                span_html("writeskew v0.1", 26, weight=800, color=PAPER),
            ),
            fill=INK,
            stroke=INK,
            pad=(20, 9),
            align="center",
        )
    )

    centres = [MARGIN + i * (col_w + COL_GAP) + col_w / 2 for i in range(n)]
    c.add(Line([(W_WBS / 2, root_y + 70), (W_WBS / 2, bus_y)], INK, 2))
    c.add(Line([(centres[0], bus_y), (centres[-1], bus_y)], INK, 2))

    for i, b in enumerate(BRANCHES):
        x = MARGIN + i * (col_w + COL_GAP)
        c.add(Line([(centres[i], bus_y), (centres[i], branch_y)], INK, 2))
        c.add(
            Box(
                x,
                branch_y,
                col_w,
                branch_h,
                lines_html(
                    span_html(b.code, 17, weight=700, color=INK_MUTED, mono=True),
                    span_html(b.name, 24, weight=800),
                    span_html(b.who, 19, color=INK_MUTED),
                ),
                fill=b.wash,
                stroke=b.ink,
                stroke_w=2,
                pad=(12, 16),
            )
        )
        c.add(Box(x, branch_y, col_w, 8, fill=b.ink, stroke=b.ink))  # the lane's ink band

        spine_x = x + indent / 2 + 1
        last_mid = 0.0
        for j, (name, ids) in enumerate(b.packages):
            y = first_pkg_y + j * (pkg_h + pkg_gap)
            when = days(tasks, ids)
            c.add(
                Box(
                    x + indent,
                    y,
                    col_w - indent,
                    pkg_h,
                    lines_html(
                        span_html(f"{b.code}.{j + 1}", 17, weight=700, color=INK_MUTED, mono=True),
                        span_html(name, 21, weight=700),
                        span_html(
                            f"{len(ids)} task{'s' if len(ids) > 1 else ''} · ", 19, color=INK_MUTED
                        )
                        + span_html(span(when[0], when[-1]), 19, color=INK_MUTED, nowrap=True),
                    ),
                    fill=RAISED,
                    stroke=b.ink,
                    stroke_w=1.5,
                    pad=(10, 9),
                )
            )
            last_mid = y + 24
            c.add(Line([(spine_x, last_mid), (x + indent, last_mid)], b.ink, 1.5))
        c.add(Line([(spine_x, branch_y + branch_h), (spine_x, last_mid)], b.ink, 1.5))

    c.add(Line([(MARGIN, legend_y), (W_WBS - MARGIN, legend_y)], RULE, 1))
    c.add(
        Box(
            MARGIN,
            legend_y + 14,
            W_WBS - 2 * MARGIN,
            92,
            lines_html(
                span_html(
                    "Level 1: the product.  Level 2: a lane (owner) or the course deliverables.  "
                    "Level 3: a work package, with its number of tasks and its planned dates.",
                    19,
                    color=INK_MUTED,
                ),
                span_html(
                    "The tasks in each package: course/planning/wbs.md.  Source: "
                    "scrum/sprints/sprint-0.yaml to sprint-5.yaml, built by "
                    "course/planning/diagrams.py.",
                    19,
                    color=INK_MUTED,
                ),
            ),
        )
    )
    return c


def wbs_md(tasks: dict[str, Task]) -> str:
    out = [
        "# Work breakdown structure: the dictionary",
        "",
        "Generated by `uv run python course/planning/diagrams.py` from `scrum/sprints/*.yaml`. "
        "Do not edit by hand. The picture is [wbs.png](wbs.png) (source "
        "[wbs.drawio](wbs.drawio)); the schedule is [gantt.png](gantt.png).",
        "",
        "| WBS | Work package | Owner | Planned | Tasks |",
        "|---|---|---|---|---|",
        "| 1 | **writeskew v0.1** | Team | "
        f"{span(min(t.start for t in tasks.values()), max(t.due for t in tasks.values()))} "
        f"| {len(tasks)} |",
    ]
    for b in BRANCHES:
        ids_all = tuple(t for _, ids in b.packages for t in ids)
        when = days(tasks, ids_all)
        out.append(
            f"| {b.code} | **{b.name}** | {b.who} | {span(when[0], when[-1])} | {len(ids_all)} |"
        )
        for j, (name, ids) in enumerate(b.packages, start=1):
            when = days(tasks, ids)
            listed = "<br>".join(f"`{t}` {tasks[t].title}" for t in ids)
            out.append(
                f"| {b.code}.{j} | {name} | {b.who} | {span(when[0], when[-1])} | {listed} |"
            )
    return "\n".join(out) + "\n"


# -------------------------------------------------------------------------------- the Gantt

W_GANTT = 1320
LABEL_X, LABEL_W = 32, 392
TL_X0, TL_X1 = 432, 1288
ROW = 34
FIRST_DAY = dt.date(2026, 11, 1)
LAST_DAY = dt.date(2026, 12, 7)


def gantt(sprints: list[Sprint], tasks: dict[str, Task]) -> Canvas:
    n_days = (LAST_DAY - FIRST_DAY).days + 1
    day_w = (TL_X1 - TL_X0) / n_days

    def x_of(d: dt.date) -> float:
        return TL_X0 + (d - FIRST_DAY).days * day_w

    rows = len(sprints) + 1 + sum(1 + len(b.packages) for b in BRANCHES)
    axis_y = 150
    body_y = axis_y + 84
    body_h = rows * ROW + 2 * 14
    legend_y = body_y + body_h + 24
    c = Canvas(W_GANTT, int(legend_y + 46 + 34 * len(sprints) + 140))
    title_block(
        c,
        "Figure 4.2 — writeskew v0.1: schedule (Gantt chart)",
        "The baseline plan from 1 November to the demo on 6 December 2026: six sprints, "
        "their gates, and each work package's working days.",
    )

    # Weekends that are not course days, shaded the whole height of the chart.
    course_days = {
        dt.date(2026, 11, 21),
        dt.date(2026, 11, 28),
        dt.date(2026, 11, 29),
        dt.date(2026, 12, 5),
    }
    work = {d for t in tasks.values() for d in days(tasks, (t.id,))}
    d = FIRST_DAY
    while d <= LAST_DAY:
        if d.weekday() >= 5 and d not in course_days and d not in work:
            c.add(Box(x_of(d), axis_y, day_w, body_y + body_h - axis_y, fill=SUNKEN))
        d += dt.timedelta(days=1)

    # Sprint bands on the axis, then day numbers with the weekday letter.
    for s in sprints:
        x0, x1 = x_of(s.start), x_of(s.end) + day_w
        tag = f"S{s.n}" if x1 - x0 > 40 else str(s.n)  # Sprint 0 is one day wide
        c.add(
            Box(
                x0,
                axis_y,
                x1 - x0,
                30,
                span_html(tag, 18, weight=700, mono=True),
                fill=RAISED,
                stroke=RULE_STRONG,
                pad=(0, 5),
                align="center",
            )
        )
    d = FIRST_DAY
    while d <= LAST_DAY:
        bold = d.weekday() == 0 or d in (FIRST_DAY, DEMO)
        c.add(
            Box(
                x_of(d),
                axis_y + 34,
                day_w,
                44,
                lines_html(
                    span_html("MTWTFSS"[d.weekday()], 14, color=INK_SUBTLE),
                    span_html(
                        str(d.day),
                        16,
                        weight=700 if bold else 400,
                        color=INK if bold else INK_MUTED,
                    ),
                ),
                pad=(0, 2),
                align="center",
            )
        )
        d += dt.timedelta(days=1)
    c.add(
        Box(
            LABEL_X,
            axis_y + 40,
            LABEL_W,
            30,
            span_html("November to December 2026", 19, weight=700, color=INK_MUTED),
        )
    )
    c.add(Line([(LABEL_X, body_y - 2), (TL_X1, body_y - 2)], RULE_STRONG, 1.5))

    y = body_y + 10
    # Sprints, each ending in its gate.
    for s in sprints:
        c.add(
            Box(
                LABEL_X,
                y,
                LABEL_W,
                ROW,
                span_html(f"Sprint {s.n} · {SPRINT_SHORT.get(s.n, s.name)}", 19, weight=700),
                pad=(0, 5),
            )
        )
        x0, x1 = x_of(s.start), x_of(s.end) + day_w
        c.add(Box(x0, y + 8, x1 - x0, ROW - 16, fill=INK, stroke=INK))
        c.add(Box(x1 - 9, y + 4, 18, ROW - 8, kind="diamond", fill=PAPER, stroke=INK, stroke_w=2))
        c.add(
            Box(
                x1 + 11, y + 2, 60, ROW, span_html(f"G{s.n}", 17, weight=700, mono=True), pad=(0, 4)
            )
        )
        y += ROW
    # Milestones.
    c.add(
        Box(LABEL_X, y, LABEL_W, ROW, span_html("Code freeze · demo", 19, weight=700), pad=(0, 5))
    )
    for when, fill in ((FREEZE, PAPER), (DEMO, "#D93D57")):
        cx = x_of(when) + day_w / 2
        c.add(Box(cx - 10, y + 3, 20, ROW - 6, kind="diamond", fill=fill, stroke=INK, stroke_w=2))
    c.add(
        Box(
            x_of(FREEZE) - 72,
            y + 2,
            64,
            ROW,
            span_html("freeze", 17, color=INK_MUTED),
            pad=(0, 5),
            align="right",
        )
    )
    y += ROW + 4
    c.add(Line([(LABEL_X, y), (TL_X1, y)], RULE, 1))
    y += 4

    for b in BRANCHES:
        c.add(Box(LABEL_X, y, 10, ROW - 10, fill=b.ink, stroke=b.ink))
        c.add(
            Box(
                LABEL_X + 18,
                y - 3,
                LABEL_W,
                ROW,
                span_html(f"{b.code}  {b.name}", 20, weight=800),
                pad=(0, 4),
            )
        )
        y += ROW
        for j, (name, ids) in enumerate(b.packages, start=1):
            c.add(
                Box(
                    LABEL_X + 18,
                    y,
                    LABEL_W - 18,
                    ROW,
                    span_html(f"{b.code}.{j}", 16, color=INK_MUTED, mono=True)
                    + " "
                    + span_html(name, 19),
                    pad=(0, 5),
                )
            )
            when = days(tasks, ids)
            mid = y + ROW / 2
            c.add(
                Line(
                    [(x_of(when[0]) + day_w / 2, mid), (x_of(when[-1]) + day_w / 2, mid)],
                    b.ink,
                    1.5,
                )
            )
            # One block per run of consecutive working days.
            run = [when[0]]
            for d in [*when[1:], None]:
                if d is not None and (d - run[-1]).days == 1:
                    run.append(d)
                    continue
                x0 = x_of(run[0]) + 2
                c.add(
                    Box(
                        x0,
                        y + 7,
                        x_of(run[-1]) + day_w - 2 - x0,
                        ROW - 14,
                        fill=b.ink,
                        stroke=b.ink,
                    )
                )
                if d is not None:
                    run = [d]
            y += ROW

    # The demo and freeze lines across the whole chart.
    for when, dashed, color in ((FREEZE, True, INK_MUTED), (DEMO, False, "#D93D57")):
        cx = x_of(when) + day_w / 2
        c.add(Line([(cx, body_y), (cx, body_y + body_h)], color, 1.5, dashed))

    # The gates, in words.
    c.add(Line([(LABEL_X, legend_y), (TL_X1, legend_y)], RULE, 1))
    c.add(Box(LABEL_X, legend_y + 10, 600, 30, span_html("The gates", 20, weight=800)))
    for i, s in enumerate(sprints):
        gy = legend_y + 46 + i * 34
        c.add(Box(LABEL_X, gy + 6, 16, 22, kind="diamond", fill=PAPER, stroke=INK, stroke_w=2))
        c.add(
            Box(
                LABEL_X + 26,
                gy,
                TL_X1 - LABEL_X - 26,
                34,
                span_html(
                    f"G{s.n} · {s.end:%a} {s.end.day} {s.end:%b}  ", 17, weight=700, mono=True
                )
                + span_html(GATE_SHORT[s.n], 19),
                pad=(0, 3),
            )
        )
    ky = legend_y + 46 + len(sprints) * 34 + 10
    c.add(
        Box(
            LABEL_X,
            ky,
            TL_X1 - LABEL_X,
            120,
            lines_html(
                span_html(
                    "Blocks: planned working days. Shaded columns: weekends with no work "
                    "planned (course Saturdays 21 and 28 Nov, 5 Dec and Sunday 29 Nov are "
                    "working days). Dashed line: code freeze, Thu 3 Dec 18:00. Red line and "
                    "diamond: the demo, Sun 6 Dec.",
                    18,
                    color=INK_MUTED,
                ),
                span_html(
                    "Source: scrum/sprints/*.yaml (full gate text there), built by "
                    "course/planning/diagrams.py.",
                    18,
                    color=INK_MUTED,
                ),
            ),
        )
    )
    return c


# ---------------------------------------------------------------------------------- run


def build() -> dict[str, tuple[Canvas | None, str]]:
    sprints, tasks = load_plan()
    check_coverage(tasks)
    assert [s.n for s in sprints] == list(GATE_SHORT), "a gate summary per sprint"
    w, g = wbs(tasks), gantt(sprints, tasks)
    return {
        "wbs.drawio": (w, drawio(w, "WBS — writeskew v0.1", "writeskew-wbs")),
        "gantt.drawio": (g, drawio(g, "Gantt — writeskew v0.1", "writeskew-gantt")),
        "wbs.md": (None, wbs_md(tasks)),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--png", action="store_true", help="also render wbs.png and gantt.png")
    args = ap.parse_args(argv)
    for name, (canvas, text) in build().items():
        (HERE / name).write_text(text)
        print(f"wrote course/planning/{name}")
        if args.png and canvas is not None:
            png = HERE / name.replace(".drawio", ".png")
            render_png(canvas, png)
            print(f"wrote course/planning/{png.name} ({canvas.w * 2}x{canvas.h * 2})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
