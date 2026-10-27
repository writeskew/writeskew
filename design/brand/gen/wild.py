"""Wild-round mark concepts: writes every concept as SVG into concepts/round-wild/.

Each concept has four files:
  <id>.svg              big mark, colour (neutral parts use currentColor)
  <id>-mono.svg         big mark, one colour (currentColor)
  <id>-small.svg        reduced mark for 16 to 40 px, colour
  <id>-small-mono.svg   reduced mark, one colour

Big marks use a 256 x 256 box (wordmarks are wider). Reduced marks use a 64 x 64 box drawn
on a 4-unit grid, so that every straight edge lands on a whole pixel at 16 px.

Inputs: data/race.json (a real race, from capture_race.py) and data/glyphs.json (font
outlines, from fontpaths.py). Standard library only:

    python design/brand/gen/wild.py
"""

from __future__ import annotations

import json
import math
import pathlib
import re
import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import dataclass

HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE.parent / "concepts" / "round-wild"
RACE = json.loads((HERE / "data" / "race.json").read_text())
GLYPHS = json.loads((HERE / "data" / "glyphs.json").read_text())

A = "#3574E0"  # buyer A
B = "#B26A00"  # buyer B
F = "#D6336C"  # failure
INK = "currentColor"  # neutral: follows the text colour


@dataclass
class Concept:
    id: str
    territory: str
    title: str
    idea: str
    big: str
    big_mono: str
    small: str
    small_mono: str
    box: tuple[float, float] = (256, 256)


def n(v: float) -> str:
    return f"{v:.2f}".rstrip("0").rstrip(".")


def svg(body: str, title: str, w: float = 256, h: float = 256) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {n(w)} {n(h)}">\n'
        f"  <title>{title}</title>\n{body}\n</svg>\n"
    )


def poly(pts: list[tuple[float, float]]) -> str:
    return "M" + "L".join(f"{n(x)} {n(y)}" for x, y in pts) + "Z"


def rect(x: float, y: float, w: float, h: float) -> str:
    return poly([(x, y), (x + w, y), (x + w, y + h), (x, y + h)])


def circle(cx: float, cy: float, r: float, ccw: bool = False) -> str:
    s = 0 if ccw else 1
    return (
        f"M{n(cx - r)} {n(cy)}a{n(r)} {n(r)} 0 1 {s} {n(2 * r)} 0"
        f"a{n(r)} {n(r)} 0 1 {s} {n(-2 * r)} 0Z"
    )


def beam(p: tuple[float, float], q: tuple[float, float], w: float) -> str:
    """A straight bar of width w from p to q, square ends flush with p and q."""
    (x1, y1), (x2, y2) = p, q
    length = math.hypot(x2 - x1, y2 - y1)
    nx, ny = -(y2 - y1) / length * w / 2, (x2 - x1) / length * w / 2
    return poly([(x1 + nx, y1 + ny), (x2 + nx, y2 + ny), (x2 - nx, y2 - ny), (x1 - nx, y1 - ny)])


def path(d: str, fill: str = INK, extra: str = "") -> str:
    return f'  <path fill="{fill}"{extra} d="{d}"/>'


def stroke(d: str, color: str, w: float, extra: str = "", cap: str = "round") -> str:
    return (
        f'  <path fill="none" stroke="{color}" stroke-width="{n(w)}" '
        f'stroke-linecap="{cap}" stroke-linejoin="round"{extra} d="{d}"/>'
    )


TOKEN = re.compile(r"[A-Za-z]|-?(?:\d+\.?\d*|\.\d+)(?:e-?\d+)?")


def transform_d(d: str, sx: float, tx: float, ty: float) -> str:
    """Scale (uniformly) and translate an absolute-command path from glyphs.json."""
    out: list[str] = []
    cmd = ""
    nums: list[float] = []

    def emit() -> None:
        if cmd == "H":
            out.append("H" + " ".join(n(v * sx + tx) for v in nums))
        elif cmd == "V":
            out.append("V" + " ".join(n(v * sx + ty) for v in nums))
        elif cmd:
            pairs = [
                f"{n(nums[i] * sx + tx)} {n(nums[i + 1] * sx + ty)}" for i in range(0, len(nums), 2)
            ]
            out.append(cmd + " ".join(pairs))

    for tok in TOKEN.findall(d):
        if tok.isalpha():
            emit()
            cmd, nums = tok, []
        else:
            nums.append(float(tok))
    emit()
    return "".join(out)


def glyph_d(run: str, idx: int, scale: float, x: float, y: float) -> str:
    g = GLYPHS[run]["glyphs"][idx]
    return transform_d(g["d"], scale, x + g["x"] * scale, y)


# --- 1 Impossible object -----------------------------------------------------------------


def fork_lines(s: float, w: float) -> dict[str, str]:
    """The impossible fork: one block on the left, two round prongs on the right."""
    k = s / 256
    p = {
        "l1": f"M{n(64 * k)} {n(84 * k)}H{n(200 * k)}",
        "l2": f"M{n(124 * k)} {n(116 * k)}H{n(200 * k)}",
        "l3": f"M{n(48 * k)} {n(140 * k)}H{n(200 * k)}",
        "l4": f"M{n(48 * k)} {n(172 * k)}H{n(200 * k)}",
        "end": f"M{n(64 * k)} {n(84 * k)}L{n(48 * k)} {n(140 * k)}V{n(172 * k)}",
    }
    rx, ry = 9 * k, 16 * k
    p["cap1"] = circle_ellipse(200 * k, 100 * k, rx, ry)
    p["cap2"] = circle_ellipse(200 * k, 156 * k, rx, ry)
    return p


def circle_ellipse(cx: float, cy: float, rx: float, ry: float) -> str:
    return (
        f"M{n(cx)} {n(cy - ry)}a{n(rx)} {n(ry)} 0 1 1 0 {n(2 * ry)}"
        f"a{n(rx)} {n(ry)} 0 1 1 0 {n(-2 * ry)}Z"
    )


def fork_svg(size: float, w: float, mono: bool, small: bool) -> str:
    if small:
        # pixel-grid version: line centres at 4k+2 so a 4-unit stroke is one crisp pixel row
        ln = {
            "l1": "M14 14H50",
            "l2": "M32 26H50",
            "l3": "M10 38H50",
            "l4": "M10 50H50",
            "end": "M14 14L10 38V50",
        }
        caps = [circle_ellipse(50, 20, 4, 6), circle_ellipse(50, 44, 4, 6)]
    else:
        ln = fork_lines(size, w)
        caps = [ln.pop("cap1"), ln.pop("cap2")]
    body = []
    for key in ("l1", "l3", "l4", "end"):
        body.append(stroke(ln[key], INK, w))
    body.append(stroke(ln["l2"], INK if mono else F, w))
    if mono:
        body += [stroke(c, INK, w) for c in caps]
    else:
        body += [path(caps[0], A), path(caps[1], B)]
        body += [stroke(c, INK, w) for c in caps]
    return "\n".join(body)


def concept_fork() -> Concept:
    t = "writeskew wild: impossible fork"
    return Concept(
        "fork",
        "1 Impossible object",
        "Impossible fork",
        "One solid block at the left end, two prongs at the right: one copy that became two "
        "orders. The pink line has nowhere to start, like the second order.",
        svg(fork_svg(256, 7, False, False), t),
        svg(fork_svg(256, 7, True, False), t),
        svg(fork_svg(64, 4, False, True), t, 64, 64),
        svg(fork_svg(64, 4, True, True), t, 64, 64),
    )


def crate_svg(small: bool, mono: bool) -> str:
    """Escher-style crate: the back frame passes in front of the front frame at one corner."""
    if small:
        fr, bk, w, g = (12, 24, 40, 52), (24, 12, 52, 40), 4.0, 4.0
    else:
        fr, bk, w, g = (48, 96, 160, 208), (96, 48, 208, 160), 16.0, 8.0
    fx0, fy0, fx1, fy1 = fr
    bx0, by0, bx1, by1 = bk
    ca = INK if mono else A
    cb = INK if mono else B
    cut = w / 2 + g
    parts = []
    # back frame (B), with a gap where the front top passes over it (the possible crossing)
    parts.append(path(beam((bx0, by0), (bx0, fy0 - cut), w), cb))
    parts.append(path(beam((bx0, fy0 + cut), (bx0, by1), w), cb))
    parts.append(path(beam((bx0 - w / 2, by0), (bx1 + w / 2, by0), w), cb))
    parts.append(path(beam((bx1, by0), (bx1, by1), w), cb))
    # connectors (neutral)
    for p, q in (
        ((fx0, fy0), (bx0, by0)),
        ((fx1, fy0), (bx1, by0)),
        ((fx0, fy1), (bx0, by1)),
        ((fx1, fy1), (bx1, by1)),
    ):
        parts.append(path(beam(p, q, w), INK))
    # front frame (A); its right side is cut where the back bottom passes over it
    parts.append(path(beam((fx0 - w / 2, fy0), (fx1 + w / 2, fy0), w), ca))
    parts.append(path(beam((fx0 - w / 2, fy1), (fx1 + w / 2, fy1), w), ca))
    parts.append(path(beam((fx0, fy0), (fx0, fy1), w), ca))
    parts.append(path(beam((fx1, fy0), (fx1, by1 - cut), w), ca))
    parts.append(path(beam((fx1, by1 + cut), (fx1, fy1), w), ca))
    # back bottom (B) drawn last: in front of the front frame, which cannot be
    parts.append(path(beam((bx0 - w / 2, by1), (bx1 + w / 2, by1), w), INK if mono else F))
    return "\n".join(parts)


def concept_crate() -> Concept:
    t = "writeskew wild: impossible crate"
    return Concept(
        "crate",
        "1 Impossible object",
        "Impossible crate",
        "A crate whose back edge passes in front of its front edge: a box that cannot exist, "
        "like a stock of 1 with 18 orders.",
        svg(crate_svg(False, False), t),
        svg(crate_svg(False, True), t),
        svg(crate_svg(True, False), t, 64, 64),
        svg(crate_svg(True, True), t, 64, 64),
    )


# --- 2 Captured race (generative) --------------------------------------------------------

REQS = RACE["requests"]
SAW_ONE = [r for r in REQS if r["outcome"] == "order"]


def ordered_reads() -> list[float]:
    """Read times, with same-millisecond reads spread by their log line order."""
    out = []
    for r in SAW_ONE:
        same = [q for q in SAW_ONE if q["read"] == r["read"]]
        rank = sorted(q["read_line"] for q in same).index(r["read_line"])
        out.append(r["read"] + rank / len(same))
    return sorted(out)


def seen_one_svg(small: bool, mono: bool) -> str:
    g = GLYPHS["one"]
    d0 = g["glyphs"][0]["d"]
    ghost = INK if mono else F
    if small:
        scale, base_y = 0.68, 55.0
        offsets = [0.0, 7.0, 14.0]
        gw = g["width"] * scale
        x0 = 32 - (offsets[-1] + gw) / 2
        parts = []
        for dx, op in zip(reversed(offsets[1:]), ("0.55", "0.8"), strict=True):
            extra = f' fill-opacity="{op}"' if mono else ""
            parts.append(path(transform_d(d0, scale, x0 + dx, base_y), ghost, extra))
        parts.append(path(transform_d(d0, scale, x0, base_y), INK))
        return "\n".join(parts)
    scale, base_y, ms_px = 2.3, 214.0, 7.0
    r = ordered_reads()
    offsets = [(t - r[0]) * ms_px for t in r]
    gw = g["width"] * scale
    x0 = 128 - (max(offsets) + gw) / 2
    parts = []
    for dx in reversed(offsets[1:]):  # the later reads: phantom copies
        d = transform_d(d0, scale, x0 + dx, base_y)
        parts.append(
            f'  <path fill="{ghost}" fill-opacity="0.08" stroke="{ghost}" '
            f'stroke-width="1.5" d="{d}"/>'
        )
    parts.append(path(transform_d(d0, scale, x0, base_y), INK))  # the first read: the real 1
    return "\n".join(parts)


def concept_seen_one() -> Concept:
    t = "writeskew wild: eighteen ones"
    k = len(SAW_ONE)
    return Concept(
        "seen1",
        "2 Captured race",
        "Eighteen ones",
        f"The 1 that all {k} buyers read, drawn once per real read and shifted by its real "
        "read time (burst 3, 113 to 122 ms). The smear is the race window.",
        svg(seen_one_svg(False, False), t),
        svg(seen_one_svg(False, True), t),
        svg(seen_one_svg(True, False), t, 64, 64),
        svg(seen_one_svg(True, True), t, 64, 64),
    )


def braid_svg(small: bool, mono: bool) -> str:
    reqs = sorted(REQS, key=lambda r: r["read_line"])
    by_end = sorted(REQS, key=lambda r: r["end_line"])
    if small:
        pick = [reqs[i] for i in (0, 5, 10, 15, 19)]
        by_end = [r for r in by_end if r in pick]
        reqs = pick
        x0, x1, y0, y1, w = 10.0, 54.0, 8.0, 56.0, 4.0
    else:
        x0, x1, y0, y1, w = 36.0, 220.0, 36.0, 220.0, 4.5
    step = (x1 - x0) / (len(reqs) - 1)
    parts = []
    for i, r in enumerate(reqs):
        j = by_end.index(r)
        xa, xb = x0 + i * step, x0 + j * step
        ym = (y0 + y1) / 2
        color = INK if mono or r["outcome"] != "order" else F
        d = f"M{n(xa)} {n(y0)}C{n(xa)} {n(ym)} {n(xb)} {n(ym)} {n(xb)} {n(y1)}"
        parts.append(stroke(d, color, w))
    return "\n".join(parts)


def concept_braid() -> Concept:
    t = "writeskew wild: race braid"
    return Concept(
        "braid",
        "2 Captured race",
        "Race braid",
        "Each strand is one real request: it starts in the order the requests read the stock "
        "and ends in the order they committed. Every crossing is a request that overtook "
        "another.",
        svg(braid_svg(False, False), t),
        svg(braid_svg(False, True), t),
        svg(braid_svg(True, False), t, 64, 64),
        svg(braid_svg(True, True), t, 64, 64),
    )


# --- 3 Corrupted wordmark ----------------------------------------------------------------


def word_paths(run: str, scale: float, x: float, y: float) -> list[str]:
    return [glyph_d(run, i, scale, x, y) for i in range(len(GLYPHS[run]["glyphs"]))]


def torn_svg(small: bool, mono: bool) -> tuple[str, float, float]:
    if small:
        g = GLYPHS["es"]["glyphs"][0]  # the e
        scale = 0.9
        gw = g["adv"] * scale
        x, y = (64 - gw) / 2 - 2, 46.0
        cut = y - GLYPHS["es"]["xheight"] * scale / 2
        shift = 6.0
        d = transform_d(g["d"], scale, x, y)
        w, h = 64.0, 64.0
    else:
        run = GLYPHS["wordmark_extra"]
        scale = 1.0
        x, y = 16.0, 92.0
        cut = y - run["xheight"] * scale / 2
        shift = 7.0
        d = "".join(word_paths("wordmark_extra", scale, x, y))
        w, h = run["width"] * scale + 2 * x + shift, 120.0
    ca, cb = (INK, INK) if mono else (A, B)
    body = (
        f'  <clipPath id="top"><path d="{rect(0, 0, w, cut)}"/></clipPath>\n'
        f'  <clipPath id="bot"><path d="{rect(0, cut, w, h - cut)}"/></clipPath>\n'
        f'  <path fill="{ca}" clip-path="url(#top)" d="{d}"/>\n'
        f'  <path fill="{cb}" clip-path="url(#bot)" transform="translate({n(shift)} 0)" '
        f'd="{d}"/>'
    )
    if not mono:
        body += "\n" + path(rect(0, cut - 0.75, w, 1.5), F)
    return body, w, h


def concept_torn() -> Concept:
    t = "writeskew wild: torn wordmark"
    big, w, h = torn_svg(False, False)
    big_m, _, _ = torn_svg(False, True)
    sm, _, _ = torn_svg(True, False)
    sm_m, _, _ = torn_svg(True, True)
    return Concept(
        "torn",
        "3 Corrupted wordmark",
        "Torn write",
        "Writer A wrote the top half of the word, writer B wrote the bottom half a moment "
        "later: a lost update in type. Reduced: the torn e.",
        svg(big, t, w, h),
        svg(big_m, t, w, h),
        svg(sm, t, 64, 64),
        svg(sm_m, t, 64, 64),
        (w, h),
    )


OVERLAP = 0.42  # the s starts this far into the e's cell (0 = same cell, 1 = normal spacing)


def overprint_parts(scale: float, x: float, y: float, cell_only: bool) -> dict[str, str]:
    """The e and the s written over each other; the s starts OVERLAP of a cell into the e."""
    run = GLYPHS["wordmark_extra"]["glyphs"]
    e, s = run[4], run[5]
    xe = x if cell_only else x + e["x"] * scale
    xs = xe + e["adv"] * OVERLAP * scale
    out = {
        "e": transform_d(e["d"], scale, xe, y),
        "s": transform_d(s["d"], scale, xs, y),
        "rest": "",
    }
    if not cell_only:
        rest = [glyph_d("wordmark_extra", i, scale, x, y) for i in range(4)]
        back = e["adv"] * (1 - OVERLAP) * scale  # the letters after the s move left with it
        rest += [glyph_d("wordmark_extra", i, scale, x - back, y) for i in range(6, 9)]
        out["rest"] = "".join(rest)
    return out


def overprint_svg(small: bool, mono: bool) -> tuple[str, float, float]:
    if small:
        scale = 0.72
        p = overprint_parts(scale, 3.0, 45.0, True)
        w, h = 64.0, 64.0
    else:
        x, y = 16.0, 92.0
        p = overprint_parts(1.0, x, y, False)
        run = GLYPHS["wordmark_extra"]
        w, h = run["width"] - run["glyphs"][4]["adv"] * (1 - OVERLAP) + 2 * x, 120.0
    parts = []
    if p["rest"]:
        parts.append(path(p["rest"], INK))
    if mono:
        parts.append(f'  <path fill="{INK}" fill-rule="evenodd" d="{p["e"]}{p["s"]}"/>')
    else:
        parts.append(path(p["e"], A))
        parts.append(path(p["s"], B))
        parts.append(f'  <clipPath id="e"><path d="{p["e"]}"/></clipPath>')
        parts.append(f'  <path fill="{F}" clip-path="url(#e)" d="{p["s"]}"/>')
    return "\n".join(parts), w, h


def concept_overprint() -> Concept:
    t = "writeskew wild: two writes, one cell"
    big, w, h = overprint_svg(False, False)
    big_m, _, _ = overprint_svg(False, True)
    sm, _, _ = overprint_svg(True, False)
    sm_m, _, _ = overprint_svg(True, True)
    return Concept(
        "overprint",
        "3 Corrupted wordmark",
        "Two writes, one cell",
        "write and skew collide: the s was written into the e's cell at the same moment. "
        "Where the two letters overlap, the data is gone, but the word still reads.",
        svg(big, t, w, h),
        svg(big_m, t, w, h),
        svg(sm, t, 64, 64),
        svg(sm_m, t, 64, 64),
        (w, h),
    )


# --- 4 Terminal native -------------------------------------------------------------------

BOXES = [
    "╔═══╗   ",
    "║ ┌─╫──┐",
    "║ │ ║  │",
    "╚═╪═╝  │",
    "  └────┘",
]
# which box owns each cell: a = double-line box (A), b = single-line box (B), x = crossing
OWNER = [
    "aaaaa   ",
    "a bbxbbb",
    "a b a  b",
    "aaxaa  b",
    "  bbbbbb",
]

# segments per character inside a unit cell: (x1, y1, x2, y2) on a 0..1 grid, centre 0.5
_C = 0.5
_SEG = {
    "h": [(0, _C, 1, _C)],
    "v": [(_C, 0, _C, 1)],
    "tl": [(_C, _C, 1, _C), (_C, _C, _C, 1)],
    "tr": [(0, _C, _C, _C), (_C, _C, _C, 1)],
    "bl": [(_C, 0, _C, _C), (_C, _C, 1, _C)],
    "br": [(0, _C, _C, _C), (_C, 0, _C, _C)],
}
_CHAR = {
    "─": ("h", 1),
    "│": ("v", 1),
    "┌": ("tl", 1),
    "┐": ("tr", 1),
    "└": ("bl", 1),
    "┘": ("br", 1),
    "═": ("h", 2),
    "║": ("v", 2),
    "╔": ("tl", 2),
    "╗": ("tr", 2),
    "╚": ("bl", 2),
    "╝": ("br", 2),
}


def cell_lines(
    ch: str,
    cx: float,
    cy: float,
    cw: float,
    chh: float,
    lw: float,
    gap: float,
) -> list[tuple[str, str]]:
    """Return (kind, d) pairs; kind is 1 for single, 2 for double line."""
    if ch == "╫":  # double vertical, single horizontal
        return cell_lines("║", cx, cy, cw, chh, lw, gap) + cell_lines("─", cx, cy, cw, chh, lw, gap)
    if ch == "╪":  # single vertical, double horizontal
        return cell_lines("═", cx, cy, cw, chh, lw, gap) + cell_lines("│", cx, cy, cw, chh, lw, gap)
    if ch not in _CHAR:
        return []
    shape, k = _CHAR[ch]
    out = []
    offs = [0.0] if k == 1 else [-gap / 2, gap / 2]
    for x1, y1, x2, y2 in _SEG[shape]:
        for o in offs:
            px1, py1 = cx + x1 * cw, cy + y1 * chh
            px2, py2 = cx + x2 * cw, cy + y2 * chh
            if y1 == y2:
                py1 += o
                py2 += o
            else:
                px1 += o
                px2 += o
            out.append((str(k), f"M{n(px1)} {n(py1)}L{n(px2)} {n(py2)}"))
    return out


def boxes_svg(small: bool, mono: bool) -> str:
    if small:
        # reduced: the same two frames, one double and one single, on the pixel grid
        a = [
            stroke("M6 6H34V38H6Z", INK if mono else A, 4, cap="square"),
            stroke("M14 14H26V30H14Z", INK if mono else A, 2, cap="square"),
            stroke("M22 22H58V58H22Z", INK if mono else B, 4, cap="square"),
        ]
        if not mono:
            a.append(path(rect(32, 20, 4, 4), F))
            a.append(path(rect(20, 36, 4, 4), F))
        return "\n".join(a)
    cw, chh = 28.0, 46.0
    ox, oy = (256 - cw * 8) / 2, (256 - chh * 5) / 2
    parts = []
    for r, row in enumerate(BOXES):
        for c, ch in enumerate(row):
            own = OWNER[r][c]
            color = INK if mono else {"a": A, "b": B, "x": F}.get(own, INK)
            for _k, d in cell_lines(ch, ox + c * cw, oy + r * chh, cw, chh, 3.5, 9.0):
                parts.append(
                    f'  <path fill="none" stroke="{color}" stroke-width="3.5" '
                    f'stroke-linecap="square" d="{d}"/>'
                )
    return "\n".join(parts)


def concept_boxes() -> Concept:
    t = "writeskew wild: two transactions"
    return Concept(
        "boxes",
        "4 Terminal native",
        "Two transactions",
        "Two transactions drawn with box-drawing characters: a double-line box and a "
        "single-line box that each start inside the other. The crossings are ╪ and ╫.",
        svg(boxes_svg(False, False), t),
        svg(boxes_svg(False, True), t),
        svg(boxes_svg(True, False), t, 64, 64),
        svg(boxes_svg(True, True), t, 64, 64),
    )


def braille_dots() -> tuple[list[tuple[int, int, str]], int, int]:
    """Dots on a Braille grid: x = 2 ms per dot column, y = one dot row per request."""
    reqs = sorted(REQS, key=lambda r: r["read_line"])
    t0 = min(r["read"] for r in reqs)
    dots = []
    for i, r in enumerate(reqs):
        dots.append((int((r["read"] - t0) // 2), i, "read"))
        dots.append((int((r["end"] - t0) // 2), i, r["outcome"]))
    cols = max(d[0] for d in dots) + 1
    return dots, cols, len(reqs)


def braille_text() -> str:
    dots, cols, rows = braille_dots()
    bits = {
        (0, 0): 0x01,
        (0, 1): 0x02,
        (0, 2): 0x04,
        (1, 0): 0x08,
        (1, 1): 0x10,
        (1, 2): 0x20,
        (0, 3): 0x40,
        (1, 3): 0x80,
    }
    cw, ch = (cols + 1) // 2, (rows + 3) // 4
    cells = [[0] * cw for _ in range(ch)]
    for x, y, _ in dots:
        cells[y // 4][x // 2] |= bits[(x % 2, y % 4)]
    return "\n".join("".join(chr(0x2800 + c) for c in row) for row in cells)


def braille_svg(small: bool, mono: bool) -> tuple[str, float, float]:
    dots, cols, rows = braille_dots()
    if small:
        # reduced: reads fold into one column, commits fold into 6 buckets; 4 rows
        grid = set()
        for x, y, kind in dots:
            gx = 0 if kind == "read" else 1 + min(5, x * 6 // cols)
            grid.add((gx, y * 4 // rows, kind != "read"))
        parts = []
        for gx, gy, late in sorted(grid):
            color = INK if mono or not late else F
            parts.append(path(circle(8 + gx * 9.6, 14 + gy * 12, 3.6), color))
        return "\n".join(parts), 64.0, 64.0
    pitch_x, pitch_y, r = 7.0, 9.0, 2.6

    # a Braille cell is 2 dots wide with a wider gap between cells
    def px(x: int) -> float:
        return 16 + (x // 2) * pitch_x * 2.6 + (x % 2) * pitch_x

    def py(y: int) -> float:
        return 16 + (y // 4) * pitch_y * 5.2 + (y % 4) * pitch_y

    parts = []
    for x, y, kind in dots:
        color = INK if mono or kind == "read" else (F if kind == "order" else INK)
        parts.append(path(circle(px(x), py(y), r), color))
    w = px(cols) + 16
    h = py(((rows + 3) // 4) * 4) - pitch_y + 16
    return "\n".join(parts), w, h


def concept_braille() -> Concept:
    t = "writeskew wild: braille race"
    big, w, h = braille_svg(False, False)
    big_m, _, _ = braille_svg(False, True)
    sm, _, _ = braille_svg(True, False)
    sm_m, _, _ = braille_svg(True, True)
    return Concept(
        "braille",
        "4 Terminal native",
        "Braille race",
        "The real burst printed in Braille-pattern characters, which any terminal can show: "
        "one dot row per request, its read on the left, its commit to the right.",
        svg(big, t, w, h),
        svg(big_m, t, w, h),
        svg(sm, t, 64, 64),
        svg(sm_m, t, 64, 64),
        (w, h),
    )


# --- 5 Two cursors, one cell -------------------------------------------------------------


def carets_svg(small: bool, mono: bool) -> str:
    ca, cb, cf = (INK, INK, INK) if mono else (A, B, F)
    if small:
        cell = stroke(rect(10, 6, 44, 52).replace("Z", "Z"), INK, 4)
        a = stroke("M28 14V50M22 14H34M22 50H34", ca, 4, cap="square")
        b = stroke("M36 14L28 50", cb, 4, cap="square")
        return "\n".join([cell, a, b, path(rect(26, 38, 4, 4), cf)])
    g = GLYPHS["mono_one"]
    scale = 2.0
    gw = g["width"] * scale
    one = transform_d(g["glyphs"][0]["d"], scale, (256 - gw) / 2 + 14, 186)
    cell = stroke("M64 32H192V224H64Z", INK, 5, ' stroke-dasharray="2 10"')
    a = stroke("M100 56V200M86 56H114M86 200H114", ca, 7, cap="square")
    b = stroke("M122 56L100 200", cb, 7, cap="square")
    return "\n".join([cell, path(one, INK), a, b, path(circle(102.5, 184, 7), cf)])


def concept_carets() -> Concept:
    t = "writeskew wild: two carets, one cell"
    return Concept(
        "carets",
        "5 Two cursors, one cell",
        "Two carets",
        "Two text carets claim the same character, the 1, at the same moment; the slanted "
        "one is the late writer. They cross on the cell they both overwrite.",
        svg(carets_svg(False, False), t),
        svg(carets_svg(False, True), t),
        svg(carets_svg(True, False), t, 64, 64),
        svg(carets_svg(True, True), t, 64, 64),
    )


# tip A, notch, tip B, wing, tail, left edge: vertical edges at x = 12 and x = 24
POINTER = [(12, 8), (24, 20), (24, 8), (48, 32), (36, 32), (44, 50), (37, 53), (30, 37), (12, 49)]
TIP_A = [(12, 8), (24, 20), (12, 20)]
TIP_B = [(24, 8), (36, 20), (24, 20)]


def pointer_svg(small: bool, mono: bool) -> str:
    k = 1.0 if small else 4.0
    dx = 2.0 * k  # centre the 12..48 body in the box

    def tr(pts: list[tuple[float, float]]) -> list[tuple[float, float]]:
        return [(x * k + dx, y * k) for x, y in pts]

    body = path(poly(tr(POINTER)), INK)
    if mono:
        return body
    return "\n".join([body, path(poly(tr(TIP_A)), A), path(poly(tr(TIP_B)), B)])


def concept_pointer() -> Concept:
    t = "writeskew wild: two-headed pointer"
    return Concept(
        "pointer",
        "5 Two cursors, one cell",
        "Two-headed pointer",
        "One click, two requests: a pointer with two tips. It is the retry that charges a "
        "card twice, drawn as a cursor that should not exist.",
        svg(pointer_svg(False, False), t),
        svg(pointer_svg(False, True), t),
        svg(pointer_svg(True, False), t, 64, 64),
        svg(pointer_svg(True, True), t, 64, 64),
    )


# --- 6 Mascot ----------------------------------------------------------------------------


def worm_svg(small: bool, mono: bool) -> str:
    k = 0.25 if small else 1.0
    ca, cb, cf = (INK, INK, INK) if mono else (A, B, F)
    wbody = 22 * k if not small else 6
    book = rect(92 * k, 96 * k, 72 * k, 92 * k)
    parts = [path(book, cf)]
    if not small:
        parts.append(
            path(rect(100, 108, 56, 6) + rect(100, 124, 40, 6), "#fff", ' fill-opacity="0.85"')
        )
    body = (
        f"M{n(70 * k)} {n(96 * k)}V{n(176 * k)}"
        f"C{n(70 * k)} {n(232 * k)} {n(186 * k)} {n(232 * k)} {n(186 * k)} {n(176 * k)}"
        f"V{n(96 * k)}"
    )
    parts.append(stroke(body, INK, wbody))
    hr = 20 * k if not small else 7
    for cx, color in ((70 * k, ca), (186 * k, cb)):
        cy = 88 * k if not small else 22
        eye = circle(
            cx + (8 if cx > 128 * k else -8) * k if not small else cx,
            cy - 4 * k if not small else cy - 1,
            4.5 * k if not small else 2,
            True,
        )
        parts.append(path(circle(cx, cy, hr) + eye, color))
    return "\n".join(parts)


def concept_worm() -> Concept:
    t = "writeskew wild: two-headed bookworm"
    return Concept(
        "worm",
        "6 Mascot",
        "Two-headed bookworm",
        "One worm, two heads, one last book: both heads bite at the same moment. A creature "
        "that is one process with two requests.",
        svg(worm_svg(False, False), t),
        svg(worm_svg(False, True), t),
        svg(worm_svg(True, False), t, 64, 64),
        svg(worm_svg(True, True), t, 64, 64),
    )


def hand(x0: float, mirror: bool, k: float, color: str) -> list[str]:
    """A mitten hand reaching to x0, built from rounded fingers."""
    sgn = -1 if mirror else 1
    parts = []
    # forearm and palm
    arm_x = x0 - sgn * 96 * k
    palm = rect(min(arm_x, x0 - sgn * 40 * k), 104 * k, abs(arm_x - (x0 - sgn * 40 * k)), 48 * k)
    parts.append(path(palm, color))
    for i, fy in enumerate((96, 116, 136, 156)):
        if (i % 2 == 0) == mirror:
            continue
        fx = x0 - sgn * 44 * k
        parts.append(stroke(f"M{n(fx)} {n((fy + 8) * k)}H{n(x0 + sgn * 6 * k)}", color, 16 * k))
    return parts


def hands_svg(small: bool, mono: bool) -> str:
    k = 0.25 if small else 1.0
    ca, cb, cf = (INK, INK, INK) if mono else (A, B, F)
    parts = [path(rect(112 * k, 64 * k, 32 * k, 128 * k), cf)]
    parts += hand(118 * k, False, k, ca)
    parts += hand(138 * k, True, k, cb)
    return "\n".join(parts)


def concept_hands() -> Concept:
    t = "writeskew wild: two hands, one book"
    return Concept(
        "hands",
        "6 Mascot",
        "Two hands, one book",
        "Two hands close on the last book at the same moment; their fingers lock together on "
        "it. Neither hand let go, so the shop sold it twice.",
        svg(hands_svg(False, False), t),
        svg(hands_svg(False, True), t),
        svg(hands_svg(True, False), t, 64, 64),
        svg(hands_svg(True, True), t, 64, 64),
    )


# --- Wildcards ---------------------------------------------------------------------------


def fork_utensil(tip: tuple[float, float], angle: float, k: float, color: str) -> str:
    """A table fork, tines pointing at tip, rotated by angle degrees."""
    tine_w, tine_l, head_w, head_h, handle_l = 6, 40, 34, 22, 96
    shapes = []
    for i in range(4):
        x = -head_w / 2 + i * (head_w - tine_w) / 3
        shapes.append(rect(x, -tine_l - head_h, tine_w, tine_l))
    shapes.append(rect(-head_w / 2, -head_h, head_w, head_h - 6))
    shapes.append(rect(-5, -6, 10, handle_l))
    tx, ty = tip
    return (
        f'  <path fill="{color}" transform="translate({n(tx)} {n(ty)}) '
        f'rotate({n(angle)}) scale({n(k)}) translate(0 {n(tine_l + head_h)})" '
        f'd="{"".join(shapes)}"/>'
    )


def forks_svg(small: bool, mono: bool) -> str:
    k = 0.3 if small else 1.0
    ca, cb, cf = (INK, INK, INK) if mono else (A, B, F)
    olive = (32, 44) if small else (128, 172)
    o_r = 7 if small else 26
    fa = fork_utensil((olive[0] - 6 * k, olive[1] - 4 * k), 145, k, ca)
    fb = fork_utensil((olive[0] + 6 * k, olive[1] - 4 * k), -145, k, cb)
    return "\n".join([fa, fb, path(circle(olive[0], olive[1], o_r), cf)])


def concept_forks() -> Concept:
    t = "writeskew wild: fork()"
    return Concept(
        "forks",
        "Wildcard",
        "fork()",
        "Two forks, one olive. A pun every developer gets (fork) and a scene everyone has "
        "lived: two hands on the last piece.",
        svg(forks_svg(False, False), t),
        svg(forks_svg(False, True), t),
        svg(forks_svg(True, False), t, 64, 64),
        svg(forks_svg(True, True), t, 64, 64),
    )


def checks_svg(small: bool, mono: bool) -> str:
    k = 0.25 if small else 1.0
    ca, cb, cf = (INK, INK, INK) if mono else (A, B, F)
    w = 26 * k if not small else 7
    a = f"M{n(40 * k)} {n(120 * k)}L{n(96 * k)} {n(176 * k)}L{n(216 * k)} {n(56 * k)}"
    b = f"M{n(216 * k)} {n(120 * k)}L{n(160 * k)} {n(176 * k)}L{n(40 * k)} {n(56 * k)}"
    x = circle(128 * k, 144 * k, w * 0.7)
    return "\n".join([stroke(a, ca, w), stroke(b, cb, w, ' stroke-opacity="0.92"'), path(x, cf)])


def concept_checks() -> Concept:
    t = "writeskew wild: two passes, one fail"
    return Concept(
        "checks",
        "Wildcard",
        "✓ + ✓ = ✗",
        "Each request passes its test alone. Put the two check marks on top of each other "
        "and they make a cross.",
        svg(checks_svg(False, False), t),
        svg(checks_svg(False, True), t),
        svg(checks_svg(True, False), t, 64, 64),
        svg(checks_svg(True, True), t, 64, 64),
    )


CONCEPTS: list[Callable[[], Concept]] = [
    concept_fork,
    concept_crate,
    concept_seen_one,
    concept_braid,
    concept_torn,
    concept_overprint,
    concept_boxes,
    concept_braille,
    concept_carets,
    concept_pointer,
    concept_worm,
    concept_hands,
    concept_forks,
    concept_checks,
]


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    index = []
    for make in CONCEPTS:
        c = make()
        for suffix, body in (
            ("", c.big),
            ("-mono", c.big_mono),
            ("-small", c.small),
            ("-small-mono", c.small_mono),
        ):
            (OUT / f"{c.id}{suffix}.svg").write_text(body, encoding="utf-8")
        index.append(
            {"id": c.id, "territory": c.territory, "title": c.title, "idea": c.idea, "box": c.box}
        )
    for f in OUT.glob("*.svg"):
        ET.parse(f)  # every file must be well-formed XML, not only browser-tolerated
    (OUT / "braille-race.txt").write_text(braille_text() + "\n", encoding="utf-8")
    (OUT / "boxes.txt").write_text("\n".join(BOXES) + "\n", encoding="utf-8")
    (OUT / "index.json").write_text(
        json.dumps(index, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(f"wrote {len(index)} concepts to {OUT}")


if __name__ == "__main__":
    main()
