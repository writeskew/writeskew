"""Convergence round: three directions built from #3 (two writes, one cell) and #4 (fork).

  D1  system, no merge: the #3 overprint wordmark leads; a redrawn fork is the icon.
  D2  the impossible s: the s of the wordmark is an impossible object (one stroke at the
      back, two at the front); the same s is the icon.
  D3  pixel-first impossible s: the icon is drawn on a 16 x 16 grid first, then scaled.

Family rules, measured from Atkinson Hyperlegible Next ExtraBold (units at a 100 px size):
vertical stems 16.5 (i, k), horizontal strokes 12 (s, e), x-height 49.6, ascender 70.8.

    python design/brand/gen/converge.py marks      # SVGs into concepts/round-final/
    python design/brand/gen/converge.py sheet      # tests, banners, mocks and sheet.png
"""

from __future__ import annotations

import math
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from wild import GLYPHS, n, poly, transform_d
from wild import overprint_svg as wild_overprint

OUT = pathlib.Path(__file__).resolve().parent.parent / "concepts" / "round-final"
A, B, F = "#3574E0", "#B26A00", "#D6336C"
INK = "currentColor"

STEM, HSTROKE, XH, ASC = 16.5, 12.0, 49.6, 70.8
RUN = GLYPHS["wordmark_extra"]
S_INDEX = 5  # the s in "writeskew"


def svg(body: str, title: str, w: float, h: float) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {n(w)} {n(h)}">\n'
        f"  <title>{title}</title>\n{body}\n</svg>\n"
    )


def fill(d: str, color: str) -> str:
    return f'  <path fill="{color}" d="{d}"/>'


def ellipse(cx: float, cy: float, rx: float, ry: float) -> str:
    return (
        f"M{n(cx)} {n(cy - ry)}a{n(rx)} {n(ry)} 0 1 1 0 {n(2 * ry)}"
        f"a{n(rx)} {n(ry)} 0 1 1 0 {n(-2 * ry)}Z"
    )


def box(x0: float, y0: float, x1: float, y1: float) -> str:
    return poly([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])


# --- D1: the fork, redrawn with the type's stroke logic ---------------------------------

GAP = 16.0  # wider than the lines, so the drawing stays line art and the illusion holds
FORK_H = 4 * HSTROKE + 3 * GAP  # 96: about 1.36 x the ascender
L1, L2, L3, L4 = (-FORK_H + i * (HSTROKE + GAP) for i in range(4))  # top edge of each line
FORK_LEN = 150.0
FORK_W = FORK_LEN + 10.0


def fork_parts(k: float, ox: float, oy: float) -> list[tuple[str, str]]:
    """(colour, path) pairs; local units: x from 0, bottom edge at y = 0, top at -96."""

    def p(pts: list[tuple[float, float]]) -> str:
        return poly([(ox + x * k, oy + y * k) for x, y in pts])

    def bar(x0: float, y_top: float, x1: float) -> str:
        return p([(x0, y_top), (x1, y_top), (x1, y_top + HSTROKE), (x0, y_top + HSTROKE)])

    end, slant = FORK_LEN, 30.0
    parts = [
        (INK, bar(slant, L1, end)),  # back edge of the top face, and the top of prong A
        (F, bar(end / 2, L2, end)),  # the line that cannot start: bottom of prong A
        (INK, bar(0.0, L3, end)),  # the fold between the faces, and the top of prong B
        (INK, bar(0.0, L4, end)),  # bottom edge
        # end of the top face: a slanted stroke of the same horizontal weight
        (INK, p([(slant, L1), (slant + 14.0, L1), (14.0, L3), (0.0, L3)])),
        (INK, p([(0.0, L3), (STEM, L3), (STEM, 0.0), (0.0, 0.0)])),  # end of the front face
    ]
    ry = (L2 + HSTROKE - L1) / 2
    parts.append((A, ellipse(ox + end * k, oy + (L1 + ry) * k, 10 * k, ry * k)))
    parts.append((B, ellipse(ox + end * k, oy + (L3 + ry) * k, 10 * k, ry * k)))
    return parts


def fork_svg(mono: bool, size: float = 512.0) -> str:
    k = size * 0.82 / FORK_W
    ox = (size - FORK_W * k) / 2
    oy = size / 2 + FORK_H * k / 2
    body = "\n".join(fill(d, INK if mono else c) for c, d in fork_parts(k, ox, oy))
    return svg(body, "writeskew icon: the impossible fork", size, size)


# 16 x 16, drawn pixel by pixel: '#' ink, 'A' buyer A, 'B' buyer B, 'F' failure
FORK_PX = [
    "................",
    "....########AA..",
    "....########AAA.",
    "...##.......AAA.",
    "...##.......AAA.",
    "..##....FFFFAAA.",
    "..##....FFFFAA..",
    ".##.............",
    ".##.............",
    ".###########BB..",
    ".###########BBB.",
    ".###........BBB.",
    ".###........BBB.",
    ".###########BBB.",
    ".###########BB..",
    "................",
]


# --- D2: the impossible s ------------------------------------------------------------------

# Centre line of the s, from the back terminal (upper right) to the front terminal (lower
# left), fitted to the ExtraBold s (box 1.3..49.8 x -51.1..1.3).
S_POINTS = [
    (43.6, -36.4),
    (40.0, -43.2),
    (26.6, -45.4),
    (14.0, -43.0),
    (10.6, -35.2),
    (15.6, -28.4),
    (26.6, -25.4),
    (37.2, -22.2),
    (41.6, -14.6),
    (37.8, -6.6),
    (26.4, -4.6),
    (14.0, -6.2),
    (8.2, -12.8),
]


def catmull(pts: list[tuple[float, float]], per: int = 24) -> list[tuple[float, float]]:
    out = []
    ext = [pts[0], *pts, pts[-1]]
    for i in range(1, len(ext) - 2):
        p0, p1, p2, p3 = ext[i - 1], ext[i], ext[i + 1], ext[i + 2]
        for j in range(per):
            t = j / per
            t2, t3 = t * t, t * t * t
            out.append(
                tuple(
                    0.5
                    * (
                        (2 * p1[c])
                        + (-p0[c] + p2[c]) * t
                        + (2 * p0[c] - 5 * p1[c] + 4 * p2[c] - p3[c]) * t2
                        + (-p0[c] + 3 * p1[c] - 3 * p2[c] + p3[c]) * t3
                    )
                    for c in (0, 1)
                )
            )
    out.append(pts[-1])
    return out


def smooth(t: float) -> float:
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


def impossible_s(
    k: float, ox: float, oy: float, hairline: float, gap_scale: float = 1.0, split_at: float = 0.5
) -> list[tuple[str, str]]:
    """The s as filled shapes, following the impossible fork.

    A fold line (the edge between two faces of an extruded stroke) runs from the back
    terminal, 65 % of the way across the stroke. After split_at it opens sideways: the
    edge becomes a real gap, and the front end is two strokes with round A and B end faces.
    With hairline = 0 (small sizes) the back is plain solid and only the gap remains.
    """
    c = catmull(S_POINTS)
    seg = [math.dist(c[i], c[i + 1]) for i in range(len(c) - 1)]
    total = sum(seg)
    acc = [0.0]
    for s_ in seg:
        acc.append(acc[-1] + s_)
    rows = []
    for i, (x, y) in enumerate(c):
        a, b = c[max(i - 1, 0)], c[min(i + 1, len(c) - 1)]
        tx, ty = b[0] - a[0], b[1] - a[1]
        ln = math.hypot(tx, ty)
        tx, ty = tx / ln, ty / ln
        nx, ny = -ty, tx
        w = HSTROKE + (STEM - HSTROKE) * abs(ty)  # vertical parts as heavy as the stems
        t = acc[i] / total
        gap = 0.3 * w * gap_scale
        fold = -gap / 2  # the fold: fixed outer edge of prong B, 65 % across from prong A's side
        opening = smooth((t - split_at) / (1 - split_at)) if t > split_at else 0.0
        g = hairline + (gap - hairline) * opening
        rows.append((x, y, nx, ny, w, fold, g))

    def pt(r: tuple, off: float) -> tuple[float, float]:
        x, y, nx, ny = r[:4]
        return (ox + (x + nx * off) * k, oy + (y + ny * off) * k)

    # the gap lies between fold and fold + g (measured from the centre line, + is prong A)
    side_a = [pt(r, r[4] / 2) for r in rows], [pt(r, r[5] + r[6]) for r in rows]
    side_b = [pt(r, r[5]) for r in rows], [pt(r, -r[4] / 2) for r in rows]
    parts: list[tuple[str, str]] = []
    for outer, inner in (side_a, side_b):
        parts.append((INK, poly(outer + list(reversed(inner)))))
    if hairline <= 0:  # small sizes: close the stroke where the gap has not opened yet
        closed = [r for r in rows if r[6] < 0.05]
        parts.append(
            (
                INK,
                poly(
                    [pt(r, r[5] + 0.6) for r in closed]
                    + [pt(r, r[5] - 0.3) for r in reversed(closed)]
                ),
            )
        )
    # round end faces: an ellipse across each prong, its long axis on the stroke normal
    r = rows[-1]
    tx, ty = r[3], -r[2]  # stroke direction at the front end
    for lo, hi, color in ((r[5] + r[6], r[4] / 2, A), (-r[4] / 2, r[5], B)):
        cx, cy = pt(r, (lo + hi) / 2)
        major, minor = (hi - lo) / 2 * k, (hi - lo) / 2 * k * 0.55
        ring = []
        for j in range(36):
            a = 2 * math.pi * j / 36
            u, v = math.cos(a) * minor, math.sin(a) * major
            ring.append((cx + u * tx + v * r[2], cy + u * ty + v * r[3]))
        parts.append((color, poly(ring)))
    return parts


S_BOX = (1.3, -51.1, 49.8, 1.3)


def s_icon_svg(mono: bool, size: float, small: bool) -> str:
    sw, sh = S_BOX[2] - S_BOX[0], S_BOX[3] - S_BOX[1]
    k = size * 0.8 / max(sw, sh)
    ox = size / 2 - (S_BOX[0] + sw / 2) * k
    oy = size / 2 - (S_BOX[1] + sh / 2) * k
    parts = impossible_s(k, ox, oy, 0.0 if small else 0.9, 1.6 if small else 1.0)
    body = "\n".join(fill(d, INK if mono else c) for c, d in parts)
    return svg(body, "writeskew icon: the impossible s", size, size)


# --- D3: the pixel-first s -----------------------------------------------------------------

S_PX = [
    "................",
    ".....######.....",
    "...##########...",
    "..####....####..",
    "..###......###..",
    "..####..........",
    "...#########....",
    ".....#########..",
    "..........####..",
    "...........###..",
    "...........###..",
    "...........###..",
    ".AA#########....",
    ".........###....",
    ".BB########.....",
    "................",
]


def px_paths(grid: list[str], k: float, ox: float, oy: float, mono: bool) -> list[tuple[str, str]]:
    colours = {"#": INK, "A": A, "B": B, "F": F}
    out: dict[str, list[str]] = {}
    for y, row in enumerate(grid):
        x = 0
        while x < len(row):
            ch = row[x]
            if ch in colours:
                x2 = x
                while x2 < len(row) and row[x2] == ch:
                    x2 += 1
                col = INK if mono else colours[ch]
                out.setdefault(col, []).append(
                    box(ox + x * k, oy + y * k, ox + x2 * k, oy + (y + 1) * k)
                )
                x = x2
            else:
                x += 1
    return [(c, "".join(ds)) for c, ds in out.items()]


def px_svg(grid: list[str], mono: bool, title: str, size: float = 512.0) -> str:
    k = size / 16
    body = "\n".join(fill(d, c) for c, d in px_paths(grid, k, 0, 0, mono))
    return svg(body, title, size, size)


# --- wordmarks -----------------------------------------------------------------------------

WM_X, WM_Y, WM_H = 16.0, 92.0, 120.0


def word_except_s(scale: float, x: float, y: float) -> str:
    return "".join(
        transform_d(g["d"], scale, x + g["x"] * scale, y)
        for i, g in enumerate(RUN["glyphs"])
        if i != S_INDEX
    )


def wordmark_svg(direction: str, mono: bool) -> str:
    if direction == "d1":
        body, w, h = wild_overprint(False, mono)
        return svg(body, "writeskew wordmark: two writes, one cell", w, h)
    w = RUN["width"] + 2 * WM_X
    sx = WM_X + RUN["glyphs"][S_INDEX]["x"]
    parts = [(INK, word_except_s(1.0, WM_X, WM_Y))]
    if direction == "d2":
        parts += impossible_s(1.0, sx, WM_Y, 0.9)
    else:  # d3: the pixel s, one grid cell = 1/14 of the s height
        cell = (S_BOX[3] - S_BOX[1]) / 13.0
        parts += px_paths(S_PX, cell, sx + S_BOX[0] - 2 * cell, WM_Y + S_BOX[1] - cell, mono)
    body = "\n".join(fill(d, INK if mono else c) for c, d in parts)
    return svg(body, f"writeskew wordmark ({direction})", w, WM_H)


def write_marks() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    files = {
        "d1-icon.svg": fork_svg(False),
        "d1-icon-mono.svg": fork_svg(True),
        "d1-icon-16.svg": px_svg(FORK_PX, False, "writeskew icon 16 px: the fork"),
        "d1-icon-16-mono.svg": px_svg(FORK_PX, True, "writeskew icon 16 px: the fork"),
        "d2-icon.svg": s_icon_svg(False, 512, small=False),
        "d2-icon-mono.svg": s_icon_svg(True, 512, small=False),
        "d2-icon-16.svg": s_icon_svg(False, 64, small=True),
        "d2-icon-16-mono.svg": s_icon_svg(True, 64, small=True),
        "d3-icon.svg": px_svg(S_PX, False, "writeskew icon: the pixel s"),
        "d3-icon-mono.svg": px_svg(S_PX, True, "writeskew icon: the pixel s"),
        "d3-icon-16.svg": px_svg(S_PX, False, "writeskew icon 16 px: the pixel s", 16),
        "d3-icon-16-mono.svg": px_svg(S_PX, True, "writeskew icon 16 px: the pixel s", 16),
    }
    for d in ("d1", "d2", "d3"):
        files[f"{d}-wordmark.svg"] = wordmark_svg(d, False)
        files[f"{d}-wordmark-mono.svg"] = wordmark_svg(d, True)
    for name, body in files.items():
        (OUT / name).write_text(body, encoding="utf-8")
    print(f"wrote {len(files)} SVGs to {OUT}")


if __name__ == "__main__":
    {"marks": write_marks}[sys.argv[1]]()
