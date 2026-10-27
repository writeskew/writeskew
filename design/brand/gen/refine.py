"""D1 refinement round: a responsive wordmark and icon directions drawn pixel-first.

    python design/brand/gen/refine.py marks     # SVGs into concepts/round-d1/

Wordmark sizes (Atkinson Hyperlegible Next ExtraBold, as paths):
  large    >= 400 px: the full D1 collision (the s starts 42 % into the e's cell)
  medium   120 to 400 px: the s hits the e and overlaps it by a fixed 5 units (at a 100 px
           font size), like misprinted ink; both letters stay whole
  mono     one colour: the medium geometry; the s wins, and the e loses the part under
           the s plus a gap (the lost update), cut out with a mask
"""

from __future__ import annotations

import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from wild import GLYPHS, n, poly, transform_d
from wild import overprint_svg as wild_overprint

OUT = pathlib.Path(__file__).resolve().parent.parent / "concepts" / "round-d1"
A, B, F = "#3574E0", "#B26A00", "#D6336C"
INK = "currentColor"
RUN = GLYPHS["wordmark_extra"]
E_I, S_I = 4, 5
WM_X, WM_Y, WM_H = 16.0, 92.0, 120.0
MEDIUM_OVERLAP = 5.0  # units at a 100 px font size; about 1 px at 120 px wide
HALO = 2.6  # the one-colour gap around the s, same units


def svg(body: str, title: str, w: float, h: float, defs: str = "") -> str:
    d = f"  <defs>{defs}</defs>\n" if defs else ""
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {n(w)} {n(h)}">\n'
        f"  <title>{title}</title>\n{d}{body}\n</svg>\n"
    )


def fill(d: str, color: str, extra: str = "") -> str:
    return f'  <path fill="{color}"{extra} d="{d}"/>'


TOK = re.compile(r"[A-Za-z]|-?\d+\.?\d*")


def x_extent(d: str) -> tuple[float, float]:
    """On-curve x range of an absolute path (M L H V Q Z), good enough for spacing."""
    xs: list[float] = []
    cmd, nums = "", []

    def flush() -> None:
        if cmd in "ML":
            xs.extend(nums[0::2])
        elif cmd == "H":
            xs.extend(nums)
        elif cmd == "Q":
            xs.extend(nums[2::4])

    for t in TOK.findall(d):
        if t.isalpha():
            flush()
            cmd, nums = t, []
        else:
            nums.append(float(t))
    flush()
    return min(xs), max(xs)


def glyph(i: int, dx: float = 0.0) -> str:
    g = RUN["glyphs"][i]
    return transform_d(g["d"], 1.0, WM_X + g["x"] + dx, WM_Y)


def medium_shift() -> float:
    """How far the s and the letters after it move left so the s overlaps the e."""
    e, s = RUN["glyphs"][E_I], RUN["glyphs"][S_I]
    e_right = e["x"] + x_extent(e["d"])[1]
    s_left = s["x"] + x_extent(s["d"])[0]
    return (s_left - e_right) + MEDIUM_OVERLAP


def wordmark(size: str, mono: bool = False) -> str:
    if size == "large":
        body, w, h = wild_overprint(False, False)
        return svg(body, "writeskew wordmark, large (>= 400 px)", w, h)
    shift = medium_shift()
    rest = "".join(glyph(i) for i in range(E_I)) + "".join(
        glyph(i, -shift) for i in range(S_I + 1, len(RUN["glyphs"]))
    )
    e_d, s_d = glyph(E_I), glyph(S_I, -shift)
    w = RUN["width"] - shift + 2 * WM_X
    if mono:
        defs = (
            f'<mask id="lost" maskUnits="userSpaceOnUse" x="0" y="0" width="{n(w)}" '
            f'height="{n(WM_H)}"><rect width="{n(w)}" height="{n(WM_H)}" fill="#fff"/>'
            f'<path d="{s_d}" fill="#000" stroke="#000" stroke-width="{n(2 * HALO)}" '
            f'stroke-linejoin="round"/></mask>'
        )
        body = "\n".join([fill(rest, INK), fill(e_d, INK, ' mask="url(#lost)"'), fill(s_d, INK)])
        return svg(body, "writeskew wordmark, one colour", w, WM_H, defs)
    defs = f'<clipPath id="e"><path d="{e_d}"/></clipPath>'
    body = "\n".join(
        [fill(rest, INK), fill(e_d, A), fill(s_d, B), fill(s_d, F, ' clip-path="url(#e)"')]
    )
    return svg(body, "writeskew wordmark, medium (120 to 400 px)", w, WM_H, defs)


# --- pixel icons -----------------------------------------------------------------------------
# '#' ink, 'A' buyer A, 'B' buyer B, 'F' failure, '.' empty. 16 x 16, drawn first.

I1_VARIANTS = {
    # two prongs, round caps, the back cut on a slant; the prongs meet in one block
    "i1a": [
        "................",
        "...........AAA..",
        "......#####AAAA.",
        ".....######AAAA.",
        "....#######AAAA.",
        "...####.....AA..",
        "...###..........",
        "..####..........",
        "..####..........",
        "..###.......BB..",
        ".####......BBBB.",
        ".##########BBBB.",
        ".##########BBBB.",
        "...........BBB..",
        "................",
        "................",
    ],
    # open back: no spine at all; one thick bar splits into two prongs
    "i1b": [
        "................",
        "................",
        "...........AAA..",
        "..........AAAAA.",
        "........##AAAAA.",
        ".......###AAAAA.",
        ".....#####.AAA..",
        "..########......",
        ".#########......",
        "..########.BBB..",
        ".....#####BBBBB.",
        ".......###BBBBB.",
        "........##BBBBB.",
        "...........BBB..",
        "................",
        "................",
    ],
}


I1_VARIANTS["i1c"] = [
    # diagonal: no letter has this shape. One block at the lower left, two parallel prongs
    # up to the right, the round A and B end faces as the largest parts
    "................",
    "..........AAA...",
    ".........AAAAA..",
    "........#AAAAA..",
    ".......##AAAAA..",
    "......##..AAA...",
    ".....##.....BBB.",
    "....##.....BBBBB",
    "...##.....#BBBBB",
    "..###....##BBBBB",
    "..####..##..BBB.",
    "..#####.##......",
    "..########......",
    "..#######.......",
    "..######........",
    "................",
]


I1 = "i1c"  # the variant that goes to the gates; i1a read as C, i1b as <


def hollow_caps(grid: list[str]) -> list[str]:
    """One colour: A and B become ink, and the inside of each end face is cut out, so the
    faces stay readable as round ends without colour."""
    cells = {(x, y): c for y, row in enumerate(grid) for x, c in enumerate(row)}
    out = []
    for y, row in enumerate(grid):
        line = []
        for x, c in enumerate(row):
            if c in "AB" and all(
                cells.get((x + dx, y + dy)) == c for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))
            ):
                line.append(".")
            else:
                line.append("#" if c in "#AB" else c)
        out.append("".join(line))
    return out


def e_mask() -> list[str]:
    return [
        "..####..",
        ".######.",
        "##....##",
        "##....##",
        "########",
        "########",
        "##......",
        "##......",
        "##.....#",
        ".######.",
        "..#####.",
    ]


def s_mask() -> list[str]:
    return [
        "..####.",
        ".######",
        "##...##",
        "##.....",
        ".####..",
        "..####.",
        ".....##",
        "##...##",
        "######.",
        ".####..",
        ".......",
    ]


def collision(
    mono: bool, e_at: tuple[int, int] = (1, 3), s_at: tuple[int, int] = (7, 3)
) -> list[str]:
    """I2: the e and the s on one 16 x 16 cell. Colour: e-only A, s-only B, both F.
    One colour: the s wins; the e loses its overlapped pixels and a one-pixel gap."""
    grid = [["."] * 16 for _ in range(16)]
    em, sm = e_mask(), s_mask()
    ecells = {
        (e_at[0] + x, e_at[1] + y)
        for y, row in enumerate(em)
        for x, c in enumerate(row)
        if c == "#"
    }
    scells = {
        (s_at[0] + x, s_at[1] + y)
        for y, row in enumerate(sm)
        for x, c in enumerate(row)
        if c == "#"
    }
    if mono:
        halo = {(x + dx, y) for x, y in scells for dx in (-1, 0)}
        for x, y in ecells - halo:
            grid[y][x] = "#"
        for x, y in scells:
            grid[y][x] = "#"
    else:
        for x, y in ecells | scells:
            grid[y][x] = (
                "F" if (x, y) in ecells and (x, y) in scells else ("A" if (x, y) in ecells else "B")
            )
    return ["".join(r) for r in grid]


def px_body(grid: list[str], k: float, mono: bool) -> str:
    colours = {"#": INK, "A": A, "B": B, "F": F}
    runs: dict[str, list[str]] = {}
    for y, row in enumerate(grid):
        x = 0
        while x < len(row):
            ch = row[x]
            if ch in colours:
                x2 = x
                while x2 < len(row) and row[x2] == ch:
                    x2 += 1
                col = INK if mono else colours[ch]
                runs.setdefault(col, []).append(
                    poly(
                        [
                            (x * k, y * k),
                            (x2 * k, y * k),
                            (x2 * k, (y + 1) * k),
                            (x * k, (y + 1) * k),
                        ]
                    )
                )
                x = x2
            else:
                x += 1
    return "\n".join(fill("".join(ds), c) for c, ds in runs.items())


def px_svg(grid: list[str], title: str, size: float, mono: bool = False) -> str:
    return svg(px_body(grid, size / 16, mono), title, size, size)


# --- I1 big: the blivet, with an angled back and dominant end caps ----------------------------


def i1_big(mono: bool) -> str:
    """The full illusion for 64 px and up: four lines, the pink line that cannot start, an
    angled back instead of a vertical spine, and large round A and B end faces."""
    size = 512.0
    hs, gap = 30.0, 42.0  # line weight and gap, in px at 512
    top = (size - (4 * hs + 3 * gap)) / 2
    ys = [top + i * (hs + gap) for i in range(4)]
    x_back, x_end, slant = 70.0, 360.0, 64.0

    def bar(x0: float, y: float, x1: float) -> str:
        return poly([(x0, y), (x1, y), (x1, y + hs), (x0, y + hs)])

    y0, y1 = ys[0], ys[3] + hs
    t = (ys[2] - y0) / (y1 - y0)  # L3 starts on the slant, this far down it
    back = poly(
        [
            (x_back + slant, y0),
            (x_back + slant + hs * 1.15, y0),
            (x_back + hs * 1.15, y1),
            (x_back, y1),
        ]
    )
    parts = [
        (INK, bar(x_back + slant, ys[0], x_end)),
        (INK if mono else F, bar((x_back + x_end) / 2 + 20, ys[1], x_end)),
        (INK, bar(x_back + slant * (1 - t), ys[2], x_end)),
        (INK, bar(x_back, ys[3], x_end)),
        (INK, back),  # the angled back: one slanted stroke from the top line to the bottom
    ]
    ry = (ys[1] + hs - ys[0]) / 2
    rx = ry * 0.72
    for y, col in ((ys[0] + ry, A), (ys[2] + ry, B)):
        cx = x_end
        parts.append(
            (
                INK if mono else col,
                f"M{n(cx)} {n(y - ry)}a{n(rx)} {n(ry)} 0 1 1 0 {n(2 * ry)}"
                f"a{n(rx)} {n(ry)} 0 1 1 0 {n(-2 * ry)}Z",
            )
        )
    body = "\n".join(fill(d, INK if mono else c) for c, d in parts)
    if mono:  # one colour: hollow end faces, as in the 16 px child
        body = (
            "\n".join(fill(d, INK) for _, d in parts[:5])
            + "\n"
            + "\n".join(
                f'  <path fill="none" stroke="{INK}" stroke-width="{n(hs * 0.8)}" d="{d}"/>'
                for _, d in parts[5:]
            )
        )
    # the same diagonal pose as the 16 px version: block at the lower left, ends up right
    body = (
        f'  <g transform="translate(256 256) rotate(-42) scale(0.9) translate(-215 -256)">\n'
        f"{body}\n  </g>"
    )
    return svg(body, "writeskew icon I1: the fork, full illusion", size, size)


def write_marks() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    files = {
        "wordmark-large.svg": wordmark("large"),
        "wordmark-medium.svg": wordmark("medium"),
        "wordmark-mono.svg": wordmark("medium", mono=True),
        "i1-icon.svg": i1_big(False),
        "i1-icon-mono.svg": i1_big(True),
        "i2-icon.svg": px_svg(collision(False), "writeskew icon I2: the collision cell", 512),
        "i2-icon-mono.svg": px_svg(collision(True), "writeskew icon I2, one colour", 512),
        "i2-icon-16.svg": px_svg(collision(False), "writeskew icon I2, 16 px", 16),
        "i2-icon-16-mono.svg": px_svg(collision(True), "writeskew icon I2, 16 px, one colour", 16),
    }
    for name, grid in I1_VARIANTS.items():
        files[f"{name}-icon-16.svg"] = px_svg(grid, f"writeskew icon {name}, 16 px", 16)
        files[f"{name}-icon-16-mono.svg"] = px_svg(
            hollow_caps(grid), f"writeskew icon {name}, 16 px, one colour", 16, True
        )
    for name, body in files.items():
        (OUT / name).write_text(body, encoding="utf-8")
    print(f"wrote {len(files)} SVGs to {OUT}; medium shift {medium_shift():.2f} units")


if __name__ == "__main__":
    {"marks": write_marks}[sys.argv[1]]()
