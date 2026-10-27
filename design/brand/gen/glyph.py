"""Glyph round: one custom "es" glyph, built from the real Atkinson Hyperlegible Next
ExtraBold outlines with boolean path operations, in three directions:

  G1  shared stroke: the s sits where its left stroke and the e's right stroke coincide,
      so both letters claim one stroke (the collision); the e's tail flows into the s.
  G2  smooth overlap: both letters whole; the s overlaps the e; the overlap is the collision.
      Large wordmark: the full D1 collision. Medium wordmark: 50 units (5 at a 100 px size).
  G3  interlock: the e and s cross twice, over and under, like two links.

Two colour treatments: t1 (ink, collision in failure) and t2 (e buyer A, s buyer B,
collision failure). One colour: the collision is a knockout gap, never a blob.

Build-time tools only (not project dependencies):

    uv run --with fonttools --with skia-pathops python design/brand/gen/glyph.py \
        --font atkinson-hyperlegible-next-latin-800-normal.woff
"""

from __future__ import annotations

import argparse
import itertools
import json
import math
import pathlib
from collections.abc import Callable

import pathops
from fontTools.pens.basePen import BasePen
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.recordingPen import RecordingPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont

HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE.parent / "concepts" / "round-glyph"
WORD = "writeskew"
E_I, S_I = 4, 5
INK, A, B, F = "currentColor", "#3574E0", "#B26A00", "#D6336C"
HALO = 26.0  # one-colour knockout gap, font units (1000 per em)

# where the s starts, measured from the e's origin, in font units (the e advance is 576)
SHIFT = {
    "g1": 390.0,  # the s's left stroke lies on the e's right stroke: one shared stroke
    "g2_large": 242.0,  # 0.42 of the e's cell: the full D1 collision
    "g2_medium": None,  # computed: the s overlaps the e's outline by 50 units
    "g2_icon": 424.0,  # 120 units of overlap, so the collision still shows at 16 px
    "g3": 410.0,  # two clean crossings: upper (the s on top) and lower (the e on top)
}
MEDIUM_OVERLAP = 50.0


class Font:
    def __init__(self, path: str) -> None:
        self.tt = TTFont(path)
        self.gs = self.tt.getGlyphSet()
        self.cmap = self.tt.getBestCmap()
        self.hmtx = self.tt["hmtx"]
        self.upm = self.tt["head"].unitsPerEm
        self.xheight = self.tt["OS/2"].sxHeight

    def name(self, ch: str) -> str:
        return self.cmap[ord(ch)]

    def path(self, ch: str) -> pathops.Path:
        p = pathops.Path()
        self.gs[self.name(ch)].draw(p.getPen(glyphSet=self.gs))
        return p

    def adv(self, ch: str) -> int:
        return self.hmtx[self.name(ch)][0]

    def bounds(self, ch: str) -> tuple[float, float, float, float]:
        bp = BoundsPen(self.gs)
        self.gs[self.name(ch)].draw(bp)
        return bp.bounds


def op(a: pathops.Path, b: pathops.Path, kind: pathops.PathOp) -> pathops.Path:
    return pathops.op(a, b, kind)


def union(*ps: pathops.Path) -> pathops.Path:
    out = ps[0]
    for p in ps[1:]:
        out = op(out, p, pathops.PathOp.UNION)
    return out


def inter(a: pathops.Path, b: pathops.Path) -> pathops.Path:
    return op(a, b, pathops.PathOp.INTERSECTION)


def diff(a: pathops.Path, b: pathops.Path) -> pathops.Path:
    return op(a, b, pathops.PathOp.DIFFERENCE)


def dilate(p: pathops.Path, r: float) -> pathops.Path:
    q = pathops.Path(p)
    q.stroke(2 * r, pathops.LineCap.ROUND_CAP, pathops.LineJoin.ROUND_JOIN, 4)
    q.convertConicsToQuads()  # round joins come out as conics; booleans need quadratics
    return union(p, q)


def rect(x0: float, y0: float, x1: float, y1: float) -> pathops.Path:
    p = pathops.Path()
    p.moveTo(x0, y0)
    p.lineTo(x1, y0)
    p.lineTo(x1, y1)
    p.lineTo(x0, y1)
    p.close()
    return p


def contours(p: pathops.Path) -> list[pathops.Path]:
    """Split a path into its outer contours (holes stay with their outer contour)."""
    parts = []
    for c in p.contours:
        q = pathops.Path()
        c.draw(q.getPen())
        parts.append(q)
    outers = [q for q in parts if q.clockwise == parts[0].clockwise]
    return outers


# --- metrics -----------------------------------------------------------------------------


class FlattenPen(BasePen):
    """Turn outlines into polygons; BasePen resolves implied and all-off-curve points."""

    def __init__(self, steps: int = 12) -> None:
        super().__init__(None)
        self.steps, self.polys, self.cur = steps, [], []

    def _moveTo(self, pt):
        if self.cur:
            self.polys.append(self.cur)
        self.cur = [pt]

    def _lineTo(self, pt):
        self.cur.append(pt)

    def _qCurveToOne(self, c, end):
        p0 = self._getCurrentPoint()
        for k in range(1, self.steps + 1):
            t = k / self.steps
            self.cur.append(
                (
                    (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * c[0] + t * t * end[0],
                    (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * c[1] + t * t * end[1],
                )
            )

    def _curveToOne(self, c1, c2, end):
        p0 = self._getCurrentPoint()
        for k in range(1, self.steps + 1):
            t = k / self.steps
            mt = 1 - t
            self.cur.append(
                tuple(
                    mt**3 * p0[i] + 3 * mt * mt * t * c1[i] + 3 * mt * t * t * c2[i] + t**3 * end[i]
                    for i in (0, 1)
                )
            )

    def _closePath(self):
        if self.cur:
            self.polys.append(self.cur)
        self.cur = []


def flatten(p: pathops.Path) -> list[list[tuple[float, float]]]:
    pen = FlattenPen()
    p.draw(pen)
    if pen.cur:
        pen.polys.append(pen.cur)
    return pen.polys


def crossings(p: pathops.Path, axis: str, at: float) -> list[float]:
    """Edge positions where a vertical (axis='x', at=x) or horizontal line crosses p."""
    out = []
    for poly in flatten(p):
        for a, b in zip(poly, poly[1:] + poly[:1], strict=True):
            i, j = (0, 1) if axis == "x" else (1, 0)
            if (a[i] - at) * (b[i] - at) < 0:
                t = (at - a[i]) / (b[i] - a[i])
                out.append(round(a[j] + t * (b[j] - a[j]), 1))
    return sorted(out)


def spans(edges: list[float]) -> list[float]:
    return [round(edges[k + 1] - edges[k], 1) for k in range(0, len(edges) - 1, 2)]


def measure(font: Font) -> dict:
    e, s = font.path("e"), font.path("s")
    eb, sb = font.bounds("e"), font.bounds("s")
    i, k = font.path("i"), font.path("k")
    terminals = []
    for ch in "es":
        rp = RecordingPen()
        font.gs[font.name(ch)].draw(rp)
        cur = None
        for opn, args in rp.value:
            if opn == "moveTo":
                cur = args[0]
            elif opn == "lineTo":
                p = args[0]
                ang = math.degrees(math.atan2(p[1] - cur[1], p[0] - cur[0]))
                if math.dist(cur, p) > 80 and 15 < abs(ang) % 180 < 30:  # terminal cuts
                    terminals.append(round(abs(ang) % 180, 1))
                cur = p
            elif opn in ("qCurveTo", "curveTo"):
                cur = args[-1]
            elif opn == "closePath":
                cur = None
    return {
        "unitsPerEm": font.upm,
        "xHeight": font.xheight,
        "overshoot": {
            "top": round(max(eb[3], sb[3]) - font.xheight),
            "bottom": round(-min(eb[1], sb[1])),
        },
        "e": {
            "advance": font.adv("e"),
            "lsb": round(eb[0], 1),
            "rsb": round(font.adv("e") - eb[2], 1),
        },
        "s": {
            "advance": font.adv("s"),
            "lsb": round(sb[0], 1),
            "rsb": round(font.adv("s") - sb[2], 1),
        },
        "stem_vertical": {
            "i": spans(crossings(i, "y", 250))[0],
            "k": spans(crossings(k, "y", 600))[0],
        },  # above the arm
        "stroke_horizontal": {
            "s": spans(crossings(s, "x", 260)),
            "e": spans(crossings(e, "x", 290)),
        },
        "terminal_angle_deg": sorted(set(terminals)),
    }


# --- the three directions ----------------------------------------------------------------


def medium_shift(font: Font) -> float:
    eb, sb = font.bounds("e"), font.bounds("s")
    return eb[2] - MEDIUM_OVERLAP - sb[0]


Parts = list[tuple[str, pathops.Path]]  # role ("e", "s", "col") and shape, in drawing order


def g2(font: Font, shift: float) -> tuple[Parts, pathops.Path]:
    e, s = font.path("e"), font.path("s").transform(translateX=shift)
    col = inter(e, s)
    mono = union(s, diff(e, dilate(s, HALO)))  # the s wins; the e loses the overlap and a gap
    return [("e", e), ("s", s), ("col", col)], mono


def filled_outline(p: pathops.Path) -> pathops.Path:
    """The outer contour of a glyph with its counters filled in."""
    best = max(contours(p), key=lambda c: abs(c.area))
    q = pathops.Path(best)
    q.fillType = pathops.FillType.WINDING
    return q


def g1(font: Font, shift: float) -> tuple[Parts, pathops.Path]:
    """One stroke for both letters: the s's left stroke is also the e's right side. The e is
    cut in the middle of that stroke, so its top stroke and its crossbar run into the s (the
    crossbar becomes the s's spine). The part of the s's stroke inside the e's bowl is the
    stroke both letters claim. At the bottom the e's tail stops with a gap."""
    e, s = font.path("e"), font.path("s").transform(translateX=shift)
    left = crossings(s, "y", 400.0)[:2]  # outer and inner edge of the s's left stroke
    x_cut = sum(left) / 2
    e_trim = diff(e, rect(x_cut, 200, 3000, 1000))
    # the tail stops short of the s; a wider cut than HALO removes the sharp tip the e's
    # 20 degree terminal would otherwise leave in the gap
    e_trim = diff(e_trim, inter(dilate(s, 2.4 * HALO), rect(-1000, -1000, 3000, 200)))
    shared = inter(inter(s, filled_outline(e)), rect(-1000, 200, x_cut + 400, 1000))
    mono = union(s, diff(e_trim, dilate(s, HALO)))
    return [("e", e_trim), ("s", s), ("col", shared)], mono


def g3(font: Font, shift: float) -> tuple[Parts, pathops.Path]:
    e, s = font.path("e"), font.path("s").transform(translateX=shift)
    crossings_ = sorted(contours(inter(e, s)), key=lambda c: -c.bounds[1])
    upper, lower = crossings_[0], crossings_[-1]
    zone_u = dilate(upper, 60)
    zone_l = dilate(lower, 60)
    e_cut = diff(e, inter(dilate(s, HALO), zone_u))  # upper crossing: the s passes over
    s_cut = diff(s, inter(dilate(e, HALO), zone_l))  # lower crossing: the e passes over
    col = union(inter(s, upper), inter(e, lower))
    mono = union(e_cut, s_cut)
    return [("e", e_cut), ("s", s_cut), ("col", col)], mono


DIRECTIONS: dict[str, Callable[[Font, float], tuple[Parts, pathops.Path]]] = {
    "g1": g1,
    "g2": g2,
    "g3": g3,
}


def colour(role: str, treatment: str) -> str:
    if role == "col":
        return F
    if treatment == "t2":
        return A if role == "e" else B
    return INK


# --- output ------------------------------------------------------------------------------


class MapPen(BasePen):
    """Draw into an SVGPathPen through a point mapping (font units to output pixels)."""

    def __init__(self, out: SVGPathPen, fn: Callable[[float, float], tuple[float, float]]):
        super().__init__(None)
        self.out, self.fn = out, fn

    def _moveTo(self, pt):
        self.out.moveTo(self.fn(*pt))

    def _lineTo(self, pt):
        self.out.lineTo(self.fn(*pt))

    def _qCurveToOne(self, pt1, pt2):
        self.out.qCurveTo(self.fn(*pt1), self.fn(*pt2))

    def _curveToOne(self, pt1, pt2, pt3):
        self.out.curveTo(self.fn(*pt1), self.fn(*pt2), self.fn(*pt3))

    def _closePath(self):
        self.out.closePath()


def num(v: float) -> str:
    return f"{v:.2f}".rstrip("0").rstrip(".")


def to_d(p: pathops.Path, fn: Callable[[float, float], tuple[float, float]]) -> str:
    pen = SVGPathPen(None, ntos=num)
    p.draw(MapPen(pen, fn))
    return pen.getCommands()


def svg(body: str, title: str, w: float, h: float) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {num(w)} {num(h)}">\n'
        f"  <title>{title}</title>\n{body}\n</svg>\n"
    )


def bbox(ps: list[pathops.Path]) -> tuple[float, float, float, float]:
    bs = [p.bounds for p in ps if list(p.contours)]
    return (
        min(b[0] for b in bs),
        min(b[1] for b in bs),
        max(b[2] for b in bs),
        max(b[3] for b in bs),
    )


def piecewise(keys: list[tuple[float, float]]) -> Callable[[float], float]:
    """Map through sorted (src, dst) keys; linear between keys, a shift outside them."""
    keys = sorted(keys)

    def f(v: float) -> float:
        if v <= keys[0][0]:
            return v + keys[0][1] - keys[0][0]
        if v >= keys[-1][0]:
            return v + keys[-1][1] - keys[-1][0]
        for (s0, d0), (s1, d1) in itertools.pairwise(keys):
            if s0 <= v <= s1:
                return d0 + (v - s0) * (d1 - d0) / (s1 - s0) if s1 > s0 else d0
        return v

    return f


def icon_mapping(
    shapes: list[pathops.Path],
    size: float,
    hint: bool,
    margin: float = 0.06,
) -> Callable[[float, float], tuple[float, float]]:
    """Fit the glyph into a size x size box. With hint, snap the key edges (baseline,
    x-height, horizontal strokes, vertical stems) to whole pixels and interpolate the rest,
    so stems are crisp and curves stay smooth."""
    x0, y0, x1, y1 = bbox(shapes)
    k = size * (1 - 2 * margin) / (x1 - x0)
    ox = (size - (x1 - x0) * k) / 2 - x0 * k
    oy = size / 2 + (y0 + y1) / 2 * k

    def px(x: float) -> float:
        return x * k + ox

    def py(y: float) -> float:
        return oy - y * k

    if not hint:
        return lambda x, y: (px(x), py(y))
    sil = union(*shapes)
    xe = crossings(sil, "y", 250.0)  # vertical stems at half the x-height
    ye = [*crossings(sil, "x", 290.0), 0.0, 496.0]  # horizontal strokes through the e
    xk = [(px(v), round(px(v))) for v in xe]
    yk = [(py(v), round(py(v))) for v in ye]
    fx, fy = piecewise(dedupe(xk)), piecewise(dedupe(yk))
    return lambda x, y: (fx(px(x)), fy(py(y)))


def dedupe(keys: list[tuple[float, float]]) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    for s_, d_ in sorted(keys):
        if out and (s_ - out[-1][0] < 0.6 or (d_ <= out[-1][1] and s_ > out[-1][0])):
            continue  # keys closer than a pixel, or ones that would fold the outline
        out.append((s_, d_))
    return out


def icon_svg(parts: Parts, treatment: str, size: float, hint: bool, title: str) -> str:
    fn = icon_mapping([p for _, p in parts], size, hint)
    body = "\n".join(
        f'  <path fill="{colour(r, treatment)}" d="{to_d(p, fn)}"/>'
        for r, p in parts
        if list(p.contours)
    )
    return svg(body, title, size, size)


def mono_icon_svg(parts: Parts, mono: pathops.Path, size: float, hint: bool, title: str) -> str:
    fn = icon_mapping([p for _, p in parts], size, hint)
    return svg(f'  <path fill="{INK}" d="{to_d(mono, fn)}"/>', title, size, size)


def word_layout(font: Font, positions: list[float], shift: float) -> list[tuple[str, float]]:
    """(letter, x) for the letters other than e and s, with k, e, w moved after the s."""
    delta = shift - font.adv("e")
    out = []
    for idx, ch in enumerate(WORD):
        if idx in (E_I, S_I):
            continue
        out.append((ch, positions[idx] + (delta if idx > S_I else 0.0)))
    return out


def wordmark_svg(
    font: Font,
    positions: list[float],
    parts: Parts,
    shift: float,
    treatment: str | None,
    mono: pathops.Path | None,
    title: str,
) -> str:
    """treatment None means one colour (uses mono)."""
    pad, k = 160.0, 0.1  # output units: 100 px font size, like the earlier rounds
    ex = positions[E_I]
    last = word_layout(font, positions, shift)[-1]
    width = (last[1] + font.adv(last[0]) + 2 * pad) * k

    def fn_at(dx: float) -> Callable[[float, float], tuple[float, float]]:
        return lambda x, y: ((x + dx + pad) * k, (920 - y) * k)

    body = [
        f'  <path fill="{INK}" d="'
        + "".join(to_d(font.path(ch), fn_at(x)) for ch, x in word_layout(font, positions, shift))
        + '"/>'
    ]
    if mono is not None:
        body.append(f'  <path fill="{INK}" d="{to_d(mono, fn_at(ex))}"/>')
    else:
        body += [
            f'  <path fill="{colour(r, treatment or "t1")}" d="{to_d(p, fn_at(ex))}"/>'
            for r, p in parts
            if list(p.contours)
        ]
    return svg("\n".join(body), title, width, 120.0)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--font", required=True, help="Atkinson Hyperlegible Next 800 woff")
    a = ap.parse_args()
    font = Font(a.font)
    OUT.mkdir(parents=True, exist_ok=True)
    glyphs = json.loads((HERE / "data" / "glyphs.json").read_text())["wordmark_extra"]["glyphs"]
    positions = [g["x"] * 10 for g in glyphs]  # HarfBuzz positions, font units
    metrics = measure(font)
    shifts = dict(SHIFT, g2_medium=round(medium_shift(font), 1))
    metrics["shifts"] = shifts
    (HERE / "data" / "glyph-metrics.json").write_text(json.dumps(metrics, indent=1) + "\n")
    files: dict[str, str] = {}
    for g in ("g1", "g2", "g3"):
        icon_shift = shifts["g2_icon"] if g == "g2" else shifts[g]
        parts, mono = DIRECTIONS[g](font, icon_shift)
        large_shift = shifts["g2_large"] if g == "g2" else shifts[g]
        medium = shifts["g2_medium"] if g == "g2" else shifts[g]
        parts_l, _ = DIRECTIONS[g](font, large_shift)
        parts_m, mono_m = DIRECTIONS[g](font, medium)
        for t in ("t1", "t2"):
            files[f"{g}-{t}-glyph.svg"] = icon_svg(parts, t, 512, False, f"writeskew {g} {t}")
            for size in (16, 32):
                files[f"{g}-{t}-icon-{size}.svg"] = icon_svg(
                    parts, t, size, True, f"writeskew {g} {t}, {size} px, hinted"
                )
            files[f"{g}-{t}-wordmark-large.svg"] = wordmark_svg(
                font, positions, parts_l, large_shift, t, None, f"writeskew wordmark {g} {t} large"
            )
            files[f"{g}-{t}-wordmark-medium.svg"] = wordmark_svg(
                font, positions, parts_m, medium, t, None, f"writeskew wordmark {g} {t} medium"
            )
        files[f"{g}-mono-glyph.svg"] = mono_icon_svg(parts, mono, 512, False, f"writeskew {g} mono")
        for size in (16, 32):
            files[f"{g}-mono-icon-{size}.svg"] = mono_icon_svg(
                parts, mono, size, True, f"writeskew {g} mono, {size} px, hinted"
            )
        files[f"{g}-mono-wordmark.svg"] = wordmark_svg(
            font, positions, parts_m, medium, None, mono_m, f"writeskew wordmark {g} one colour"
        )
    for name, body in files.items():
        (OUT / name).write_text(body, encoding="utf-8")
    print(f"wrote {len(files)} SVGs to {OUT}")
    print(json.dumps(metrics, indent=1))


if __name__ == "__main__":
    main()
