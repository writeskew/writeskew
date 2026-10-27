"""Colour round: run the nine gates on 3 directions x 2 palettes; build the sheet.

Run colour.py first. Then:

    python design/brand/gen/colour_sheet.py --icons <simple-icons>/icons

The simple-icons SVGs (CC0) for GitHub, Linear, Vercel, Supabase, Figma and Raycast (16.x) and
Slack (10.4.0; later versions dropped it) are used only as references in the era test. They are
not committed.
"""

from __future__ import annotations

import argparse
import base64
import html
import json
import math
import pathlib
import re
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import develop

HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE.parent / "concepts" / "round-colour"
FACTS = json.loads((HERE / "data" / "colour.json").read_text())
PAL, MIX = FACTS["palettes"], FACTS["mix"]
INK_L, INK_D = develop.INK_LIGHT, develop.INK_DARK
BG_L, BG_D = develop.BG_LIGHT, develop.BG_DARK
MUTED_L, MUTED_D = develop.MUTED_LIGHT, develop.MUTED_DARK
TAGLINE = develop.TAGLINE
THEME = {"light": (INK_L, BG_L), "dark": (INK_D, BG_D)}

CELLS = [(d, p) for d in ("c1", "c2", "c3") for p in ("p1", "p2")]
NAMES = {
    "c1": "C1 · Overprint",
    "c2": "C2 · Broken cell",
    "c3": "C3 · Loud cut",
    "p1": "P1 · blue, amber, pink",
    "p2": "P2 · magenta, orange, crimson",
}
REFS = [
    ("github", "GitHub", "#181717"),
    ("linear", "Linear", "#5E6AD2"),
    ("vercel", "Vercel", "#000000"),
    ("supabase", "Supabase", "#3FCF8E"),
    ("figma", "Figma", "#F24E1E"),
    ("slack", "Slack", "#4A154B"),
    ("raycast", "Raycast", "#FF6363"),
]
GATE_NAMES = {
    "1": "Gate 1 · In-word read, 120 px greyscale",
    "2": "Gate 2 · Blind read, 16 px",
    "3": "Gate 3 · Avatar 40 px",
    "4": "Gate 4 · One colour",
    "5": "Gate 5 · CLI banner",
    "6": "Gate 6 · Era test, 32 px",
    "7": "Gate 7 · Originality",
    "8": "Gate 8 · Apostrophe, 16 / 32 / 40 px",
    "9": "Gate 9 · Not generic",
}
BANNER_ROLES = {"c1": "iabm", "c2": "iabf", "c3": "iabf"}
G1_WORDMARK_WIDTH, G1_BANNER_COLS = 500.9, 76  # keep the glyph round's cell size

# (verdict, note) per cell and gate, written after looking at the renders in this sheet, with
# the 16, 32 and 40 px icons and the 120 px wordmarks also checked at native pixels, zoomed.
_ORIG = {
    "c1": ("PASS", "Overprint is a stock technique; no developer tool uses an overprinted 'es'."),
    "c2": (
        "PASS",
        "Closest family: Adobe's two-letter app tiles (Ps, Ai). The wedge through the edge "
        "is the part no one else has.",
    ),
    "c3": (
        "PASS",
        "No brand uses it, but 'ES monogram with slash' is a stock template: the least ownable.",
    ),
}
_NOTES: dict[str, dict[str, tuple[str, str]]] = {
    "c1": {
        "1": (
            "PASS",
            "Reads as writeskew. The e and s turn mid-grey but stay whole; the overlap does not "
            "show at this size.",
        ),
        "2": (
            "PASS",
            "First read: es. The overlap is under a pixel: a dark seam on light, a pale one on "
            "dark.",
        ),
        "3": ("PASS", "Clear 'es' in the org header and the PR row, light and dark."),
        "4": ("PASS", "The s wins; the e stops at a gap at the top and at the tail. Both read."),
        "5": (
            "PASS",
            "Reads as writeskew; the overlap becomes a 4-cell seam of the mix colour between "
            "e and s, so the collision stays.",
        ),
        "6": (
            "FAIL",
            "Looks dated: at 32 px the overprint is a seam, so the mark is two letters painted "
            "two flat colours, the Web 2.0 look (Google, eBay, Flickr) that sank T2.",
        ),
        "8": (
            "FAIL",
            "Light: reads as two inks overlapping. Dark: the screen mix is lighter than both "
            "letters, so the top lens pops out as a pale teardrop: e's at 32 and 40 px.",
        ),
    },
    "c2": {
        "1": (
            "PASS",
            "Reads as writeskew: the cell's border goes round the whole word, so the word is "
            "never split; the break is a small notch above the e and s. (A cell round 'es' "
            "alone failed here, filled or as a border: it read writ-box-kew.)",
        ),
        "2": (
            "PASS",
            "First read: an app tile with es in it. The red break is a tick 2 to 3 px wide and "
            "5 px tall across the top edge, and stays visible.",
        ),
        "3": (
            "PASS",
            "Reads as an app icon in the org header and the PR row. In the round crop the "
            "tile's corners are clipped; the letters and the break stay.",
        ),
        "4": (
            "PASS",
            "The tile with the letters knocked out; the break is a V-shaped gap through the "
            "top edge into the join. The word version keeps the border with the same gap.",
        ),
        "5": (
            "PASS",
            "The best banner of the six: writeskew in a box-drawn cell, and the break is a "
            "10-cell red wedge through the top border into the join.",
        ),
        "6": (
            "PASS",
            "Belongs: one solid rounded tile, like Raycast's in the row; the two colours are "
            "content inside one object, not painted letters. The weak point: they still are "
            "two flat colours inside.",
        ),
        "8": (
            "PASS",
            "The wedge starts outside the tile and crosses its edge, so it reads as a break in "
            "the cell, not as a mark in the word, at 16, 32 and 40 px.",
        ),
    },
    "c3": {
        "1": (
            "FAIL",
            "Reads write/skew: at 120 px the cut is a slash with a gap each side, and it "
            "splits the word in two.",
        ),
        "2": ("PASS", "First read: e/s. Both letters read; the red cut is the loudest part."),
        "3": ("PASS", "Clear 'e/s' in the org header and the PR row, light and dark."),
        "4": ("PASS", "The cut becomes a slanted gap through the shared stroke. Both read."),
        "5": (
            "PASS",
            "Reads as writeskew; with no room for the gaps the cut becomes a 2-column red bar "
            "against the e (10 cells), so the collision stays.",
        ),
        "6": (
            "FAIL",
            "Looks dated: three flat colours on three shapes (e, slash, s) is 2000s letter "
            "painting next to the one-object marks in the row.",
        ),
        "8": (
            "PASS",
            "Never e's: the cut runs the full x-height, so it reads as a slash (e/s), which "
            "costs it gate 1 instead.",
        ),
    },
}
_NOT_GENERIC = {
    "c1-p1": (
        "FAIL",
        "Seen cold: 'a blue e and an amber s, slightly overlapping'. The olive overlap reads "
        "as a shadow, so the sentence is only the letters.",
    ),
    "c1-p2": (
        "PASS",
        "Seen cold: 'a magenta e and an orange s printed over each other; where they overlap "
        "the ink turns red'.",
    ),
    "c2-p1": (
        "PASS",
        "Seen cold: 'a dark tile with a blue e and an amber s; a red wedge breaks through the "
        "top edge into the point where they meet'.",
    ),
    "c2-p2": (
        "PASS",
        "Seen cold: 'a dark tile with a magenta e and an orange s; a red wedge breaks through "
        "the top edge into the point where they meet'.",
    ),
    "c3-p1": ("PASS", "Seen cold: 'a blue e and an amber s split by a red slash'."),
    "c3-p2": ("PASS", "Seen cold: 'a magenta e and an orange s split by a red slash'."),
}


def _verdicts(d: str, p: str) -> dict[str, tuple[str, str]]:
    return {**_NOTES[d], "7": _ORIG[d], "9": _NOT_GENERIC[f"{d}-{p}"]}


VERDICTS: dict[str, dict[str, tuple[str, str]]] = {
    f"{d}-{p}": _verdicts(d, p) for d in ("c1", "c2", "c3") for p in ("p1", "p2")
}
RANKING: list[str] = [
    "C2 · P2, broken cell, riso palette: the strongest 16 px silhouette (a tile with a "
    "notch), the best CLI banner, and every colour has one job: magenta and orange are the "
    "two writes, crimson is the break. Risk: the family look of Adobe's two-letter tiles.",
    "C2 · P1, the same mark with the earlier trio: it passes every gate, but the blue e and "
    "amber s inside the tile keep the Google-like feel that P2 was made to lose.",
]
OUT_LINES: list[str] = [
    "C1 · P1: out at gates 6, 8 and 9. Its overprint (dark olive) does not read as failure.",
    "C1 · P2: out at gates 6 and 8. The best idea at large sizes (the overlap really prints "
    "red), but at 32 px it is two painted letters, and on dark the pale lens reads e's.",
    "C3 · P1 and C3 · P2: out at gates 1 and 6. The cut reads as a slash: write/skew in the "
    "word, three flat colours in the era row.",
]
FINDINGS: list[str] = [
    "Overprint (two inks, multiply) is a stock print and Illustrator technique, so the effect "
    "is not ownable on its own; no developer tool uses an overprinted 'es'. What C1 owns is the "
    "G1 shape and the fact that its overlap is the collision.",
    "Two letters on a dark rounded square is the family look of Adobe's app tiles (Ps, Ai) and "
    "of stock 'es' app-icon templates (Dreamstime, Shutterstock). The wedge through the edge is "
    "the part no one else has.",
    "'ES monogram with slash' is a stock template (VectorStock, Shutterstock). No brand uses "
    "it, but C3 is the least ownable of the three.",
    "Earlier checks still hold: no 'es' ligature brand; Yamaha, Impossible Foods and the "
    "blivet marks are not close.",
]
P2_WHY = [
    (
        "buyer A",
        "magenta",
        "The riso pink plate: no blue at all, so the mark leaves the "
        "Google and link-blue family, and it is the ink that turns red over orange.",
    ),
    (
        "buyer B",
        "orange",
        "The riso orange plate: far from magenta in hue and lightness, and "
        "darkened one step so it also passes 3:1 on C2's light cell.",
    ),
    (
        "failure",
        "crimson",
        "The painted stand-in for the real overprint red: it keeps 3:1 on "
        "dark, which the true mix cannot, and leans to rose so it stays apart from the orange "
        "for colour-blind readers.",
    ),
]
MOTION_NOTE = (
    "c2-p2-motion.svg, 2 s, plays once: the e and the s come in from both sides of the cell, "
    "collide at 1 s, and the wedge breaks the cell's edge. CSS animation inside the SVG, so it "
    "runs in an img tag (README, landing page). With prefers-reduced-motion, or in a viewer "
    "that does not run CSS, only the finished mark shows; it is also the last frame. In dark "
    "mode the cell turns light (prefers-color-scheme)."
)
MOTION_TIMES = [0, 0.3, 0.6, 0.85, 1.03, 1.12, 1.25, 2.0]


# --- colour facts ------------------------------------------------------------------------

MACHADO = {  # severity 1.0, linear RGB (Machado, Oliveira and Fernandes 2009)
    "protan": [
        [0.152286, 1.052583, -0.204868],
        [0.114503, 0.786281, 0.099216],
        [-0.003882, -0.048116, 1.051998],
    ],
    "deutan": [
        [0.367322, 0.860646, -0.227968],
        [0.280085, 0.672501, 0.047413],
        [-0.011820, 0.042940, 0.968881],
    ],
}


def linear(hex_: str) -> list[float]:
    c = [int(hex_[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    return [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c]


def lab(c: list[float]) -> tuple[float, float, float]:
    r, g, b = (min(max(v, 0.0), 1.0) for v in c)
    x = (0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047
    y = 0.2126 * r + 0.7152 * g + 0.0722 * b
    z = (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883

    def f(t: float) -> float:
        return t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116

    return 116 * f(y) - 16, 500 * (f(x) - f(y)), 200 * (f(y) - f(z))


def cvd_distance(a: str, b: str) -> float:
    """Smallest CIE76 distance between a and b as protanopes and deuteranopes see them."""
    out = []
    for m in MACHADO.values():
        sa, sb = ([sum(m[i][j] * linear(h)[j] for j in range(3)) for i in range(3)] for h in (a, b))
        out.append(math.dist(lab(sa), lab(sb)))
    return min(out)


# --- page parts --------------------------------------------------------------------------


def text(name: str) -> str:
    return (OUT / name).read_text(encoding="utf-8")


def uri_text(svg_text: str, ink: str) -> str:
    raw = svg_text.replace("currentColor", ink).encode()
    return "data:image/svg+xml;base64," + base64.b64encode(raw).decode()


def img(name: str, w: float, ink: str = INK_L, style: str = "", h: float | None = None) -> str:
    s = text(name)
    vw, vh = develop.viewbox(s)
    h = h if h is not None else w * vh / vw
    return (
        f'<img src="{uri_text(s, ink)}" width="{w:.0f}" height="{h:.0f}" '
        f'style="display:block;{style}" alt="">'
    )


def badge(v: str) -> str:
    return f'<span class="b {v.lower()}">{v}</span>'


def zoom(name: str, size: int, bg: str, ink: str = INK_L) -> str:
    return (
        f'<canvas class="z" width="{size}" height="{size}" style="width:{size * 4}px;'
        f'height:{size * 4}px" data-src="{uri_text(text(name), ink)}" data-bg="{bg}">'
        "</canvas>"
    )


def gh(icon: str) -> str:
    out = []
    for dark in (False, True):
        ink, bg, mut, line = (
            (INK_D, BG_D, MUTED_D, "#30363D") if dark else (INK_L, BG_L, MUTED_L, "#D0D7DE")
        )
        for round_ in (False, True):
            r = "50%" if round_ else "6px"
            av = f'<div class="av" style="border-radius:{r}">{img(icon, 32, h=32)}</div>'
            if round_:
                right = (
                    f'<div class="bubble" style="border-color:{line}"><span style="color:{mut}">'
                    f'<b style="color:{ink}">writeskew</b> bot commented</span><br>'
                    "<code>FAIL WS-001 · 18 orders</code></div>"
                )
            else:
                right = (
                    f'<div><b>writeskew</b><div class="tg" style="color:{mut}">'
                    f"{html.escape(TAGLINE)}</div></div>"
                )
            out.append(f'<div class="gh" style="background:{bg};color:{ink}">{av}{right}</div>')
    return "".join(out)


def readme(cell: str) -> str:
    out = []
    for theme in ("light", "dark"):
        ink, bg = THEME[theme]
        mut, line = (MUTED_L, "#D0D7DE") if theme == "light" else (MUTED_D, "#30363D")
        out.append(
            f'<div class="rd" style="background:{bg};color:{ink};border-color:{line};'
            f'filter:grayscale(1)"><div class="rdh" style="color:{mut};'
            f'border-color:{line}">README.md · greyscale</div><div class="rdb">'
            f"{img(f'{cell}-wordmark-{theme}.svg', 120)}"
            "<p>Your tests send one request at a time.</p></div></div>"
        )
    return "".join(out)


def era(cell: str, refs: dict[str, str]) -> str:
    rows = []
    for theme in ("light", "dark"):
        ink, bg = THEME[theme]
        cells = []
        for slug, _, hexc in REFS:
            col = hexc if develop.ratio(hexc, bg) >= 3 else ink
            svg_ = refs[slug].replace("<svg ", f'<svg fill="{col}" ', 1)
            cells.append(f'<img src="{uri_text(svg_, ink)}" width="32" height="32" alt="">')
        cells.append(f'<span class="ours">{img(f"{cell}-icon-32-{theme}.svg", 32, h=32)}</span>')
        rows.append(f'<div class="era" style="background:{bg}">{"".join(cells)}</div>')
    return "".join(rows)


def apostrophe(cell: str) -> str:
    rows = []
    for theme in ("light", "dark"):
        _, bg = THEME[theme]
        rows.append(
            f'<div class="ap" style="background:{bg}">'
            f"{img(f'{cell}-icon-16-{theme}.svg', 16, h=16)}"
            f"{img(f'{cell}-icon-32-{theme}.svg', 32, h=32)}"
            f"{img(f'{cell}-glyph-{theme}.svg', 40, h=40)}</div>"
        )
    return f'<div class="pair">{"".join(rows)}</div>'


# --- CLI banner --------------------------------------------------------------------------


def term_palette(d: str, p: str) -> dict[str, str]:
    return {
        "ink": INK_D,
        "a": PAL[p]["a"],
        "b": PAL[p]["b"],
        "f": PAL[p]["f"],
        "mix": MIX[p]["dark"],
    }


def coverage(svg_file: pathlib.Path, w: int, h: int, tmp: pathlib.Path) -> list[dict[str, float]]:
    """Per pixel, how much of it each fill colour covers, with later paths on top. One raster
    per path, so a blended edge pixel never turns into a third colour."""
    src = svg_file.read_text()
    head = src[: src.index("<path")]
    found = re.findall(r'<path fill="([^"]+)" d="[^"]*"/>', src)
    paths = re.findall(r'<path fill="[^"]+" d="[^"]*"/>', src)
    alphas = []
    for k, el in enumerate(paths):
        f = tmp / f"layer-{k}.svg"
        f.write_text(head + el + "\n</svg>\n", encoding="utf-8")
        rgba = json.loads(develop.node("raster", str(f), f"{w}x{h}", INK_D))["rgba"]
        alphas.append([v / 255 for v in rgba[3::4]])
    out = []
    for i in range(w * h):
        cov: dict[str, float] = {}
        above = 1.0
        for fill_, a in zip(reversed(found), reversed(alphas), strict=True):
            cov[fill_] = cov.get(fill_, 0.0) + a[i] * above
            above *= 1 - a[i]
        out.append(cov)
    return out


def banner_cells(d: str, p: str, tmp: pathlib.Path) -> list[list[tuple[str, str, str]]]:
    svg_file = OUT / f"{d}-{p}-wordmark-dark.svg"
    vw, _ = develop.viewbox(svg_file.read_text())
    w, h = round(G1_BANNER_COLS * vw / G1_WORDMARK_WIDTH), 20
    pal = term_palette(d, p)
    role = {v.upper(): k for k, v in pal.items() if k[0] in BANNER_ROLES[d]}
    cov = coverage(svg_file, w, h, tmp)

    def at(x: int, y: int) -> str | None:
        c = cov[y * w + x]
        if sum(c.values()) < 0.5:
            return None
        return role[max(c, key=lambda k: c[k]).upper()]

    rows = []
    for y in range(0, h, 2):
        row = []
        for x in range(w):
            top, bot = at(x, y), at(x, y + 1) if y + 1 < h else None
            if top and bot:
                row.append(("█", top, "") if top == bot else ("▀", top, bot))
            elif top or bot:
                row.append(("▀", top, "") if top else ("▄", bot, ""))
            else:
                row.append((" ", "", ""))
        rows.append(row)
    while rows and all(c[0] == " " for c in rows[-1]):
        rows.pop()
    while rows and all(c[0] == " " for c in rows[0]):
        rows.pop(0)
    return rows


def ansi(c: tuple[str, str, str], pal: dict[str, str]) -> str:
    ch, fg, bg = c
    if ch == " ":
        return " "

    def rgb(k: str) -> str:
        return ";".join(str(int(pal[k][i : i + 2], 16)) for i in (1, 3, 5))

    return f"\x1b[38;2;{rgb(fg)}m" + (f"\x1b[48;2;{rgb(bg)}m" if bg else "") + ch + "\x1b[0m"


def terminal_page(
    d: str, p: str, tmp: pathlib.Path
) -> tuple[str, list[str], list[str], dict[str, int]]:
    cells = banner_cells(d, p, tmp)
    pal = term_palette(d, p)
    lines = develop.banner_text_lines()
    counts: dict[str, int] = {}
    for row in cells:
        for ch, fg, bg in row:
            for k in (fg, bg):
                if ch != " " and k and k != "ink":
                    counts[k] = counts.get(k, 0) + 1

    def row_html(row: list[tuple[str, str, str]]) -> str:
        out = []
        for ch, fg, bg in row:
            if ch == " ":
                out.append(" ")
                continue
            st = f"color:{pal[fg]}" + (f";background:{pal[bg]}" if bg else "")
            out.append(f'<span style="{st}">{ch}</span>')
        return "".join(out)

    plain = ["".join("█" if c[0] != " " and c[2] else c[0] for c in r).rstrip() for r in cells]
    coloured = ["".join(ansi(c, pal) for c in r).rstrip() for r in cells]
    rest = [lines[1], lines[2], "", *lines[4:]]
    page = (
        "<!doctype html><meta charset=utf-8><style>body{margin:0;background:#0D1117}"
        "pre{margin:0;padding:14px 18px;color:#E6EDF3;"
        "font:16.6667px/22px 'JetBrains Mono',monospace}.fail{color:#FF7A9C;font-weight:700}"
        "</style><pre>"
        + "\n".join(row_html(r) for r in cells)
        + "\n<b>"
        + html.escape(lines[1])
        + "</b>\n"
        + html.escape(lines[2])
        + "\n\n"
        + "\n".join(
            html.escape(x).replace("FAIL", '<span class="fail">FAIL</span>') for x in lines[4:]
        )
        + "</pre><script>document.fonts.ready.then(()=>document.body.dataset.ready='1')"
        "</script>"
    )
    return page, plain + rest, coloured + rest, counts


# --- tables ------------------------------------------------------------------------------

CELL_BG = {"cell, light page": INK_L, "cell, dark page": INK_D}


def contrast_table() -> str:
    bgs = [("page #FFFFFF", BG_L), ("page #0D1117", BG_D), *CELL_BG.items()]
    rows = []
    for p in ("p1", "p2"):
        items = [
            ("buyer A", PAL[p]["a"]),
            ("buyer B", PAL[p]["b"]),
            ("failure", PAL[p]["f"]),
            ("C1 mix, light (multiply)", MIX[p]["light"]),
            ("C1 mix, dark (screen)", MIX[p]["dark"]),
        ]
        for label, c in items:
            cells = []
            for _, bg in bgs:
                r = develop.ratio(c, bg)
                cells.append(f"<td>{r:.2f}</td><td>{badge('PASS' if r >= 3 else 'FAIL')}</td>")
            rows.append(
                f"<tr><td><b>{p.upper()}</b> {label}</td><td><i style='background:{c}'></i>{c}"
                f"</td>{''.join(cells)}</tr>"
            )
    head = (
        "<tr><th></th><th>colour</th>"
        + "".join(f"<th colspan=2>on {html.escape(n)}</th>" for n, _ in bgs)
        + "</tr>"
    )
    return f"<table class=ct>{head}{''.join(rows)}</table>"


def palette_box() -> str:
    cvd = []
    for p in ("p1", "p2"):
        a, b, f = PAL[p]["a"], PAL[p]["b"], PAL[p]["f"]
        cvd.append(
            f"{p.upper()}: A/B {cvd_distance(a, b):.0f}, A/F {cvd_distance(a, f):.0f}, "
            f"B/F {cvd_distance(b, f):.0f}, B/mix {cvd_distance(b, MIX[p]['light']):.0f}"
        )
    why = "".join(
        f"<li><i style='background:{PAL['p2'][k]}'></i><b>{html.escape(role)} "
        f"{PAL['p2'][k]} ({name})</b>: {html.escape(reason)}</li>"
        for (role, name, reason), k in zip(P2_WHY, "abf", strict=True)
    )
    mix_lines = "".join(
        f"<li><b>{p.upper()}</b>: light {MIX[p]['light']} "
        f"({develop.ratio(MIX[p]['light'], BG_L):.2f}:1 on white), dark {MIX[p]['dark']} "
        f"({develop.ratio(MIX[p]['dark'], BG_D):.2f}:1 on #0D1117). "
        f"{html.escape(MIX_READ[p])}</li>"
        for p in ("p1", "p2")
    )
    return (
        f'<div class="box"><h3>P2, one line per hue</h3><ul class=sw>{why}</ul>'
        "<h3>C1: the overprint colour, measured</h3><ul>" + mix_lines + "</ul>"
        "<p class=note>Colour-blind separation, smallest CIE76 ΔE as protanopes and "
        "deuteranopes see it (Machado 2009): " + html.escape("; ".join(cvd)) + ".</p></div>"
    )


MIX_READ = {
    "p1": "Neither reads as failure: on light the overlap is a dark olive smudge, on dark a pale "
    "lavender.",
    "p2": "On light it reads as failure: a deep red, darker than both plates, the true mix. On "
    "dark the screen mix is a pale pink: it reads as a highlight, not as failure.",
}


CSS = f"""
*{{box-sizing:border-box}} body{{margin:0;padding:24px;width:2160px;background:#E9EBEE;
color:{INK_L};font:12px/1.4 system-ui,sans-serif}}
h1{{margin:0;font-size:26px}} h2{{margin:20px 0 8px;font-size:19px}}
.lead{{margin:4px 0 10px;color:{MUTED_L};max-width:1800px;font-size:13px}}
.top{{display:grid;grid-template-columns:1150px 1fr;gap:14px}}
.ct{{border-collapse:collapse;background:#fff;border-radius:10px;width:100%}}
.ct td,.ct th{{padding:3px 8px;text-align:left}} .ct i,.sw i{{display:inline-block;
width:10px;height:10px;border-radius:2px;margin-right:5px;vertical-align:-1px}}
.sw{{padding-left:0;list-style:none}}
.grid{{display:grid;grid-template-columns:150px repeat(6,312px);gap:8px 10px}}
.rowh{{font-weight:700;font-size:13px;padding-top:4px}}
.colh{{background:#fff;border-radius:8px;padding:8px 10px;font-weight:700;font-size:14px}}
.colh span{{display:block;font-weight:400;color:{MUTED_L};font-size:12px}}
.c{{background:#F6F7F9;border-radius:8px;padding:8px;display:flex;flex-direction:column;gap:6px}}
.pair{{display:flex;gap:6px}} .bx{{background:{BG_L};border-radius:6px;padding:6px;display:grid;
place-items:center}} .bx.dk{{background:{BG_D}}}
.zs{{display:flex;gap:6px;align-items:flex-start;flex-wrap:wrap}}
canvas.z{{image-rendering:pixelated;outline:1px dashed #9AA1A9}}
.b{{display:inline-block;font-weight:800;font-size:11px;padding:2px 7px;border-radius:4px}}
.b.pass{{background:#DCF5E5;color:#14532D}} .b.fail{{background:#FBDCE5;color:#8A1538}}
.note{{margin:0;font-size:11.5px}}
.gh{{display:flex;gap:8px;align-items:center;padding:6px 8px;border-radius:6px;font-size:12px}}
.tg{{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:220px}}
.av{{width:40px;height:40px;background:#fff;display:grid;place-items:center;flex:none;
box-shadow:0 0 0 1px rgba(127,127,127,.35);overflow:hidden}}
.bubble{{border:1px solid;border-radius:6px;padding:3px 8px;flex:1;font-size:11px}}
.bubble code{{font:11px 'JetBrains Mono',monospace}}
.rd{{border:1px solid;border-radius:6px;overflow:hidden}} .rdh{{padding:4px 8px;
border-bottom:1px solid;font-size:11px}} .rdb{{padding:8px 10px}} .rdb p{{margin:6px 0 0}}
.blind,.ap{{display:flex;gap:12px;align-items:center;border-radius:6px;padding:8px}}
.blind{{background:#fff}} .ap{{flex:1}}
.era{{display:flex;gap:3px;align-items:center;padding:8px 6px;border-radius:6px}}
.ours{{outline:2px solid #D6336C;outline-offset:2px;border-radius:2px;margin-left:3px}}
.shot{{width:100%;border-radius:6px;display:block}}
.foot{{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin-top:14px}}
.box{{background:#fff;border-radius:10px;padding:12px 16px;font-size:13px}}
.box h3{{margin:0 0 6px}} .box li{{margin:4px 0}}
.strip{{display:flex;gap:8px;flex-wrap:wrap}} .strip figure{{margin:0;text-align:center}}
.strip img{{display:block;border-radius:8px;outline:1px solid #D0D7DE}}
.strip figcaption{{font-size:11px;color:{MUTED_L}}}
"""

JS = """(async()=>{for(const c of document.querySelectorAll('canvas.z')){const i=new Image();
i.src=c.dataset.src;await i.decode();const x=c.getContext('2d');x.fillStyle=c.dataset.bg;
x.fillRect(0,0,c.width,c.height);x.drawImage(i,0,0,c.width,c.height);}
for(const i of document.images){try{await i.decode()}catch(e){}}await document.fonts.ready;
document.body.dataset.ready='1'})();"""


def column(d: str, p: str, refs: dict[str, str], term_png: pathlib.Path) -> dict[str, str]:
    c = f"{d}-{p}"
    cells = {
        "Glyph, light and dark": (
            f'<div class="pair"><div class="bx">{img(f"{c}-glyph-light.svg", 140, h=140)}</div>'
            f'<div class="bx dk">{img(f"{c}-glyph-dark.svg", 140, h=140)}</div></div>'
        ),
        "Wordmark large / medium": (
            f'<div class="bx">{img(f"{c}-wordmark-light.svg", 290)}</div>'
            f'<div class="bx dk">{img(f"{c}-wordmark-dark.svg", 290)}</div>'
            f'<div class="pair"><div class="bx">{img(f"{c}-wordmark-light.svg", 140)}</div>'
            f'<div class="bx dk">{img(f"{c}-wordmark-dark.svg", 140)}</div></div>'
        ),
        "Hinted 16 and 32 px, 4×": (
            '<div class="zs">'
            + zoom(f"{c}-icon-16-light.svg", 16, BG_L)
            + zoom(f"{c}-icon-32-light.svg", 32, BG_L)
            + zoom(f"{c}-icon-16-dark.svg", 16, BG_D)
            + zoom(f"{c}-icon-32-dark.svg", 32, BG_D)
            + "</div>"
        ),
    }
    ev = {
        "1": readme(c),
        "2": (
            f'<div class="blind">{img(f"{c}-icon-16-light.svg", 16, h=16)}'
            f'<div class="bx dk">{img(f"{c}-icon-16-dark.svg", 16, h=16)}</div></div>'
        ),
        "3": gh(f"{c}-icon-32-light.svg"),
        "4": (
            f'<div class="pair"><div class="bx">{img(f"{d}-mono-glyph.svg", 90, h=90)}'
            f'</div><div class="bx dk">{img(f"{d}-mono-glyph.svg", 90, INK_D, h=90)}</div>'
            f'<div class="bx">{img(f"{d}-mono-icon-16.svg", 16, h=16)}</div></div>'
            f'<div class="bx">{img(f"{d}-mono-wordmark.svg", 260)}</div>'
            f'<div class="bx dk">{img(f"{d}-mono-wordmark.svg", 260, INK_D)}</div>'
        ),
        "5": f'<img class="shot" src="{term_png.as_uri()}">',
        "6": era(c, refs),
        "7": "",
        "8": apostrophe(c),
        "9": f'<div class="bx">{img(f"{c}-glyph-light.svg", 64, h=64)}</div>',
    }
    for k, body in ev.items():
        v, note = VERDICTS.get(c, {}).get(k, ("TBD", ""))
        cells[GATE_NAMES[k]] = f'<div>{badge(v)}</div>{body}<p class="note">{html.escape(note)}</p>'
    return cells


def motion_strip(frames: list[pathlib.Path], still: pathlib.Path) -> str:
    cells = [
        f'<figure><img src="{f.as_uri()}" width="96" height="96"><figcaption>{t:g} s'
        "</figcaption></figure>"
        for f, t in zip(frames, MOTION_TIMES, strict=True)
    ]
    cells.append(
        f'<figure><img src="{still.as_uri()}" width="96" height="96"><figcaption>reduced '
        "motion</figcaption></figure>"
    )
    return f'<div class="strip">{"".join(cells)}</div>'


def build(
    refs: dict[str, str],
    terms: dict[str, pathlib.Path],
    frames: list[pathlib.Path],
    still: pathlib.Path,
) -> str:
    cols = {f"{d}-{p}": column(d, p, refs, terms[f"{d}-{p}"]) for d, p in CELLS}
    head = "<div></div>" + "".join(
        f'<div class="colh">{NAMES[d]}<span>{NAMES[p]}</span></div>' for d, p in CELLS
    )
    rows = []
    for key in cols["c1-p1"]:
        rows.append(
            f'<div class="rowh">{html.escape(key)}</div>'
            + "".join(f'<div class="c">{cols[f"{d}-{p}"][key]}</div>' for d, p in CELLS)
        )
    passed = [k for k in cols if all(v == "PASS" for v, _ in VERDICTS[k].values())]
    lead = (
        "Three ways to give colour a job, all on G1 (the shared-stroke 'es' built from the real "
        "Atkinson Hyperlegible Next ExtraBold outlines, same metrics, same s position: 390 "
        "units) × two palettes, through nine pass/fail gates. Renders are real: 16 and 32 px "
        "icons are hinted, greyscale by CSS filter, terminal in JetBrains Mono. Era-test "
        "references: simple-icons (CC0), reference only. The C2 wordmark puts the whole word in "
        "the cell: a cell round 'es' alone failed gate 1. Cells that pass every gate: "
        + (", ".join(passed) or "none")
        + "."
    )
    foot = (
        '<div class="foot"><div class="box"><h3>Ranking (cells that pass every gate)'
        "</h3><ol>" + "".join(f"<li>{html.escape(r)}</li>" for r in RANKING) + "</ol>"
        "<h3>Out</h3><ul>"
        + "".join(f"<li>{html.escape(r)}</li>" for r in OUT_LINES)
        + "</ul>"
        + f"<h3>Motion</h3><p>{html.escape(MOTION_NOTE)}</p>{motion_strip(frames, still)}"
        + '</div><div class="box"><h3>Originality check</h3><ul>'
        + "".join(f"<li>{html.escape(r)}</li>" for r in FINDINGS)
        + "</ul></div></div>"
    )
    return (
        f'<!doctype html><meta charset="utf-8"><style>{CSS}</style>'
        f"<h1>writeskew · colour round</h1><p class=lead>{html.escape(lead)}</p>"
        f'<div class="top"><div><h2>Contrast (measured, graphics need 3:1)</h2>'
        f"{contrast_table()}<p class=note>Rule kept from design/brand.md: brand colours are "
        "for the mark and large type only; small text is ink.</p></div>"
        f"<div><h2>Palettes</h2>{palette_box()}</div></div>"
        f"<h2>Directions × palettes through the gates</h2>"
        f'<div class="grid">{head}{"".join(rows)}</div>{foot}<script>{JS}</script>'
    )


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--icons", required=True, help="folder with the simple-icons SVGs")
    ap.add_argument("--keep", help="keep the work files (sheet HTML, terminal shots) here")
    a = ap.parse_args()
    refs = {slug: (pathlib.Path(a.icons) / f"{slug}.svg").read_text() for slug, _, _ in REFS}
    with tempfile.TemporaryDirectory() as tmp:
        t_ = pathlib.Path(a.keep or tmp)
        t_.mkdir(parents=True, exist_ok=True)
        terms, counts = {}, {}
        for d, p in CELLS:
            page, plain, coloured, n = terminal_page(d, p, t_)
            (OUT / f"{d}-{p}-banner.txt").write_text("\n".join(plain) + "\n", encoding="utf-8")
            (OUT / f"{d}-{p}-banner.ansi").write_text("\n".join(coloured) + "\n", encoding="utf-8")
            (t_ / f"term-{d}-{p}.html").write_text(page, encoding="utf-8")
            terms[f"{d}-{p}"] = t_ / f"term-{d}-{p}.png"
            counts[f"{d}-{p}"] = n
            develop.node("page", str(t_ / f"term-{d}-{p}.html"), str(terms[f"{d}-{p}"]), "900")
        motion = OUT / "c2-p2-motion.svg"
        times = ",".join(f"{t:g}" for t in MOTION_TIMES)
        develop.node("frames", str(motion), str(t_ / "motion"), "192x192", times)
        develop.node("frames", str(motion), str(t_ / "still"), "192x192", "0", BG_L, "reduce")
        frames = [t_ / f"motion-{i}.png" for i in range(len(MOTION_TIMES))]
        sheet = build(refs, terms, frames, t_ / "still-0.png")
        (t_ / "sheet.html").write_text(sheet, encoding="utf-8")
        develop.node("page", str(t_ / "sheet.html"), str(OUT / "sheet.png"), "2160")
    print("banner colour cells:", json.dumps(counts))
    print("wrote", OUT / "sheet.png")


if __name__ == "__main__":
    main()
