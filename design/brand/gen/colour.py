"""Colour round: three ways to give colour a job in the G1 "es" glyph, two palettes each.

  C1 overprint    the e and the s are two ink plates (buyer A, buyer B), both printed in full
                  at G1's spacing. Where both plates print, the colour is the real mix of the two
                  inks: multiply on a light page, screen (light adds) on a dark one. G1 trims the
                  e only because one ink cannot show two claims on one stroke; two inks can.
  C2 broken cell  the glyph sits in a rounded-square cell (a database cell). The collision drives
                  a wedge through the cell's top edge, in the failure colour.
  C3 loud cut     plain coloured letters. The collision becomes one straight cut through the
                  shared stroke, at 70 degrees (square to the font's 20 degree terminal cuts), in
                  the failure colour.

P1 is the earlier trio. P2 is a riso pair, magenta and orange plates that overprint to red,
with a failure red that passes 3:1 on both backgrounds. One colour: the collision is always a
knockout gap.

Build-time tools only (not project dependencies):

    uv run --with fonttools --with skia-pathops python design/brand/gen/colour.py \
        --font atkinson-hyperlegible-next-latin-800-normal.woff
"""

from __future__ import annotations

import argparse
import json
import math
import pathlib
from collections.abc import Callable

import glyph as G
import pathops

HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE.parent / "concepts" / "round-colour"
SHIFT = G.SHIFT["g1"]
HALO = G.HALO
INK = "currentColor"

THEMES = {
    "light": {"ink": "#1A1D21", "bg": "#FFFFFF"},
    "dark": {"ink": "#E6EDF3", "bg": "#0D1117"},
}
PALETTES = {
    "p1": {"a": "#3574E0", "b": "#B26A00", "f": "#D6336C"},
    "p2": {"a": "#C2259E", "b": "#D4670A", "f": "#D93D57"},
}
DIRECTIONS = ("c1", "c2", "c3")

CUT_ANGLE, CUT_WIDTH = 70.0, 96.0  # C3: the cut, font units
CELL_PAD, CELL_RADIUS = 95.0, 0.2  # C2 icon: padding around the glyph; corner radius / side
# C2 wordmark: the whole word is the value in one cell, drawn as the cell's border. (A cell
# around "es" alone, filled or as a border, read as writ-box-kew at 120 px.)
WORD_PAD, WORD_RADIUS, WORD_STROKE = 80.0, 150.0, 44.0
WEDGE_X, WEDGE_APEX, WEDGE_TAN = 497.0, 400.0, 0.266  # C2: the break, into the join
WEDGE_OUT, WORD_WEDGE_OUT = 60.0, 40.0  # how far it sticks out above the cell
WEDGE_GAP = 28.0


# --- colour ------------------------------------------------------------------------------


def rgb(h: str) -> list[float]:
    return [int(h[i : i + 2], 16) / 255 for i in (1, 3, 5)]


def hexc(c: list[float]) -> str:
    return "#" + "".join(f"{round(max(0.0, min(1.0, v)) * 255):02X}" for v in c)


def mix(a: str, b: str, theme: str) -> str:
    """Two inks on one spot: multiply on paper (light), screen on a dark screen."""
    if theme == "light":
        return hexc([x * y for x, y in zip(rgb(a), rgb(b), strict=True)])
    return hexc([1 - (1 - x) * (1 - y) for x, y in zip(rgb(a), rgb(b), strict=True)])


def fill(role: str, palette: str, theme: str) -> str:
    p, t = PALETTES[palette], THEMES[theme]
    if role in ("ink", "cell"):
        return t["ink"]
    if role == "mix":
        return mix(p["a"], p["b"], theme)
    return p[role]


# --- shapes ------------------------------------------------------------------------------

Parts = list[tuple[str, pathops.Path]]  # role and shape, in drawing order


def poly(pts: list[tuple[float, float]]) -> pathops.Path:
    p = pathops.Path()
    p.moveTo(*pts[0])
    for q in pts[1:]:
        p.lineTo(*q)
    p.close()
    return p


def rrect(x0: float, y0: float, x1: float, y1: float, r: float) -> pathops.Path:
    k = 0.5523 * r  # cubic handle for a quarter circle
    p = pathops.Path()
    p.moveTo(x0 + r, y0)
    p.lineTo(x1 - r, y0)
    p.cubicTo(x1 - r + k, y0, x1, y0 + r - k, x1, y0 + r)
    p.lineTo(x1, y1 - r)
    p.cubicTo(x1, y1 - r + k, x1 - r + k, y1, x1 - r, y1)
    p.lineTo(x0 + r, y1)
    p.cubicTo(x0 + r - k, y1, x0, y1 - r + k, x0, y1 - r)
    p.lineTo(x0, y0 + r)
    p.cubicTo(x0, y0 + r - k, x0 + r - k, y0, x0 + r, y0)
    p.close()
    return p


def g1_base(font: G.Font) -> tuple[pathops.Path, pathops.Path, pathops.Path]:
    """G1 unchanged: the trimmed e, the s with the stroke both letters claim, the one-colour
    glyph."""
    parts, mono = G.g1(font, SHIFT)
    (_, e_trim), (_, s), (_, shared) = parts
    return e_trim, G.union(s, shared), mono


def c1(font: G.Font) -> tuple[Parts, pathops.Path]:
    e, s = font.path("e"), font.path("s").transform(translateX=SHIFT)
    overlap = G.inter(e, s)
    mono = G.union(s, G.diff(e, G.dilate(s, HALO)))
    return [("a", e), ("b", s), ("mix", overlap)], mono


def cut_band() -> pathops.Path:
    a = math.radians(CUT_ANGLE)
    cx, cy, length = 484.0, 250.0, 420.0  # through the middle of the shared stroke
    dx, dy = math.cos(a) * length, math.sin(a) * length
    nx, ny = math.sin(a) * CUT_WIDTH / 2, -math.cos(a) * CUT_WIDTH / 2
    band = poly(
        [
            (cx - dx + nx, cy - dy + ny),
            (cx + dx + nx, cy + dy + ny),
            (cx + dx - nx, cy + dy - ny),
            (cx - dx - nx, cy - dy - ny),
        ]
    )
    return G.inter(band, G.rect(-1000, -13, 3000, 511))  # inside the letters' height only


def c3(font: G.Font) -> tuple[Parts, pathops.Path]:
    e, s, mono_g1 = g1_base(font)
    band = cut_band()
    keep = G.dilate(band, HALO)
    return [("a", G.diff(e, keep)), ("b", G.diff(s, keep)), ("f", band)], G.diff(mono_g1, band)


def wedge(top: float, out: float) -> pathops.Path:
    """The break: a wedge from above the cell's top edge down into the join."""
    y = top + out
    half = (y - WEDGE_APEX) * WEDGE_TAN
    return poly([(WEDGE_X - half, y), (WEDGE_X + half, y), (WEDGE_X, WEDGE_APEX)])


def c2_cell(
    font: G.Font, cell: pathops.Path, filled: bool, out: float
) -> tuple[Parts, pathops.Path]:
    e, s, mono_g1 = g1_base(font)
    w = wedge(cell.bounds[3], out)
    keep = G.dilate(w, WEDGE_GAP)
    parts = [
        ("cell", G.diff(cell, keep)),
        ("a", G.diff(e, keep)),
        ("b", G.diff(s, keep)),
        ("f", w),
    ]
    if filled:  # letters and break knocked out of the cell
        mono = G.diff(G.diff(cell, G.diff(mono_g1, keep)), w)
    else:  # border and letters in ink, the break a gap through both
        mono = G.diff(G.union(cell, mono_g1), keep)
    return parts, mono


def icon_cell() -> pathops.Path:
    x0, y0, x1, y1 = 28.0, -13.0, 903.0, 511.0  # the glyph's bounds
    side = (x1 - x0) + 2 * CELL_PAD
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    return rrect(cx - side / 2, cy - side / 2, cx + side / 2, cy + side / 2, side * CELL_RADIUS)


def word_cell(left: float, right: float, top: float) -> pathops.Path:
    """The border of a cell around the whole word (edges relative to the e's origin)."""
    x0, y0, x1, y1 = left - WORD_PAD, -13.0 - WORD_PAD, right + WORD_PAD, top + WORD_PAD
    t = WORD_STROKE
    outer = rrect(x0, y0, x1, y1, WORD_RADIUS)
    return G.diff(outer, rrect(x0 + t, y0 + t, x1 - t, y1 - t, WORD_RADIUS - t))


def build(font: G.Font, d: str) -> tuple[Parts, pathops.Path]:
    """The glyph as an icon (C2: in its filled square cell)."""
    if d == "c1":
        return c1(font)
    if d == "c3":
        return c3(font)
    return c2_cell(font, icon_cell(), True, WEDGE_OUT)


# --- output ------------------------------------------------------------------------------


def mapping(
    fit: tuple[float, float, float, float],
    size: float,
    hint: bool,
    sil: pathops.Path,
    extra_x: tuple[float, ...] = (),
    extra_y: tuple[float, ...] = (),
    margin: float = 0.06,
) -> Callable[[float, float], tuple[float, float]]:
    """Fit a box into size x size. With hint, snap the stems, the horizontal strokes, the
    baseline, the x-height and any extra edges (the cell) to whole pixels; interpolate the rest
    (see glyph.icon_mapping)."""
    x0, y0, x1, y1 = fit
    k = size * (1 - 2 * margin) / max(x1 - x0, y1 - y0)
    ox, oy = size / 2 - (x0 + x1) / 2 * k, size / 2 + (y0 + y1) / 2 * k

    def px(x: float) -> float:
        return x * k + ox

    def py(y: float) -> float:
        return oy - y * k

    if not hint:
        return lambda x, y: (px(x), py(y))
    xe = [*G.crossings(sil, "y", 250.0), *extra_x]
    ye = [*G.crossings(sil, "x", 290.0), 0.0, 496.0, *extra_y]
    fx = G.piecewise(G.dedupe([(px(v), round(px(v))) for v in xe]))
    fy = G.piecewise(G.dedupe([(py(v), round(py(v))) for v in ye]))
    return lambda x, y: (fx(px(x)), fy(py(y)))


def icon_fit(d: str, parts: Parts) -> tuple[tuple[float, float, float, float], float, tuple]:
    """(box to fit, margin, extra hint edges) for an icon."""
    if d == "c2":
        x0, y0, x1, y1 = icon_cell().bounds
        o = WEDGE_OUT
        return (x0 - o, y0 - o, x1 + o, y1 + o), 0.0, ((x0, x1), (y0, y1))
    return G.bbox([p for _, p in parts]), 0.06, ((), ())


def glyph_sil(font: G.Font) -> pathops.Path:
    e, s, _ = g1_base(font)
    return G.union(e, s)


def paths(parts: Parts, fn: Callable, palette: str | None, theme: str | None) -> str:
    out = []
    for role, p in parts:
        if not list(p.contours):
            continue
        col = INK if palette is None or theme is None else fill(role, palette, theme)
        out.append(f'  <path fill="{col}" d="{G.to_d(p, fn)}"/>')
    return "\n".join(out)


def icon_svg(
    font: G.Font, d: str, palette: str | None, theme: str | None, size: int, hint: bool
) -> str:
    parts, mono = build(font, d)
    fit, margin, (ex, ey) = icon_fit(d, parts)
    fn = mapping(fit, size, hint, glyph_sil(font), ex, ey, margin)
    body = paths(parts if palette else [("ink", mono)], fn, palette, theme)
    label = f"{palette} {theme}" if palette else "one colour"
    return G.svg(
        body, f"writeskew {d} {label}, {size} px" + (", hinted" if hint else ""), size, size
    )


def wordmark_svg(
    font: G.Font, positions: list[float], d: str, palette: str | None, theme: str | None
) -> str:
    pad, k = 160.0, 0.1  # output units: a 100 px font size, like the earlier rounds
    delta = SHIFT - font.adv("e")
    layout = []
    for idx, ch in enumerate(G.WORD):
        if idx in (G.E_I, G.S_I):
            continue
        layout.append((ch, positions[idx] + (delta if idx > G.S_I else 0.0)))
    ex = positions[G.E_I]
    first, last = layout[0], layout[-1]
    if d == "c2":
        cell = word_cell(
            first[1] + font.bounds(first[0])[0] - ex,
            last[1] + font.bounds(last[0])[2] - ex,
            max(font.bounds(ch)[3] for ch in G.WORD),
        )
        parts, mono = c2_cell(font, cell, False, WORD_WEDGE_OUT)
    else:
        parts, mono = build(font, d)
    width = (last[1] + font.adv(last[0]) + 2 * pad) * k

    def at(dx: float) -> Callable[[float, float], tuple[float, float]]:
        return lambda x, y: ((x + dx + pad) * k, (920 - y) * k)

    ink = INK if palette is None or theme is None else THEMES[theme]["ink"]
    word = "".join(G.to_d(font.path(ch), at(x)) for ch, x in layout)
    body = [f'  <path fill="{ink}" d="{word}"/>']
    body.append(paths(parts if palette else [("ink", mono)], at(ex), palette, theme))
    label = f"{palette} {theme}" if palette else "one colour"
    return G.svg("\n".join(body), f"writeskew wordmark {d} {label}", width, 120.0)


def glyph_svg(font: G.Font, d: str, palette: str | None, theme: str | None) -> str:
    return icon_svg(font, d, palette, theme, 512, False)


MOTION = "c2", "p2"  # the strongest cell that passes every gate (see colour_sheet.py)
MOTION_CSS = """
.cell{{fill:{ink_l}}} .a{{fill:{a}}} .b{{fill:{b}}} .f{{fill:{f}}} .before{{opacity:0}}
@media (prefers-color-scheme:dark){{.cell{{fill:{ink_d}}}}}
@media (prefers-reduced-motion:no-preference){{
.before{{animation:before 2s linear both}} .after{{animation:after 2s linear both}}
.e-in{{animation:e-in 2s both}} .s-in{{animation:s-in 2s both}}
.drop{{animation:drop 2s both}} .e-kick{{animation:e-kick 2s both}}
.s-kick{{animation:s-kick 2s both}}
}}
@keyframes before{{0%,49.9%{{opacity:1}}50%,100%{{opacity:0}}}}
@keyframes after{{0%,49.9%{{opacity:0}}50%,100%{{opacity:1}}}}
@keyframes e-in{{0%{{transform:translateX(-{far}px);
animation-timing-function:cubic-bezier(.45,0,.9,.55)}}50%,100%{{transform:none}}}}
@keyframes s-in{{0%{{transform:translateX({far}px);
animation-timing-function:cubic-bezier(.45,0,.9,.55)}}50%,100%{{transform:none}}}}
@keyframes drop{{0%,50%{{transform:translateY(-{drop}px);
animation-timing-function:cubic-bezier(.3,0,.2,1)}}57%{{transform:translateY(8px)}}
62%,100%{{transform:none}}}}
@keyframes e-kick{{0%,50%{{transform:translateX(-7px)}}60%,100%{{transform:none}}}}
@keyframes s-kick{{0%,50%{{transform:translateX(7px)}}60%,100%{{transform:none}}}}
"""


def motion_svg(font: G.Font) -> str:
    """About 2 s, once: the e and the s arrive from both sides of the cell, collide at 1 s, the
    wedge breaks the cell's edge. With no animation (prefers-reduced-motion, or a viewer that
    does not run CSS) only the finished mark shows; it is also the last frame."""
    d, p = MOTION
    pal = PALETTES[p]
    parts, _ = build(font, d)
    fit, margin, _ = icon_fit(d, parts)
    fn = mapping(fit, 512, False, glyph_sil(font), (), (), margin)
    cell = icon_cell()
    e_full, s_full = font.path("e"), font.path("s").transform(translateX=SHIFT)
    css = MOTION_CSS.format(
        ink_l=THEMES["light"]["ink"], ink_d=THEMES["dark"]["ink"], far=215, drop=170, **pal
    )
    role = dict(parts)
    body = [
        f"  <style>{css}</style>",
        f'  <defs><clipPath id="in"><path d="{G.to_d(cell, fn)}"/></clipPath></defs>',
        '  <g class="before">',
        f'    <path class="cell" d="{G.to_d(cell, fn)}"/>',
        '    <g clip-path="url(#in)">',
        f'      <path class="a e-in" d="{G.to_d(e_full, fn)}"/>',
        f'      <path class="b s-in" d="{G.to_d(s_full, fn)}"/>',
        "    </g>",
        "  </g>",
        '  <g class="after">',
        f'    <path class="cell" d="{G.to_d(role["cell"], fn)}"/>',
        f'    <path class="a e-kick" d="{G.to_d(role["a"], fn)}"/>',
        f'    <path class="b s-kick" d="{G.to_d(role["b"], fn)}"/>',
        f'    <path class="f drop" d="{G.to_d(role["f"], fn)}"/>',
        "  </g>",
    ]
    return G.svg("\n".join(body), "writeskew: two writes collide in one cell", 512, 512)


def facts() -> dict:
    out: dict = {"palettes": PALETTES, "themes": THEMES, "mix": {}}
    for p, c in PALETTES.items():
        out["mix"][p] = {t: mix(c["a"], c["b"], t) for t in THEMES}
    out["c3_cut"] = {"angle_deg": CUT_ANGLE, "width": CUT_WIDTH}
    out["c2_cell"] = {"pad": CELL_PAD, "radius_of_side": CELL_RADIUS, "wedge_out": WEDGE_OUT}
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--font", required=True, help="Atkinson Hyperlegible Next 800 woff")
    a = ap.parse_args()
    font = G.Font(a.font)
    OUT.mkdir(parents=True, exist_ok=True)
    glyphs = json.loads((HERE / "data" / "glyphs.json").read_text())["wordmark_extra"]["glyphs"]
    positions = [g["x"] * 10 for g in glyphs]  # HarfBuzz positions, font units
    files: dict[str, str] = {}
    for d in DIRECTIONS:
        for p in PALETTES:
            for t in THEMES:
                files[f"{d}-{p}-glyph-{t}.svg"] = glyph_svg(font, d, p, t)
                for size in (16, 32):
                    files[f"{d}-{p}-icon-{size}-{t}.svg"] = icon_svg(font, d, p, t, size, True)
                files[f"{d}-{p}-wordmark-{t}.svg"] = wordmark_svg(font, positions, d, p, t)
        files[f"{d}-mono-glyph.svg"] = glyph_svg(font, d, None, None)
        for size in (16, 32):
            files[f"{d}-mono-icon-{size}.svg"] = icon_svg(font, d, None, None, size, True)
        files[f"{d}-mono-wordmark.svg"] = wordmark_svg(font, positions, d, None, None)
    files[f"{MOTION[0]}-{MOTION[1]}-motion.svg"] = motion_svg(font)
    for name, body in files.items():
        (OUT / name).write_text(body, encoding="utf-8")
    (HERE / "data" / "colour.json").write_text(json.dumps(facts(), indent=1) + "\n")
    print(f"wrote {len(files)} SVGs to {OUT}")
    print(json.dumps(facts()["mix"], indent=1))


if __name__ == "__main__":
    main()
