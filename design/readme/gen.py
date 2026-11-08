"""The README's how-it-works picture: one at a time vs. all at once (task S1-E-04).

Writes design/readme/how-it-works.svg (light) and how-it-works-dark.svg (dark). The numbers
come from tests/fixtures/finding_ws001.json and the colours from design/tokens.css, so the
picture cannot drift from the report. The text is Atkinson Hyperlegible Next, drawn as
outlines (one <path> per glyph in <defs>, placed with <use>), so it looks the same on every
GitHub client and needs no font.

Build-time tools only (not project dependencies). The fonts are SIL OFL, from
`npm pack @fontsource/atkinson-hyperlegible-next`:

    uv run --with fonttools --with uharfbuzz python design/readme/gen.py \
        --regular atkinson-hyperlegible-next-latin-400-normal.woff \
        --heavy atkinson-hyperlegible-next-latin-800-normal.woff

Check the result with `python design/readme/check.py` (standard library only).
"""

from __future__ import annotations

import argparse
import io
import json
import pathlib
import re
from dataclasses import dataclass, field

import uharfbuzz as hb
from fontTools.pens.basePen import BasePen
from fontTools.ttLib import TTFont

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FIXTURE = ROOT / "tests" / "fixtures" / "finding_ws001.json"
TOKENS = ROOT / "design" / "tokens.css"

W = 720  # viewBox width. On a phone GitHub shows it about 343 px wide (scale 0.48)
PAD = 44
X0, X1 = PAD, W - PAD
MIN_TEXT = 26  # smallest font size in the picture: 12.4 px on a 343 px wide phone

COLOURS = [
    "paper", "paper-raised", "paper-sunken", "rule", "rule-strong", "ink", "ink-muted",
    "ink-subtle", "buyer-a", "buyer-b", "buyer-a-tint", "buyer-b-tint", "failure",
    "failure-wash", "failure-solid", "on-solid",
]  # fmt: skip


# --- inputs -----------------------------------------------------------------------------


def tokens(theme: str) -> dict[str, str]:
    """The colour tokens of one theme, read from tokens.css."""
    css = TOKENS.read_text()
    block = {
        "light": r":root\s*\{(.*?)\n\}",
        "dark": r':root\[data-theme="dark"\]\s*\{(.*?)\n\}',
    }[theme]
    body = re.search(block, css, re.S)
    assert body, f"no {theme} block in tokens.css"
    found = dict(re.findall(r"--([a-z-]+):\s*(#[0-9A-Fa-f]{6})", body.group(1)))
    return {name: found[name] for name in COLOURS}


@dataclass(frozen=True)
class Story:
    stock: int
    buyers: int
    serial_orders: int
    burst_orders: int
    route: str


def story() -> Story:
    f = json.loads(FIXTURE.read_text())
    stock = f["boundary"][0]["set"]["stock"]
    return Story(
        stock=stock,
        buyers=f["n"],
        serial_orders=f["serial"]["metrics"]["orders.count"],
        burst_orders=f["worst_burst"]["metrics"]["orders.count"],
        route=f["route"],
    )


# --- type -------------------------------------------------------------------------------


class RelPen(BasePen):
    """Glyph outlines as short SVG path data: relative commands, whole font units, y down.

    Relative integers are about a third smaller than SVGPathPen's absolute output, which
    keeps both pictures under the 30 KB budget.
    """

    def __init__(self, glyphs) -> None:
        super().__init__(glyphs)
        self.out: list[tuple[str, list[int]]] = []
        self.at = (0, 0)
        self.start = (0, 0)

    def _rel(self, *pts: tuple[float, float]) -> list[int]:
        ox, oy = self.at
        vals = []
        for x, y in pts:
            vals += [round(x) - ox, -round(y) - oy]
        self.at = (round(pts[-1][0]), -round(pts[-1][1]))
        return vals

    def _moveTo(self, pt):
        self.out.append(("m", self._rel(pt)))
        self.start = self.at

    def _lineTo(self, pt):
        dx, dy = self._rel(pt)
        if dy == 0:
            self.out.append(("h", [dx]))
        elif dx == 0:
            self.out.append(("v", [dy]))
        else:
            self.out.append(("l", [dx, dy]))

    def _qCurveToOne(self, c, end):
        ox, oy = self.at
        cx, cy = round(c[0]) - ox, -round(c[1]) - oy
        self.out.append(("q", [cx, cy, *self._rel(end)]))

    def _curveToOne(self, c1, c2, end):
        ox, oy = self.at
        a = [round(c1[0]) - ox, -round(c1[1]) - oy, round(c2[0]) - ox, -round(c2[1]) - oy]
        self.out.append(("c", [*a, *self._rel(end)]))

    def _closePath(self):
        self.out.append(("z", []))
        self.at = self.start

    def d(self) -> str:
        out, prev = "", ""
        for cmd, vals in self.out:
            if cmd != prev or cmd == "m":
                out += cmd
            for v in vals:
                t = str(v)
                out += t if (out[-1].isalpha() or t[0] == "-") else " " + t
            prev = cmd
        return out


class Face:
    """One weight of the font: shapes text with HarfBuzz, keeps the glyphs it used."""

    def __init__(self, path: str, key: str) -> None:
        tt = TTFont(path)
        tt.flavor = None
        buf = io.BytesIO()
        tt.save(buf)
        self.key = key
        self.upm = tt["head"].unitsPerEm
        self.font = hb.Font(hb.Face(hb.Blob(buf.getvalue())))
        self.glyphs = tt.getGlyphSet()
        self.order = tt.getGlyphOrder()
        self.used: dict[int, str] = {}

    def shape(self, text: str) -> tuple[list[tuple[int, int]], int]:
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        hb.shape(self.font, buf, {"kern": True, "liga": False})
        x, out = 0, []
        for info, pos in zip(buf.glyph_infos, buf.glyph_positions, strict=True):
            out.append((info.codepoint, x + pos.x_offset))
            x += pos.x_advance
        return out, x

    def width(self, text: str, size: float) -> float:
        return self.shape(text)[1] * size / self.upm

    def ref(self, gid: int) -> str:
        """The id of the glyph's <path>, drawing it the first time. A space has no path."""
        if gid not in self.used:
            pen = RelPen(self.glyphs)
            self.glyphs[self.order[gid]].draw(pen)
            self.used[gid] = pen.d()
        return f"{self.key}{gid}"

    def defs(self) -> str:
        return "".join(f'<path id="{self.key}{gid}" d="{d}"/>' for gid, d in self.used.items() if d)


def use(ref: str, x: int) -> str:
    return f'<use href="#{ref}" x="{x}"/>' if x else f'<use href="#{ref}"/>'


def num(v: float) -> str:
    return f"{v:.1f}".rstrip("0").rstrip(".")


@dataclass
class Canvas:
    t: dict[str, str]
    faces: dict[str, Face]
    body: list[str] = field(default_factory=list)
    sizes: list[float] = field(default_factory=list)

    def add(self, s: str) -> None:
        self.body.append(s)

    def text(
        self, s: str, x: float, y: float, size: float, weight: str, colour: str, end=False
    ) -> float:
        """Draw text with its baseline at y; returns the x where it ends."""
        face = self.faces[weight]
        run, adv = face.shape(s)
        k = size / face.upm
        if end:
            x -= adv * k
        refs = [(face.ref(g), g, gx) for g, gx in run]
        uses = "".join(use(ref, gx) for ref, g, gx in refs if face.used[g])
        self.add(
            f'<g fill="{self.t[colour]}" transform="translate({num(x)} {num(y)}) '
            f'scale({k:.4f})">{uses}</g>'
        )
        self.sizes.append(size)
        return x + adv * k


def cell(x: float, y: float, side: float, fill: str, stroke: str = "", sw: float = 0) -> str:
    """A rounded square like the mark's cell: corner radius one fifth of the side."""
    r = side / 5
    paint = f'fill="{fill}"' + (f' stroke="{stroke}" stroke-width="{sw}"' if stroke else "")
    return (
        f'<rect x="{num(x)}" y="{num(y)}" width="{num(side)}" height="{num(side)}" '
        f'rx="{num(r)}" {paint}/>'
    )


def wedge(x: float, y: float, side: float, fill: str) -> str:
    """The brand's break: a notch through the top edge of a cell (as in the report)."""
    w, h = side * 0.34, side * 0.54
    cx = x + side / 2
    return (
        f'<path d="M{num(cx - w / 2)} {num(y - 1)}H{num(cx + w / 2)}L{num(cx)} {num(y + h)}Z" '
        f'fill="{fill}"/>'
    )


def arrow(x: float, y: float, length: float, colour: str, stem: float) -> str:
    """A right arrow drawn to the font's stem weight (the font has no arrow glyph)."""
    head = stem * 2.6
    return (
        f'<path d="M{num(x)} {num(y)}H{num(x + length - stem)}M{num(x + length - head)} '
        f"{num(y - head)}L{num(x + length - stem * 0.4)} {num(y)}L{num(x + length - head)} "
        f'{num(y + head)}" fill="none" stroke="{colour}" stroke-width="{num(stem)}" '
        f'stroke-linecap="round" stroke-linejoin="round"/>'
    )


# --- the picture ------------------------------------------------------------------------

BUYERS = ["buyer-a", "buyer-b", "buyer-a-tint", "buyer-b-tint"]  # brand.md: A, B, tints
SIDE = 22  # a request
ORDER = 28  # an order
STEM = 2.6  # arrow stroke, close to the regular weight's stem at 26 px


def row(c: Canvas, label: str, top: float, height: float) -> None:
    """A row label, the "time" key, and the track. x is time; both rows share it."""
    c.text(label, X0, top - 18, 30, "heavy", "ink")
    end = c.text("time", X1 - 42, top - 18, 26, "regular", "ink-subtle", end=True)
    c.add(arrow(end + 8, top - 27, 34, c.t["ink-subtle"], STEM))
    c.add(
        f'<rect x="{X0}" y="{num(top)}" width="{X1 - X0}" height="{num(height)}" rx="12" '
        f'fill="{c.t["paper-sunken"]}"/>'
    )


def result(c: Canvas, n: int, y: float) -> float:
    end = c.text(str(n), X0, y, 52, "heavy", "ink")
    return c.text("order" if n == 1 else "orders", end + 10, y, 30, "heavy", "ink")


def picture(theme: str, faces: dict[str, Face], st: Story) -> tuple[str, list[float]]:
    t = tokens(theme)
    c = Canvas(t, faces)
    first = X0 + 14
    step = (X1 - 14 - SIDE - first) / (st.buyers - 1)

    # 1. The setup, in the words of the finding.
    c.text(st.route, X0, 72, 26, "regular", "ink-muted")
    copies = "copy" if st.stock == 1 else "copies"
    c.text(f"{st.stock} {copies} in stock. {st.buyers} buyers.", X0, 116, 38, "heavy", "ink")

    # Where the order cells start: after the wider of the two result labels.
    widths = [
        faces["heavy"].width(str(n), 52) + 10 + faces["heavy"].width(w, 30)
        for n, w in ((st.serial_orders, "order"), (st.burst_orders, "orders"))
    ]
    ox = X0 + max(widths) + 26
    ostep = min(36.0, (X1 - ORDER - ox) / max(st.burst_orders - 1, 1))

    # 2. One at a time: 20 requests, each after the last.
    top1, h1 = 196, 48
    row(c, "One at a time", top1, h1)
    for i in range(st.buyers):
        c.add(cell(first + i * step, top1 + (h1 - SIDE) / 2, SIDE, t[BUYERS[i % 4]]))
    refused = st.buyers - st.serial_orders
    c.text(
        f"{st.serial_orders} gets the book. {refused} are told it is sold out.",
        X0, top1 + h1 + 36, 26, "regular", "ink-muted",
    )  # fmt: skip
    ry1 = top1 + h1 + 110
    result(c, st.serial_orders, ry1)
    for i in range(st.serial_orders):
        c.add(cell(ox + i * ostep, ry1 - ORDER, ORDER, t["ink"]))

    # 3. All at once: the same 20 requests piled into one moment, like a stack of cards
    # seen from the side. Each card is edged in the track colour so all 20 stay countable.
    # The race window behind them is hatched (tokens: --race-hatch), clipped to the track.
    top2, h2 = ry1 + 86, 140
    row(c, "All at once", top2, h2)
    gap = 5.4
    pile_h = SIDE + gap * (st.buyers - 1)
    win_x, win_w = X0, first - X0 + SIDE + 1.6 + 14
    c.add(
        f'<clipPath id="track"><rect x="{X0}" y="{num(top2)}" width="{X1 - X0}" '
        f'height="{h2}" rx="12"/></clipPath>'
        f'<rect x="{num(win_x)}" y="{num(top2)}" width="{num(win_w)}" height="{h2}" '
        f'fill="url(#hatch)" clip-path="url(#track)"/>'
    )
    py = top2 + (h2 - pile_h) / 2
    for i in range(st.buyers):
        jitter = (0.0, 1.2, 0.4, 1.6)[i % 4]
        c.add(cell(first + jitter, py + i * gap, SIDE, t[BUYERS[i % 4]], t["paper-sunken"], 1.2))
    lx = win_x + win_w + 22
    c.text(f"{st.buyers} requests", lx, top2 + 62, 30, "heavy", "ink")
    c.text("in the same moment.", lx, top2 + 96, 26, "regular", "ink-muted")

    ry2 = top2 + h2 + 84
    result(c, st.burst_orders, ry2)
    for i in range(st.burst_orders):
        x = ox + i * ostep
        if i < st.stock:
            c.add(cell(x, ry2 - ORDER, ORDER, t["ink"]))
        else:  # an order for a book that is not there: broken, like a broken burst
            c.add(cell(x, ry2 - ORDER, ORDER, t["failure"]))
            c.add(wedge(x, ry2 - ORDER, ORDER, t["paper"]))
    extra = st.burst_orders - st.stock
    bx0, bx1, by = ox + st.stock * ostep, ox + (st.burst_orders - 1) * ostep + ORDER, ry2 + 14
    c.add(
        f'<path d="M{num(bx0)} {num(by)}v8H{num(bx1)}v-8" fill="none" '
        f'stroke="{t["rule-strong"]}" stroke-width="1.5"/>'
    )
    c.text(f"{extra} more orders than books", bx0, by + 40, 26, "regular", "ink-muted")

    # 4. The verdict: the results differ, so it is a bug.
    vy = by + 76
    c.add(f'<path d="M{X0} {num(vy)}H{X1}" stroke="{t["rule"]}" stroke-width="1.5"/>')
    vy += 30
    label = "Different"
    bw = faces["heavy"].width(label, 30) + 26 + 34 + faces["heavy"].width("bug", 30) + 44
    c.add(
        f'<rect x="{X0}" y="{num(vy)}" width="{num(bw)}" height="52" rx="10" '
        f'fill="{t["failure-solid"]}"/>'
    )
    end = c.text(label, X0 + 22, vy + 36, 30, "heavy", "on-solid")
    c.add(arrow(end + 13, vy + 26, 34, t["on-solid"], 3.4))
    c.text("bug", end + 13 + 34 + 13, vy + 36, 30, "heavy", "on-solid")
    c.text("so writeskew reports it.", X0 + bw + 18, vy + 35, 26, "regular", "ink-muted")
    height = vy + 52 + PAD

    hatch = (
        '<pattern id="hatch" width="8" height="8" patternUnits="userSpaceOnUse" '
        f'patternTransform="rotate(45)"><rect width="8" height="8" fill="{t["failure-wash"]}"/>'
        f'<rect width="2.5" height="8" fill="{t["failure"]}"/></pattern>'
    )
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{num(height)}" '
        f'viewBox="0 0 {W} {num(height)}" role="img" aria-labelledby="t">'
        f'<title id="t">{ALT}</title>'
        f"<defs>{hatch}{faces['regular'].defs()}{faces['heavy'].defs()}</defs>"
        f'<rect x="0.75" y="0.75" width="{W - 1.5}" height="{num(height - 1.5)}" rx="24" '
        f'fill="{t["paper"]}" stroke="{t["rule"]}" stroke-width="1.5"/>'
        + "".join(c.body)
        + "</svg>\n"
    )
    return svg, c.sizes


ALT = (
    "With 1 copy in stock, 20 buyers send the same order. Sent one at a time, 1 order is "
    "made and 19 buyers are told it is sold out. Sent all at once, 14 orders are made for "
    "the 1 copy. The results differ, so writeskew reports a bug."
)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--regular", required=True, help="Atkinson Hyperlegible Next 400 .woff")
    ap.add_argument("--heavy", required=True, help="Atkinson Hyperlegible Next 800 .woff")
    args = ap.parse_args()
    st = story()
    for theme, name in (("light", "how-it-works.svg"), ("dark", "how-it-works-dark.svg")):
        faces = {"regular": Face(args.regular, "r"), "heavy": Face(args.heavy, "h")}
        svg, sizes = picture(theme, faces, st)
        assert min(sizes) >= MIN_TEXT, f"text smaller than {MIN_TEXT}"
        out = HERE / name
        out.write_text(svg)
        print(f"{out.relative_to(ROOT)}  {len(svg.encode()):,} bytes  smallest text {min(sizes)}")


if __name__ == "__main__":
    main()
