"""Final brand assets for the chosen mark: C2 "Broken cell" in palette P2 (colour round).

  mark       the G1 "es" in a rounded-square cell; a wedge breaks the cell's top edge.
  lockup     primary: the tile + "writeskew" in plain ink. The tile carries the collision.
  statement  the whole word inside the cell, with the wedge. Large sizes only.

Build-time tools only (not project dependencies):

    uv run --with fonttools --with skia-pathops python design/brand/gen/final.py \
        --font atkinson-hyperlegible-next-latin-800-normal.woff \
        --regular atkinson-hyperlegible-next-latin-400-normal.woff

Writes design/brand/ (SVGs, PNGs, CLI banner, guide images) and site/ (favicons). Run
final_sheet.py after it for the checks and the review sheet.
"""

from __future__ import annotations

import argparse
import base64
import html
import json
import math
import pathlib
import shutil
import struct
import tempfile
from collections.abc import Callable

import colour as C
import colour_sheet
import develop
import glyph as G
import pathops

HERE = pathlib.Path(__file__).resolve().parent
BRAND = HERE.parent
GUIDE = BRAND / "guide"
SITE = HERE.parents[2] / "site"
MOTION_SRC = BRAND / "concepts" / "round-colour" / "c2-p2-motion.svg"

PAL = C.PALETTES["p2"]
INK = {t: v["ink"] for t, v in C.THEMES.items()}
BG = {t: v["bg"] for t, v in C.THEMES.items()}
TITLE = "writeskew"
TAGLINE = develop.TAGLINE
K = 0.1  # output units per font unit (a 100 px font size)

# Primary lockup, in x-heights of the word (measured: x-height 496 units)
TILE_XH = 1.7  # tile side
GAP_XH = 0.55  # tile to the word's first ink
CLEAR_OF_TILE = 0.25  # clear space on every side, as a part of the tile side

STATEMENT_PAD, STATEMENT_RADIUS = 160.0, 210.0  # more air inside the cell than the concept
AVATAR_SAFE = 0.9  # the mark stays inside 90 % of the radius of GitHub's circle crop
CARD_THEME = "dark"  # social preview and OG image
CARD_LOCKUP_WIDTH = 0.7  # statement lockup width / card width

MARK_CSS = (
    f".cell{{fill:{INK['light']}}}.a{{fill:{PAL['a']}}}.b{{fill:{PAL['b']}}}"
    f".f{{fill:{PAL['f']}}}@media (prefers-color-scheme:dark){{.cell{{fill:{INK['dark']}}}}}"
)

Items = list[tuple[str, pathops.Path]]  # role and shape; roles: cell, a, b, f, ink


# --- shapes ------------------------------------------------------------------------------


def place(p: pathops.Path, k: float, dx: float, dy: float) -> pathops.Path:
    return p.transform(scaleX=k, scaleY=k, translateX=dx, translateY=dy)


def word_path(font: G.Font, letters: list[tuple[str, float]]) -> pathops.Path:
    return G.union(*(font.path(ch).transform(translateX=x) for ch, x in letters))


def mark_items(font: G.Font) -> tuple[Items, Items]:
    parts, mono = C.build(font, "c2")
    return list(parts), [("ink", mono)]


def lockup_items(font: G.Font, positions: list[float], tile: bool = True) -> tuple[Items, Items]:
    """The tile (its top level with the top of the k) and the plain word, in word units."""
    xh = font.xheight
    side = TILE_XH * xh
    tx0, ty0, tx1, ty1 = C.icon_cell().bounds
    k = side / (tx1 - tx0)
    top = font.bounds("k")[3]
    dx, dy = -tx0 * k, top - side / 2 - (ty0 + ty1) / 2 * k
    x0 = side + GAP_XH * xh - font.bounds("w")[0]
    word = word_path(font, [(ch, x0 + positions[i] - positions[0]) for i, ch in enumerate(G.WORD)])
    parts, mono = mark_items(font)
    colour = [(r, place(p, k, dx, dy)) for r, p in parts] if tile else []
    mono_ = [(r, place(p, k, dx, dy)) for r, p in mono] if tile else []
    return [*colour, ("ink", word)], [*mono_, ("ink", word)]


def lockup_measure(font: G.Font, items: Items) -> dict[str, float]:
    """The primary lockup's spacing in font units, and as parts of its height."""
    xh = font.xheight
    side = TILE_XH * xh
    tx0, _, tx1, _ = C.icon_cell().bounds
    x0, y0, x1, y1 = bounds(items)
    return {
        "x_height": xh,
        "tile_side": round(side, 1),
        "gap": round(GAP_XH * xh, 1),
        "tile_top_at": font.bounds("k")[3],
        "wedge_above_tile": round(C.WEDGE_OUT * side / (tx1 - tx0), 1),
        "clear_space": round(CLEAR_OF_TILE * side, 1),
        "width": round(x1 - x0, 1),
        "height": round(y1 - y0, 1),
        "tile_side_of_height": round(side / (y1 - y0), 3),
        "x_height_of_height": round(xh / (y1 - y0), 3),
    }


def statement_items(font: G.Font, positions: list[float]) -> tuple[Items, Items]:
    """The C2 wordmark from the colour round: the word in one cell, the wedge into the join."""
    delta = C.SHIFT - font.adv("e")
    letters = [
        (ch, positions[i] + (delta if i > G.S_I else 0.0))
        for i, ch in enumerate(G.WORD)
        if i not in (G.E_I, G.S_I)
    ]
    ex = positions[G.E_I]
    first, last = letters[0], letters[-1]
    x0 = first[1] + font.bounds(first[0])[0] - ex - STATEMENT_PAD
    x1 = last[1] + font.bounds(last[0])[2] - ex + STATEMENT_PAD
    y0, y1 = -13.0 - STATEMENT_PAD, max(font.bounds(ch)[3] for ch in G.WORD) + STATEMENT_PAD
    t, r = C.WORD_STROKE, STATEMENT_RADIUS
    cell = G.diff(C.rrect(x0, y0, x1, y1, r), C.rrect(x0 + t, y0 + t, x1 - t, y1 - t, r - t))
    parts, mono = C.c2_cell(font, cell, False, C.WORD_WEDGE_OUT)
    word = word_path(font, letters)
    colour = [(r, p.transform(translateX=ex)) for r, p in parts]
    return [*colour, ("ink", word)], [("ink", mono.transform(translateX=ex)), ("ink", word)]


# --- SVG ---------------------------------------------------------------------------------


def doc(body: str, w: float, h: float, style: str = "", title: str = TITLE) -> str:
    st = f"  <style>{style}</style>\n" if style else ""
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {G.num(w)} {G.num(h)}" '
        f'role="img" aria-label="{title}">\n  <title>{title}</title>\n{st}{body}\n</svg>\n'
    )


def fill(role: str, theme: str | None) -> str:
    if theme is None:
        return "currentColor"
    return INK[theme] if role == "ink" else C.fill(role, "p2", theme)


def body(items: Items, fn: Callable, theme: str | None, classes: bool = False) -> str:
    out = []
    for role, p in items:
        if not list(p.contours):
            continue
        attr = f'class="{role}"' if classes else f'fill="{fill(role, theme)}"'
        out.append(f'  <path {attr} d="{G.to_d(p, fn)}"/>')
    return "\n".join(out)


def bounds(items: Items) -> tuple[float, float, float, float]:
    return G.bbox([p for _, p in items])


def layout_svg(items: Items, theme: str | None, margin: float = 0.0) -> str:
    """Word-unit shapes to an SVG whose viewBox is the shapes' bounds (plus a margin)."""
    x0, y0, x1, y1 = bounds(items)

    def fn(x: float, y: float) -> tuple[float, float]:
        return (x - x0 + margin) * K, (y1 - y + margin) * K

    w, h = (x1 - x0 + 2 * margin) * K, (y1 - y0 + 2 * margin) * K
    return doc(body(items, fn, theme), w, h)


def mark_svg(
    font: G.Font, theme: str | None, size: int = 512, hint: bool = False, classes: bool = False
) -> str:
    colour, mono = mark_items(font)
    fit, margin, (ex, ey) = C.icon_fit("c2", colour)
    fn = C.mapping(fit, size, hint, C.glyph_sil(font), ex, ey, margin)
    if classes:
        return doc(body(colour, fn, None, True), size, size, MARK_CSS)
    return doc(body(colour if theme else mono, fn, theme), size, size)


def mark_reach(font: G.Font) -> float:
    """Farthest point of the mark from the centre of its square, as a part of the side."""
    colour, _ = mark_items(font)
    fit, _, _ = C.icon_fit("c2", colour)
    cx, cy = (fit[0] + fit[2]) / 2, (fit[1] + fit[3]) / 2
    far = max(
        math.dist((x, y), (cx, cy)) for _, p in colour for poly in G.flatten(p) for x, y in poly
    )
    return far / (fit[2] - fit[0])


# --- guide images (do and don't) -----------------------------------------------------------


def guide_files(font: G.Font, positions: list[float]) -> dict[str, str]:
    colour, _ = lockup_items(font, positions)
    x0, y0, x1, y1 = bounds(colour)
    side = TILE_XH * font.xheight
    c = CLEAR_OF_TILE * side
    out: dict[str, str] = {}

    # clear space: the lockup, a dashed line at c, and a c x c square at each corner
    def fn(x: float, y: float) -> tuple[float, float]:
        return (x - x0 + c) * K, (y1 - y + c) * K

    w, h = (x1 - x0 + 2 * c) * K, (y1 - y0 + 2 * c) * K
    sq = c * K
    marks = "".join(
        f'<rect x="{G.num(x)}" y="{G.num(y)}" width="{G.num(sq)}" height="{G.num(sq)}" '
        'fill="#D93D57" fill-opacity=".18"/>'
        for x, y in ((0, 0), (w - sq, 0), (0, h - sq), (w - sq, h - sq))
    )
    out["clear-space.svg"] = doc(
        body(colour, fn, "light")
        + f'\n  <rect x="0.5" y="0.5" width="{G.num(w - 1)}" height="{G.num(h - 1)}" fill="none"'
        ' stroke="#5B6470" stroke-dasharray="6 4"/>\n  ' + marks,
        w,
        h,
    )

    # don't stretch: the same lockup, 1.5 times as wide
    stretched = [(r, p.transform(scaleX=1.5)) for r, p in colour]
    out["dont-stretch.svg"] = layout_svg(stretched, "light", 60)

    # don't recolour the letters
    swap = {"a": "#3FCF8E", "b": "#3574E0"}
    sv = layout_svg(colour, "light", 60)
    for role, new in swap.items():
        sv = sv.replace(f'fill="{PAL[role]}"', f'fill="{new}"')
    out["dont-recolour.svg"] = sv

    # don't put a box round the primary wordmark
    word = next(p for r, p in colour if r == "ink")
    wx0, wy0, wx1, wy1 = word.bounds
    pad, t = 90.0, 40.0
    box = G.diff(
        C.rrect(wx0 - pad, wy0 - pad, wx1 + pad, wy1 + pad, 150),
        C.rrect(wx0 - pad + t, wy0 - pad + t, wx1 + pad - t, wy1 + pad - t, 110),
    )
    out["dont-box.svg"] = layout_svg([*colour, ("ink", box)], "light", 60)

    # never without the break: the cell intact, no wedge
    e, s, _ = C.g1_base(font)
    plain = [("cell", C.icon_cell()), ("a", e), ("b", s)]
    tx0, ty0, tx1, ty1 = C.icon_cell().bounds
    k = side / (tx1 - tx0)
    dx, dy = -tx0 * k, font.bounds("k")[3] - side / 2 - (ty0 + ty1) / 2 * k
    _, word_only = lockup_items(font, positions, tile=False)
    nobreak = [(r, place(p, k, dx, dy)) for r, p in plain] + word_only
    out["dont-no-break.svg"] = layout_svg(nobreak, "light", 60)
    return out


# --- PNG, ICO, banner --------------------------------------------------------------------


def ico(pngs: list[tuple[int, bytes]]) -> bytes:
    """A .ico that holds PNG images (all current browsers read these)."""
    head = struct.pack("<HHH", 0, 1, len(pngs))
    offset = 6 + 16 * len(pngs)
    entries, data = b"", b""
    for size, png in pngs:
        entries += struct.pack(
            "<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(png), offset + len(data)
        )
        data += png
    return head + entries + data


def uri(svg_text: str) -> str:
    return "data:image/svg+xml;base64," + base64.b64encode(svg_text.encode()).decode()


def square_page(mark: str, size: int, mark_px: float, bg: str) -> str:
    off = (size - mark_px) / 2
    return (
        f"<!doctype html><style>body{{margin:0;width:{size}px;height:{size}px;background:{bg}}}"
        f"img{{position:absolute;left:{off:.2f}px;top:{off:.2f}px}}</style>"
        f'<img src="{uri(mark)}" width="{mark_px:.2f}" height="{mark_px:.2f}">'
        "<script>document.images[0].decode().then(()=>document.body.dataset.ready='1')"
        "</script>"
    )


def card_page(statement: str, w: int, h: int, regular: str) -> str:
    vw, vh = develop.viewbox(statement)
    lw = w * CARD_LOCKUP_WIDTH
    lh = lw * vh / vw
    fs = round(w * 0.036)
    return (
        "<!doctype html><meta charset=utf-8><style>"
        f"@font-face{{font-family:AHN;src:url('{pathlib.Path(regular).resolve().as_uri()}')}}"
        f"body{{margin:0;width:{w}px;height:{h}px;background:{BG[CARD_THEME]};display:flex;"
        "flex-direction:column;align-items:center;justify-content:center;"
        f"gap:{round(h * 0.075)}px}}"
        f"p{{margin:0;font:400 {fs}px/1.2 AHN;color:{INK[CARD_THEME]};letter-spacing:.005em}}"
        f'</style><img src="{uri(statement)}" width="{lw:.1f}" height="{lh:.1f}">'
        f"<p>{html.escape(TAGLINE)}</p><script>Promise.all([document.images[0].decode(),"
        "document.fonts.load('400 10px AHN')]).then(()=>document.fonts.ready)"
        ".then(()=>document.body.dataset.ready='1')</script>"
    )


def grid_offset(edges: list[tuple[float, float]], step: float) -> float:
    """Shift the pixel grid so that each thin edge falls inside one pixel as far as it can
    (an edge split over two pixels is under half of each, and drops out)."""

    def best(a: float, b: float) -> float:
        k = math.floor(a / step)
        return max(max(0.0, min(b, (j + 1) * step) - max(a, j * step)) / step for j in (k, k + 1))

    offsets = [step * i / 60 for i in range(60)]
    return max(offsets, key=lambda o: min(best(a + o, b + o) for a, b in edges))


def banner(statement_dark: pathlib.Path, tmp: pathlib.Path) -> tuple[list[str], list[str]]:
    """Half blocks from the dark statement lockup, at the colour round's cell size (66 font
    units per column, 60 per half row). Ink is printed in the terminal's own text colour, so
    the banner works on dark and light terminals; only the brand colours are fixed."""
    src = statement_dark.read_text()
    vw, vh = develop.viewbox(src)
    sx, sy = 66 * K, 60 * K  # output units per column and per half row
    t, out = C.WORD_STROKE * K, C.WORD_WEDGE_OUT * K
    ox = grid_offset([(0, t), (vw - t, vw)], sx)  # left and right border
    oy = grid_offset([(out, out + t), (vh - t, vh)], sy)  # top and bottom border
    w, h = math.ceil((vw + ox) / sx), math.ceil((vh + oy) / sy)
    h += h % 2
    grid = tmp / "banner.svg"
    grid.write_text(
        src.replace(
            f'viewBox="0 0 {G.num(vw)} {G.num(vh)}"',
            f'viewBox="{G.num(-ox)} {G.num(-oy)} {G.num(w * sx)} {G.num(h * sy)}"',
        ),
        encoding="utf-8",
    )
    role = {INK["dark"]: "ink", PAL["a"]: "a", PAL["b"]: "b", PAL["f"]: "f"}
    cov = colour_sheet.coverage(grid, w, h, tmp)

    def at(x: int, y: int) -> str | None:
        c = cov[y * w + x]
        if sum(c.values()) < 0.5:
            return None
        return role[max(c, key=lambda k: c[k]).upper()]

    rows = []
    for y in range(0, h, 2):
        row = []
        for x in range(w):
            top, bot = at(x, y), at(x, y + 1)
            if top is None and bot is None:
                row.append((" ", "", ""))
            elif top == bot:
                row.append(("█", top, ""))
            elif bot is None:
                row.append(("▀", top, ""))
            elif top is None:
                row.append(("▄", bot, ""))
            elif bot == "ink":
                row.append(("▄", "ink", top))  # ink is always the text colour, never a fill
            else:
                row.append(("▀", top, bot))
        rows.append(row)
    while rows and all(c[0] == " " for c in rows[-1]):
        rows.pop()
    while rows and all(c[0] == " " for c in rows[0]):
        rows.pop(0)

    def rgb(k: str) -> str:
        return ";".join(str(int(PAL[k][i : i + 2], 16)) for i in (1, 3, 5))

    def ansi(c: tuple[str, str, str]) -> str:
        ch, fg, bg = c
        if ch == " ":
            return " "
        code = "" if fg == "ink" else f"38;2;{rgb(fg)}"
        if bg:
            code += (";" if code else "") + f"48;2;{rgb(bg)}"
        return f"\x1b[{code}m{ch}\x1b[0m" if code else ch

    plain = ["".join("█" if c[0] != " " and c[2] else c[0] for c in r).rstrip() for r in rows]
    coloured = ["".join(ansi(c) for c in r).rstrip() for r in rows]
    return plain, coloured


# --- main --------------------------------------------------------------------------------


def write(path: pathlib.Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--font", required=True, help="Atkinson Hyperlegible Next 800 woff")
    ap.add_argument("--regular", required=True, help="Atkinson Hyperlegible Next 400 woff")
    a = ap.parse_args()
    font = G.Font(a.font)
    glyphs = json.loads((HERE / "data" / "glyphs.json").read_text())["wordmark_extra"]["glyphs"]
    positions = [g["x"] * 10 for g in glyphs]  # HarfBuzz positions, font units

    svgs: dict[pathlib.Path, str] = {
        BRAND / "mark.svg": mark_svg(font, "light"),
        BRAND / "mark-dark.svg": mark_svg(font, "dark"),
        BRAND / "mark-mono.svg": mark_svg(font, None),
        BRAND / "mark-16.svg": mark_svg(font, None, 16, True, True),
        BRAND / "mark-32.svg": mark_svg(font, None, 32, True, True),
        SITE / "favicon.svg": mark_svg(font, None, 16, True, True),
    }
    lk, lk_mono = lockup_items(font, positions)
    st, _ = statement_items(font, positions)
    svgs[BRAND / "lockup.svg"] = layout_svg(lk, "light")
    svgs[BRAND / "lockup-dark.svg"] = layout_svg(lk, "dark")
    svgs[BRAND / "lockup-mono.svg"] = layout_svg(lk_mono, None)
    svgs[BRAND / "lockup-statement.svg"] = layout_svg(st, "light")
    svgs[BRAND / "lockup-statement-dark.svg"] = layout_svg(st, "dark")
    for name, text in guide_files(font, positions).items():
        svgs[GUIDE / name] = text
    for path, text in svgs.items():
        write(path, text)
    shutil.copyfile(MOTION_SRC, BRAND / "motion.svg")

    reach = mark_reach(font)
    avatar_px = 500 * AVATAR_SAFE * 0.5 / reach  # the mark's square, in px
    with tempfile.TemporaryDirectory() as tmp:
        t = pathlib.Path(tmp)
        pngs = []
        for size in (16, 32):
            out = SITE / "favicon-32.png" if size == 32 else t / "favicon-16.png"
            develop.node("png", str(BRAND / f"mark-{size}.svg"), str(out), f"{size}x{size}")
            pngs.append((size, out.read_bytes()))
        (SITE / "favicon.ico").write_bytes(ico(pngs))

        mark = svgs[BRAND / "mark.svg"]
        pages = {
            BRAND / "github-avatar.png": (square_page(mark, 500, avatar_px, "#FFFFFF"), 500, 500),
            SITE / "apple-touch-icon.png": (
                square_page(mark, 180, 180 * avatar_px / 500, "#FFFFFF"),
                180,
                180,
            ),
            BRAND / "github-social-preview.png": (
                card_page(svgs[BRAND / f"lockup-statement-{CARD_THEME}.svg"], 1280, 640, a.regular),
                1280,
                640,
            ),
            BRAND / "og-image.png": (
                card_page(svgs[BRAND / f"lockup-statement-{CARD_THEME}.svg"], 1200, 630, a.regular),
                1200,
                630,
            ),
        }
        for out, (page, w, h) in pages.items():
            src = t / (out.stem + ".html")
            src.write_text(page, encoding="utf-8")
            develop.node("page", str(src), str(out), str(w), str(h))

        plain, coloured = banner(BRAND / "lockup-statement-dark.svg", t)
    write(BRAND / "cli-banner.txt", "\n".join(plain) + "\n")
    write(BRAND / "cli-banner.ansi", "\n".join(coloured) + "\n")

    facts = {
        "palette": PAL,
        "ink": INK,
        "lockup": lockup_measure(font, lk),
        "mark_reach_of_side": round(reach, 4),
        "avatar_mark_px": round(avatar_px, 1),
        "banner": {"rows": len(plain), "columns": max(len(r) for r in plain)},
    }
    (HERE / "data" / "final.json").write_text(json.dumps(facts, indent=1) + "\n")
    print(json.dumps(facts, indent=1))


if __name__ == "__main__":
    main()
