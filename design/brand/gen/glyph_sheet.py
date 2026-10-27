"""Glyph round: run the seven gates on 3 glyphs x 2 colour treatments; build the sheet.

Run glyph.py first. Then:

    python design/brand/gen/glyph_sheet.py --icons <simple-icons>/icons

The simple-icons SVGs (CC0) for GitHub, Linear, Vercel, Supabase, Bun and uv are used only
as references in the era test. They are not committed.
"""

from __future__ import annotations

import argparse
import base64
import html
import json
import pathlib
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import develop

HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE.parent / "concepts" / "round-glyph"
INK_L, INK_D = develop.INK_LIGHT, develop.INK_DARK
BG_L, BG_D = develop.BG_LIGHT, develop.BG_DARK
MUTED_L, MUTED_D = develop.MUTED_LIGHT, develop.MUTED_DARK
A, B, F = develop.A, develop.B, develop.F
TAGLINE = develop.TAGLINE

COMBOS = [(g, t) for g in ("g1", "g2", "g3") for t in ("t1", "t2")]
NAMES = {
    "g1": "G1 · Shared stroke",
    "g2": "G2 · Smooth overlap",
    "g3": "G3 · Interlock",
    "t1": "T1 · one accent",
    "t2": "T2 · A + B",
}
REFS = [
    ("github", "GitHub", "#181717"),
    ("linear", "Linear", "#5E6AD2"),
    ("vercel", "Vercel", "#000000"),
    ("supabase", "Supabase", "#3FCF8E"),
    ("bun", "Bun", "#000000"),
    ("uv", "uv", "#DE5FE9"),
]
GATE_NAMES = {
    "1": "Gate 1 · In-word read, 120 px greyscale",
    "2": "Gate 2 · Blind read, 16 px",
    "3": "Gate 3 · Avatar 40 px",
    "4": "Gate 4 · One colour",
    "5": "Gate 5 · CLI banner",
    "6": "Gate 6 · Era test, 32 px",
    "7": "Gate 7 · Originality",
}

# (verdict, note) per combo and gate. Written after looking at the renders in this sheet,
# with the 16 px icons and the 120 px wordmarks also checked at native pixels, zoomed.
_G1 = "Reads as writeskew at a glance. The glyph is the font's own e and s, so it does not "
_GREY = "look like another font."
_T2GREY = " The e and s turn mid-grey, lighter than the rest, but whole."
_ERA_T1 = (
    "PASS",
    "Belongs: like every mark in the row it is one solid, bold, one-colour "
    "silhouette; the pink is an accent, not a palette.",
)
_ERA_T2 = (
    "FAIL",
    "Looks dated: every mark in the row is one colour; two saturated letters "
    "side by side read as 2000s multicolour type (eBay, Google).",
)
_ORIG = ("PASS", "No 'es' ligature or monogram brand found, only stock and AI-generator templates.")
_AV = ("PASS", "Clear 'es' silhouette in the org header and the PR row, light and dark.")
_BLIND_T1 = "First read: es. The pink sliver can read as an apostrophe (e's) at a glance."
_BLIND_T2 = "First read: es, a blue e and an amber s: the clearest of the six."


def _verdicts(g: str, t: str) -> dict[str, tuple[str, str]]:
    blind = _BLIND_T1 if t == "t1" else _BLIND_T2
    if g == "g3":
        blind += (
            " The interlock is invisible at 16 px (gaps under half a pixel); it shows "
            "from about 64 px."
        )
    mono = {
        "g1": "The s's stroke wins; the e's top stroke and crossbar stop at a gap. Both read.",
        "g2": "The s cuts into the e with a gap at both overlaps. Both read.",
        "g3": "The over-and-under gaps carry the interlock: the best one-colour version.",
    }[g]
    pink = {"g1-t1": 3, "g1-t2": 4, "g3-t1": 4, "g3-t2": 5}
    if g == "g2":
        banner = (
            "FAIL",
            f"Medium overlap is under one cell: {0 if t == 't1' else 1} pink "
            "cell(s), the collision is lost. The large version keeps it (14 "
            "cells) but turns es into one block (writ▒kew).",
        )
    else:
        banner = (
            "PASS",
            f"Reads as writeskew; {pink[f'{g}-{t}']} pink cells keep the collision at the join.",
        )
    return {
        "1": ("PASS", _G1 + _GREY + (_T2GREY if t == "t2" else "")),
        "2": ("PASS", blind),
        "3": _AV,
        "4": ("PASS", mono),
        "5": banner,
        "6": _ERA_T1 if t == "t1" else _ERA_T2,
        "7": _ORIG,
    }


VERDICTS: dict[str, dict[str, tuple[str, str]]] = {
    f"{g}-{t}": _verdicts(g, t) for g in ("g1", "g2", "g3") for t in ("t1", "t2")
}
RANKING: list[str] = [
    "G1 · T1, shared stroke, one accent: the most 'one glyph' of the six (one stroke serves "
    "both letters, and the e's crossbar runs into the s), it passes every gate and sits in the "
    "era row; the risk is that the pink lens can read as an apostrophe (e's).",
    "G3 · T1, interlock, one accent: passes every gate and has the best one-colour version, "
    "but the over-and-under only shows from about 64 px, so at favicon size it is G1 with "
    "gaps; the same apostrophe risk.",
]
OUT_LINES: list[str] = [
    "G2 · T1: out at gate 5. The medium overlap (5 units) is under one banner cell, so the "
    "collision vanishes; the large overlap keeps it but loses the e.",
    "G2 · T2: out at gates 5 and 6.",
    "G1 · T2 and G3 · T2: out at gate 6. Two saturated letters look dated next to one-colour "
    "marks.",
]
FINDINGS: list[str] = [
    "'es' ligature as a logo: no brand found; the results were design guides and Unicode "
    "mailing-list posts on logos and ligatures.",
    "'es' / 'se' monogram: stock templates (Alamy, Scalebranding) and AI monogram generators "
    "(Icons8, VEED, Pixa). No developer tool uses one.",
    "Interlocking two letters is a common monogram style (the generators above), so G3 is "
    "less ownable than G1, though no product uses an interlocked es.",
    "Earlier checks still hold: Yamaha, Impossible Foods and the blivet marks are not close; "
    "none of the three glyphs has a fork.",
]


def text(name: str) -> str:
    return (OUT / name).read_text(encoding="utf-8")


def uri_text(svg_text: str, ink: str) -> str:
    raw = svg_text.replace("currentColor", ink).encode()
    return "data:image/svg+xml;base64," + base64.b64encode(raw).decode()


def img(name: str, w: float, ink: str, style: str = "", h: float | None = None) -> str:
    s = text(name)
    vw, vh = develop.viewbox(s)
    h = h if h is not None else w * vh / vw
    return (
        f'<img src="{uri_text(s, ink)}" width="{w:.0f}" height="{h:.0f}" '
        f'style="display:block;{style}" alt="">'
    )


def badge(v: str) -> str:
    return f'<span class="b {v.lower()}">{v}</span>'


def zoom(name: str, size: int, ink: str, bg: str) -> str:
    return (
        f'<canvas class="z" width="{size}" height="{size}" style="width:{size * 4}px;'
        f'height:{size * 4}px" data-src="{uri_text(text(name), ink)}" data-bg="{bg}">'
        "</canvas>"
    )


def avatar(name: str, round_: bool) -> str:
    r = "50%" if round_ else "6px"
    return f'<div class="av" style="border-radius:{r}">{img(name, 32, INK_L, h=32)}</div>'


def gh(name: str) -> str:
    out = []
    for dark in (False, True):
        ink, bg, mut, line = (
            (INK_D, BG_D, MUTED_D, "#30363D") if dark else (INK_L, BG_L, MUTED_L, "#D0D7DE")
        )
        out.append(
            f'<div class="gh" style="background:{bg};color:{ink}">{avatar(name, False)}'
            f'<div><b>writeskew</b><div class="tg" style="color:{mut}">'
            f"{html.escape(TAGLINE)}</div></div></div>"
        )
        out.append(
            f'<div class="gh" style="background:{bg};color:{ink}">{avatar(name, True)}'
            f'<div class="bubble" style="border-color:{line}"><span style="color:{mut}">'
            f'<b style="color:{ink}">writeskew</b> bot commented</span><br>'
            "<code>FAIL WS-001 · 18 orders</code></div></div>"
        )
    return "".join(out)


def readme(name: str) -> str:
    out = []
    for dark in (False, True):
        ink, bg, mut, line = (
            (INK_D, BG_D, MUTED_D, "#30363D") if dark else (INK_L, BG_L, MUTED_L, "#D0D7DE")
        )
        out.append(
            f'<div class="rd" style="background:{bg};color:{ink};border-color:{line};'
            f'filter:grayscale(1)"><div class="rdh" style="color:{mut};'
            f'border-color:{line}">README.md · greyscale</div><div class="rdb">'
            f"{img(name, 120, ink)}<p>Your tests send one request at a time.</p>"
            "</div></div>"
        )
    return "".join(out)


def era(name: str, refs: dict[str, str]) -> str:
    rows = []
    for ink, bg in ((INK_L, BG_L), (INK_D, BG_D)):
        cells = []
        for slug, _, hexc in REFS:
            col = hexc if develop.ratio(hexc, bg) >= 3 else ink
            svg_ = refs[slug].replace("<svg ", f'<svg fill="{col}" ', 1)
            cells.append(f'<img src="{uri_text(svg_, ink)}" width="32" height="32" alt="">')
        cells.append(f'<span class="ours">{img(name, 32, ink, h=32)}</span>')
        rows.append(f'<div class="era" style="background:{bg}">{"".join(cells)}</div>')
    return "".join(rows)


def terminal_page(g: str, t: str) -> tuple[str, list[str], list[str]]:
    allowed = "if" if t == "t1" else "iabf"
    cells = develop.banner_cells(OUT / f"{g}-{t}-wordmark-medium.svg", 76, 20, allowed)
    lines = develop.banner_text_lines()

    def row_html(row: list[tuple[str, str, str]]) -> str:
        out = []
        for ch, fg, bg in row:
            if ch == " ":
                out.append(" ")
                continue
            st = f"color:{develop.TERM_PALETTE[fg]}"
            if bg:
                st += f";background:{develop.TERM_PALETTE[bg]}"
            out.append(f'<span style="{st}">{ch}</span>')
        return "".join(out)

    rows = [row_html(r) for r in cells]
    plain = ["".join("█" if c[0] != " " and c[2] else c[0] for c in r).rstrip() for r in cells]
    ansi = ["".join(develop.ansi(c) for c in r).rstrip() for r in cells]
    rest = [lines[1], lines[2], "", *lines[4:]]
    page = (
        "<!doctype html><meta charset=utf-8><style>body{margin:0;background:#0D1117}"
        "pre{margin:0;padding:14px 18px;color:#E6EDF3;"
        "font:16.6667px/22px 'JetBrains Mono',monospace}.fail{color:#FF7A9C;font-weight:700}"
        "</style><pre>"
        + "\n".join(rows)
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
    return page, plain + rest, ansi + rest


def contrast_table() -> str:
    rows = []
    for label, cl, cd in (
        ("ink", INK_L, INK_D),
        ("buyer A", A, A),
        ("buyer B", B, B),
        ("failure", F, F),
    ):
        cells = []
        for c, bg in ((cl, BG_L), (cd, BG_D)):
            r = develop.ratio(c, bg)
            cells.append(
                f"<td><i style='background:{c}'></i>{c}</td><td>{r:.2f}:1</td>"
                f"<td>{badge('PASS' if r >= 3 else 'FAIL')}</td>"
                f"<td>{badge('PASS' if r >= 4.5 else 'FAIL')}</td>"
            )
        rows.append(f"<tr><td><b>{label}</b></td>{''.join(cells)}</tr>")
    head = (
        "<tr><th></th><th colspan=4>on #FFFFFF</th><th colspan=4>on #0D1117</th></tr>"
        "<tr><th></th>" + "<th>colour</th><th>ratio</th><th>graphics ≥ 3</th>"
        "<th>normal text ≥ 4.5</th>" * 2 + "</tr>"
    )
    return f"<table class=ct>{head}{''.join(rows)}</table>"


def metrics_table() -> str:
    m = json.loads((HERE / "data" / "glyph-metrics.json").read_text())
    rows = [
        ("Units per em", m["unitsPerEm"]),
        ("x-height", m["xHeight"]),
        ("Overshoot top / bottom", f"{m['overshoot']['top']} / {m['overshoot']['bottom']}"),
        ("Vertical stem (i, k)", f"{m['stem_vertical']['i']}, {m['stem_vertical']['k']}"),
        (
            "Horizontal strokes s (top, spine, bottom)",
            ", ".join(str(v) for v in m["stroke_horizontal"]["s"]),
        ),
        (
            "Horizontal strokes e (bottom, bar, top)",
            ", ".join(str(v) for v in m["stroke_horizontal"]["e"]),
        ),
        (
            "Stroke contrast (horizontal / vertical)",
            f"{min(m['stroke_horizontal']['s']) / m['stem_vertical']['i']:.2f}",
        ),
        ("Terminal cut angle", " / ".join(f"{a}°" for a in m["terminal_angle_deg"])),
        ("e advance, side bearings", f"{m['e']['advance']}, {m['e']['lsb']} / {m['e']['rsb']}"),
        ("s advance, side bearings", f"{m['s']['advance']}, {m['s']['lsb']} / {m['s']['rsb']}"),
        ("s position from the e origin", " · ".join(f"{k} {v}" for k, v in m["shifts"].items())),
    ]
    body = "".join(
        f"<tr><td>{html.escape(k)}</td><td><b>{html.escape(str(v))}</b></td></tr>" for k, v in rows
    )
    return (
        f"<table class=mt>{body}</table><p class=note>Measured from the font file "
        "(Atkinson Hyperlegible Next ExtraBold, font units). The glyphs are built from the "
        "real e and s outlines with boolean path operations, so weight, contrast, "
        "terminals and side bearings are the font's own; only the position of the s and "
        "the cuts are new.</p>"
    )


CSS = f"""
*{{box-sizing:border-box}} body{{margin:0;padding:24px;width:2100px;background:#E9EBEE;
color:{INK_L};font:12px/1.4 system-ui,sans-serif}}
h1{{margin:0;font-size:26px}} h2{{margin:20px 0 8px;font-size:19px}}
.lead{{margin:4px 0 10px;color:{MUTED_L};max-width:1700px;font-size:13px}}
.top{{display:grid;grid-template-columns:620px 1fr;gap:14px}}
.mt,.ct{{border-collapse:collapse;background:#fff;border-radius:10px;width:100%}}
.mt td,.ct td,.ct th{{padding:4px 10px;text-align:left}} .ct i{{display:inline-block;
width:10px;height:10px;border-radius:2px;margin-right:5px;vertical-align:-1px}}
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
.blind{{display:flex;gap:12px;align-items:center;background:#fff;border-radius:6px;padding:8px}}
.era{{display:flex;gap:10px;align-items:center;padding:8px;border-radius:6px}}
.ours{{outline:2px solid {F};outline-offset:3px;border-radius:2px}}
.shot{{width:100%;border-radius:6px;display:block}}
.foot{{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin-top:14px}}
.box{{background:#fff;border-radius:10px;padding:12px 16px;font-size:13px}}
.box h3{{margin:0 0 6px}} .box li{{margin:4px 0}}
"""

JS = """(async()=>{for(const c of document.querySelectorAll('canvas.z')){const i=new Image();
i.src=c.dataset.src;await i.decode();const x=c.getContext('2d');x.fillStyle=c.dataset.bg;
x.fillRect(0,0,c.width,c.height);x.drawImage(i,0,0,c.width,c.height);}
for(const i of document.images){try{await i.decode()}catch(e){}}await document.fonts.ready;
document.body.dataset.ready='1'})();"""


def column(g: str, t: str, refs: dict[str, str], term_png: pathlib.Path) -> dict[str, str]:
    big = f"{g}-{t}-glyph.svg"
    cells = {
        "Glyph": (
            f'<div class="pair"><div class="bx">{img(big, 140, INK_L, h=140)}</div>'
            f'<div class="bx dk">{img(big, 140, INK_D, h=140)}</div></div>'
        ),
        "Wordmark large / medium": (
            f'<div class="bx">{img(f"{g}-{t}-wordmark-large.svg", 290, INK_L)}</div>'
            f'<div class="bx">{img(f"{g}-{t}-wordmark-medium.svg", 200, INK_L)}</div>'
            f'<div class="bx dk">{img(f"{g}-{t}-wordmark-medium.svg", 200, INK_D)}</div>'
        ),
        "Hinted 16 and 32 px, 4×": (
            '<div class="zs">'
            + zoom(f"{g}-{t}-icon-16.svg", 16, INK_L, BG_L)
            + zoom(f"{g}-{t}-icon-32.svg", 32, INK_L, BG_L)
            + zoom(f"{g}-{t}-icon-16.svg", 16, INK_D, BG_D)
            + zoom(f"{g}-{t}-icon-32.svg", 32, INK_D, BG_D)
            + "</div>"
        ),
    }
    ev = {
        "1": readme(f"{g}-{t}-wordmark-medium.svg"),
        "2": (
            f'<div class="blind">{img(f"{g}-{t}-icon-16.svg", 16, INK_L, h=16)}'
            f'<div class="bx dk">{img(f"{g}-{t}-icon-16.svg", 16, INK_D, h=16)}</div></div>'
        ),
        "3": gh(f"{g}-{t}-icon-32.svg"),
        "4": (
            f'<div class="pair"><div class="bx">{img(f"{g}-mono-glyph.svg", 90, INK_L, h=90)}'
            f'</div><div class="bx dk">{img(f"{g}-mono-glyph.svg", 90, INK_D, h=90)}</div>'
            f'<div class="bx">{img(f"{g}-mono-icon-16.svg", 16, INK_L, h=16)}</div></div>'
            f'<div class="bx">{img(f"{g}-mono-wordmark.svg", 260, INK_L)}</div>'
            f'<div class="bx dk">{img(f"{g}-mono-wordmark.svg", 260, INK_D)}</div>'
        ),
        "5": f'<img class="shot" src="{term_png.as_uri()}">',
        "6": era(f"{g}-{t}-icon-32.svg", refs),
        "7": "",
    }
    for k, body in ev.items():
        v, note = VERDICTS[f"{g}-{t}"][k]
        cells[GATE_NAMES[k]] = f'<div>{badge(v)}</div>{body}<p class="note">{html.escape(note)}</p>'
    return cells


def build(refs: dict[str, str], terms: dict[str, pathlib.Path]) -> str:
    cols = {f"{g}-{t}": column(g, t, refs, terms[f"{g}-{t}"]) for g, t in COMBOS}
    head = "<div></div>" + "".join(
        f'<div class="colh">{NAMES[g]}<span>{NAMES[t]}</span></div>' for g, t in COMBOS
    )
    rows = []
    for key in cols["g1-t1"]:
        rows.append(
            f'<div class="rowh">{html.escape(key)}</div>'
            + "".join(f'<div class="c">{cols[f"{g}-{t}"][key]}</div>' for g, t in COMBOS)
        )
    passed = [k for k in cols if all(v == "PASS" for v, _ in VERDICTS.get(k, {}).values())]
    lead = (
        "Three smooth glyphs (built from the real Atkinson Hyperlegible Next ExtraBold "
        "outlines) × two colour treatments, through seven pass/fail gates. Renders are "
        "real: 16 and 32 px icons are hinted (key edges snapped to whole pixels, curves "
        "kept), greyscale by CSS filter, terminal in JetBrains Mono. Era-test references: "
        "simple-icons (CC0), reference only. Combinations that pass every gate: "
        + (", ".join(passed) or "none")
        + "."
    )
    foot = (
        '<div class="foot"><div class="box"><h3>Ranking (combinations that pass every gate)'
        "</h3><ol>" + "".join(f"<li>{html.escape(r)}</li>" for r in RANKING) + "</ol>"
        "<h3>Out</h3><ul>"
        + "".join(f"<li>{html.escape(r)}</li>" for r in OUT_LINES)
        + '</ul></div><div class="box"><h3>Originality check</h3><ul>'
        + "".join(f"<li>{html.escape(r)}</li>" for r in FINDINGS)
        + "</ul></div></div>"
    )
    return (
        f'<!doctype html><meta charset="utf-8"><style>{CSS}</style>'
        f"<h1>writeskew · glyph round</h1><p class=lead>{html.escape(lead)}</p>"
        f'<div class="top"><div><h2>Measured from the font</h2>{metrics_table()}</div>'
        f"<div><h2>Contrast (measured)</h2>{contrast_table()}<p class=note>Rule kept from "
        "design/brand.md: brand colours are for the mark and large type only; small text "
        f"is ink.</p></div></div><h2>Directions × treatments through the gates</h2>"
        f'<div class="grid">{head}{"".join(rows)}</div>{foot}<script>{JS}</script>'
    )


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--icons", required=True, help="folder with the simple-icons SVGs")
    a = ap.parse_args()
    refs = {slug: (pathlib.Path(a.icons) / f"{slug}.svg").read_text() for slug, _, _ in REFS}
    with tempfile.TemporaryDirectory() as tmp:
        t_ = pathlib.Path(tmp)
        terms = {}
        for g, t in COMBOS:
            page, plain, ansi = terminal_page(g, t)
            (OUT / f"{g}-{t}-banner.txt").write_text("\n".join(plain) + "\n", encoding="utf-8")
            (OUT / f"{g}-{t}-banner.ansi").write_text("\n".join(ansi) + "\n", encoding="utf-8")
            (t_ / f"term-{g}-{t}.html").write_text(page, encoding="utf-8")
            terms[f"{g}-{t}"] = t_ / f"term-{g}-{t}.png"
            develop.node("page", str(t_ / f"term-{g}-{t}.html"), str(terms[f"{g}-{t}"]), "900")
        (t_ / "sheet.html").write_text(build(refs, terms), encoding="utf-8")
        develop.node("page", str(t_ / "sheet.html"), str(OUT / "sheet.png"), "2100")
    print("wrote", OUT / "sheet.png")


if __name__ == "__main__":
    main()
