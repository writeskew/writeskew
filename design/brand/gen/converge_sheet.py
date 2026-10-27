"""Convergence round: run the tests on the three directions and build round-final/sheet.png.

Run converge.py marks first. Then:

    python design/brand/gen/converge_sheet.py \
        --next-regular atkinson-hyperlegible-next-latin-400-normal.woff \
        --github simple-icons/icons/github.svg --notion simple-icons/icons/notion.svg

The GitHub and Notion icons are the CC0 SVGs from the simple-icons npm package. They are
used only as references in the favicon test.
"""

from __future__ import annotations

import argparse
import base64
import html
import pathlib
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import converge
import develop

OUT = converge.OUT
INK_L, INK_D = develop.INK_LIGHT, develop.INK_DARK
BG_L, BG_D = develop.BG_LIGHT, develop.BG_DARK
MUTED_L, MUTED_D = develop.MUTED_LIGHT, develop.MUTED_DARK
A, B, F = develop.A, develop.B, develop.F
TAGLINE = develop.TAGLINE

DIRECTIONS = [
    (
        "d1",
        "D1 · System, no merge",
        "The #3 overprint wordmark leads. The fork, redrawn with the type's stroke logic, is "
        "the icon.",
    ),
    (
        "d2",
        "D2 · The impossible s",
        "The s of the wordmark is an impossible object: one stroke at the back, two at the "
        "front. The same s is the icon.",
    ),
    (
        "d3",
        "D3 · Pixel-first s",
        "The same s, drawn on a 16 × 16 grid first and then scaled up: the control.",
    ),
]
# Which icon file each test uses. D1 and D3 have a hand-drawn 16 px version.
FAVICON = {"d1": "d1-icon-16.svg", "d2": "d2-icon-16.svg", "d3": "d3-icon-16.svg"}
AVATAR = {"d1": "d1-icon.svg", "d2": "d2-icon-16.svg", "d3": "d3-icon-16.svg"}
PIXEL = {"d1": True, "d2": False, "d3": True}  # draw with hard pixels in the browser
USES = {
    "d1": [("ink", None), ("A", A), ("B", B), ("failure", F)],
    "d2": [("ink", None), ("A", A), ("B", B)],
    "d3": [("ink", None), ("A", A), ("B", B)],
}
BANNER_COLOURS = {"d1": "iabf", "d2": "iab", "d3": "iab"}

# Honest reading of each test, written after looking at the renders in this sheet.
VERDICTS: dict[str, dict[str, str]] = {}


def text(name: str) -> str:
    return (OUT / name).read_text(encoding="utf-8")


def uri(svg_text: str, ink: str) -> str:
    raw = svg_text.replace("currentColor", ink).encode()
    return "data:image/svg+xml;base64," + base64.b64encode(raw).decode()


def img(name: str, w: float, h: float, ink: str, pixel: bool = False, extra: str = "") -> str:
    style = "image-rendering:pixelated;" if pixel else ""
    return (
        f'<img src="{uri(text(name), ink)}" width="{w:.0f}" height="{h:.0f}" '
        f'style="{style}display:block" {extra} alt="">'
    )


def ratio_box(name: str) -> tuple[float, float]:
    return develop.viewbox(text(name))


# --- tests ---------------------------------------------------------------------------------


def tab_strip(d: str, dark: bool, refs: dict[str, str]) -> str:
    ink = INK_D if dark else INK_L
    bar, tab, act = ("#202124", "#35363A", "#0D1117") if dark else ("#DEE1E6", "#E8EAED", "#FFFFFF")

    def fav(svg_text: str, pixel: bool = False) -> str:
        style = "image-rendering:pixelated;" if pixel else ""
        return (
            f'<img src="{uri(svg_text, ink)}" width="16" height="16" '
            f'style="{style}flex:none" alt="">'
        )

    tabs = [
        (fav(refs["github"]), "writeskew/writeskew · GitHub", tab),
        (fav(refs["notion"]), "Sprint 3 board", tab),
        (fav(text(FAVICON[d]), PIXEL[d]), "writeskew · Find the race…", act),
    ]
    cells = "".join(
        f'<div class="tab" style="background:{bg};color:{ink}">{icon}<span>{html.escape(t)}'
        f"</span></div>"
        for icon, t, bg in tabs
    )
    return f'<div class="tabs" style="background:{bar}">{cells}</div>'


def zoom(d: str) -> str:
    out = []
    for ink, bg in ((INK_L, BG_L), (INK_D, BG_D)):
        out.append(
            f'<canvas class="z" width="16" height="16" data-src="{uri(text(FAVICON[d]), ink)}"'
            f' data-bg="{bg}"></canvas>'
        )
    return "".join(out)


def avatar(d: str, size: int, shape: str) -> str:
    name = AVATAR[d]
    pix = d == "d3"
    inner = 32 if pix else round(size * 0.72)
    radius = "50%" if shape == "circle" else "6px"
    return (
        f'<div class="av" style="width:{size}px;height:{size}px;border-radius:{radius}">'
        f"{img(name, inner, inner, INK_L, pix)}</div>"
    )


def org_header(d: str, dark: bool) -> str:
    ink, bg, mut = (INK_D, BG_D, MUTED_D) if dark else (INK_L, BG_L, MUTED_L)
    return (
        f'<div class="gh" style="background:{bg};color:{ink}">{avatar(d, 40, "square")}'
        f'<div><b>writeskew</b><div style="color:{mut}">{html.escape(TAGLINE)}</div></div>'
        "</div>"
    )


def pr_row(d: str, dark: bool) -> str:
    ink, bg, mut, line = (
        (INK_D, BG_D, MUTED_D, "#30363D") if dark else (INK_L, BG_L, MUTED_L, "#D0D7DE")
    )
    return (
        f'<div class="gh" style="background:{bg};color:{ink}">{avatar(d, 40, "circle")}'
        f'<div class="bubble" style="border-color:{line}"><div style="color:{mut}">'
        f"<b style='color:{ink}'>writeskew</b> bot commented 2 minutes ago</div>"
        "<code>FAIL WS-001 POST /checkout · 1 copy in stock, 18 orders</code></div></div>"
    )


def readme(d: str, dark: bool) -> str:
    ink, bg, mut, line = (
        (INK_D, BG_D, MUTED_D, "#30363D") if dark else (INK_L, BG_L, MUTED_L, "#D0D7DE")
    )
    w, h = ratio_box(f"{d}-wordmark.svg")
    return (
        f'<div class="rd" style="background:{bg};color:{ink};border-color:{line}">'
        f'<div class="rdh" style="border-color:{line};color:{mut}">README.md</div>'
        f'<div class="rdb">{img(f"{d}-wordmark.svg", 120, 120 * h / w, ink)}'
        f"<p>Your tests send one request at a time. writeskew sends them together and "
        f"shows what breaks.</p></div></div>"
    )


def contrast(d: str) -> str:
    rows = []
    for label, val in USES[d]:
        cl, cd = (INK_L, INK_D) if val is None else (val, val)
        rl, rd = develop.ratio(cl, BG_L), develop.ratio(cd, BG_D)
        rows.append(
            f"<tr><td>{label}</td><td><i style='background:{cl}'></i>{cl}</td>"
            f"<td>{rl:.2f}:1</td><td><i style='background:{cd}'></i>{cd}</td>"
            f"<td>{rd:.2f}:1</td></tr>"
        )
    return (
        "<table><tr><th></th><th>on #FFFFFF</th><th></th><th>on #0D1117</th><th></th></tr>"
        + "".join(rows)
        + "</table>"
    )


def terminal_page(d: str) -> str:
    cells = develop.banner_cells(OUT / f"{d}-wordmark.svg", 76, 20, BANNER_COLOURS[d])
    rows = []
    for row in cells:
        spans = []
        for ch, fg, bg in row:
            if ch == " ":
                spans.append(" ")
                continue
            st = f"color:{develop.TERM_PALETTE[fg]}"
            if bg:
                st += f";background:{develop.TERM_PALETTE[bg]}"
            spans.append(f'<span style="{st}">{ch}</span>')
        rows.append("".join(spans))
    lines = develop.banner_text_lines()
    body = "\n".join(
        [
            *rows,
            f"<b>{lines[1]}</b>",
            html.escape(lines[2]),
            "",
            *(html.escape(x).replace("FAIL", '<span class="fail">FAIL</span>') for x in lines[4:]),
        ]
    )
    plain = ["".join("█" if c[0] != " " and c[2] else c[0] for c in r).rstrip() for r in cells]
    colour = ["".join(develop.ansi(c) for c in r).rstrip() for r in cells]
    rest = [lines[1], lines[2], "", *lines[4:]]
    (OUT / f"{d}-banner.txt").write_text("\n".join(plain + rest) + "\n", encoding="utf-8")
    (OUT / f"{d}-banner.ansi").write_text("\n".join(colour + rest) + "\n", encoding="utf-8")
    return (
        "<!doctype html><meta charset=utf-8><style>body{margin:0;background:#0D1117}"
        ".bar{display:flex;gap:6px;align-items:center;padding:8px 12px;background:#1B2029;"
        "color:#8A939E;font:11px system-ui}.bar i{width:10px;height:10px;border-radius:50%;"
        "background:#3A414C}pre{margin:0;padding:14px 18px;color:#E6EDF3;"
        "font:16.6667px/22px 'JetBrains Mono',monospace}.p{color:#8A939E}"
        ".fail{color:#FF7A9C;font-weight:700}</style>"
        f"<div class=bar><i></i><i></i><i></i><span>Terminal · JetBrains Mono · "
        f"{d}-banner.ansi</span></div><pre><span class=p>$ writeskew scan .</span>\n{body}"
        "</pre><script>document.fonts.ready.then(()=>document.body.dataset.ready='1')"
        "</script>"
    )


def social_page(d: str, font_css: str) -> str:
    w, h = ratio_box(f"{d}-wordmark.svg")
    lw = 860
    return (
        f"<!doctype html><meta charset=utf-8><style>{font_css}body{{margin:0;width:1280px;"
        f"height:640px;background:{BG_L};display:grid;place-items:center;"
        f"font-family:'AHN',sans-serif;color:{INK_L}}}.c{{display:flex;flex-direction:column;"
        "align-items:center;gap:36px}p{margin:0;font-size:44px}</style>"
        f'<div class="c">{img(f"{d}-wordmark.svg", lw, lw * h / w, INK_L)}'
        f"<p>{html.escape(TAGLINE)}</p></div>"
        "<script>document.fonts.ready.then(()=>document.body.dataset.ready='1')</script>"
    )


# --- sheet ---------------------------------------------------------------------------------


def cell(
    d: str,
    refs: dict[str, str],
    term_png: pathlib.Path,
    social_png: pathlib.Path,
) -> dict[str, str]:
    pix = d == "d3"
    iw = 250
    icon = (
        f'<div class="pair"><div class="bx">{img(f"{d}-icon.svg", iw, iw, INK_L, pix)}</div>'
        f'<div class="bx dk">{img(f"{d}-icon.svg", iw, iw, INK_D, pix)}</div></div>'
    )
    fav = (
        f"{tab_strip(d, False, refs)}{tab_strip(d, True, refs)}"
        f'<div class="zs">{zoom(d)}<span>16 px zoomed 4×, hard pixels, light and dark'
        f"</span></div>"
    )
    av = f"{org_header(d, False)}{org_header(d, True)}{pr_row(d, False)}{pr_row(d, True)}"
    rd = f"{readme(d, False)}{readme(d, True)}"
    ww, wh = ratio_box(f"{d}-wordmark.svg")
    mono = (
        f'<div class="bx wide">{img(f"{d}-wordmark-mono.svg", 500, 500 * wh / ww, INK_L)}</div>'
        f'<div class="bx wide dk">{img(f"{d}-wordmark-mono.svg", 500, 500 * wh / ww, INK_D)}'
        f'</div><div class="pair"><div class="bx sm">'
        f'{img(f"{d}-icon-mono.svg", 96, 96, INK_L, pix)}</div><div class="bx sm dk">'
        f'{img(f"{d}-icon-mono.svg", 96, 96, INK_D, pix)}</div><div class="bx sm">'
        f'{img(f"{d}-icon-16-mono.svg", 32, 32, INK_L, PIXEL[d])}</div><div class="bx sm dk">'
        f"{img(f'{d}-icon-16-mono.svg', 32, 32, INK_D, PIXEL[d])}</div></div>"
    )
    colour = (
        f'<div class="bx wide">{img(f"{d}-wordmark.svg", 500, 500 * wh / ww, INK_L)}</div>'
        f'<div class="bx wide dk">{img(f"{d}-wordmark.svg", 500, 500 * wh / ww, INK_D)}</div>'
    )
    files = " · ".join(
        f"{p.name} {p.stat().st_size / 1024:.1f} KB" for p in sorted(OUT.glob(f"{d}-*.svg"))
    )
    return {
        "Icon, big": icon,
        "Favicon 16 px": fav,
        "Avatar 40 px": av,
        "README at 120 px": rd + f'<p class="v">{VERDICTS.get(d, {}).get("readme", "")}</p>',
        "Wordmark": colour,
        "One colour": mono,
        "CLI banner": f'<img class="shot" src="{term_png.as_uri()}" width="540">',
        "Social 1280 × 640": (
            f'<img class="shot" src="{social_png.as_uri()}" width="540" '
            f'height="270"><p class="v">{social_png.name} '
            f"{social_png.stat().st_size / 1024:.0f} KB</p>"
        ),
        "Contrast (measured)": contrast(d) + f'<p class="v">{html.escape(files)}</p>',
    }


CSS = f"""
*{{box-sizing:border-box}} body{{margin:0;padding:26px;width:1960px;background:#E9EBEE;
color:{INK_L};font:13px/1.4 system-ui,sans-serif}}
h1{{margin:0;font-size:26px}} .lead{{margin:4px 0 16px;color:{MUTED_L};max-width:1600px}}
.grid{{display:grid;grid-template-columns:150px repeat(3,560px);gap:12px 16px}}
.rowh{{font-weight:700;font-size:14px;padding-top:6px}}
.colh{{background:#fff;border-radius:10px;padding:12px}} .colh b{{font-size:18px}}
.c{{background:#F6F7F9;border-radius:10px;padding:10px;display:flex;flex-direction:column;gap:8px}}
.pair{{display:flex;gap:10px}} .bx{{background:{BG_L};border-radius:8px;display:grid;
place-items:center;padding:6px}} .bx.dk{{background:{BG_D}}} .bx.wide{{padding:14px}}
.bx.sm{{width:120px;height:110px}}
.tabs{{display:flex;gap:2px;padding:6px 6px 0;border-radius:8px 8px 0 0}}
.tab{{display:flex;gap:8px;align-items:center;padding:8px 10px;border-radius:8px 8px 0 0;
width:180px;font:12px system-ui}} .tab span{{white-space:nowrap;overflow:hidden;
text-overflow:ellipsis}}
.zs{{display:flex;gap:10px;align-items:center;color:{MUTED_L}}}
canvas.z{{width:64px;height:64px;image-rendering:pixelated;outline:1px dashed #9AA1A9}}
.gh{{display:flex;gap:12px;align-items:center;padding:10px 12px;border-radius:8px;
font:13px system-ui}}
.av{{background:#fff;display:grid;place-items:center;flex:none;
box-shadow:0 0 0 1px rgba(127,127,127,.35);overflow:hidden}}
.bubble{{border:1px solid;border-radius:6px;padding:6px 10px;flex:1}}
.bubble code{{font:12px 'JetBrains Mono',monospace}}
.rd{{border:1px solid;border-radius:8px;overflow:hidden}} .rdh{{padding:6px 12px;
border-bottom:1px solid;font:12px system-ui}} .rdb{{padding:14px 16px}}
.rdb p{{margin:8px 0 0;font:14px system-ui}}
.v{{margin:0;color:{MUTED_L};font-size:12px}} .shot{{border-radius:8px;display:block}}
table{{border-collapse:collapse;background:#fff;border-radius:8px;font-size:12px}}
td,th{{padding:3px 8px;text-align:left}} td i{{display:inline-block;width:10px;height:10px;
border-radius:2px;margin-right:5px;vertical-align:-1px}}
.foot{{margin-top:18px;display:grid;grid-template-columns:1fr 1fr;gap:16px}}
.box{{background:#fff;border-radius:10px;padding:14px 18px}}
.box h2{{margin:0 0 8px;font-size:17px}}
.box li{{margin:4px 0}}
"""

JS = """(async()=>{for(const c of document.querySelectorAll('canvas.z')){const i=new Image();
i.src=c.dataset.src;await i.decode();const x=c.getContext('2d');x.fillStyle=c.dataset.bg;
x.fillRect(0,0,16,16);x.drawImage(i,0,0,16,16);}for(const i of document.images){
try{await i.decode()}catch(e){}}await document.fonts.ready;document.body.dataset.ready='1'})();"""


def sheet(cells: dict[str, dict[str, str]], ranking: list[str], findings: list[str]) -> str:
    head = "<div></div>" + "".join(
        f'<div class="colh"><b>{html.escape(t)}</b><div>{html.escape(desc)}</div></div>'
        for _, t, desc in DIRECTIONS
    )
    rows = []
    for test in cells["d1"]:
        rows.append(
            f'<div class="rowh">{html.escape(test)}</div>'
            + "".join(f'<div class="c">{cells[d][test]}</div>' for d, _, _ in DIRECTIONS)
        )
    foot = (
        '<div class="foot"><div class="box"><h2>Ranking</h2><ol>'
        + "".join(f"<li>{html.escape(r)}</li>" for r in ranking)
        + '</ol></div><div class="box"><h2>Originality check</h2><ul>'
        + "".join(f"<li>{html.escape(f_)}</li>" for f_ in findings)
        + "</ul></div></div>"
    )
    lead = (
        "Three directions, the same tests, side by side. Every render is real: the tab "
        "favicons are 16 CSS px at 1×, the README wordmark is 120 px wide, the terminal is "
        "JetBrains Mono, and contrast is computed from the hex values. GitHub and Notion "
        "icons: simple-icons (CC0), used as references only."
    )
    return (
        f'<!doctype html><meta charset="utf-8"><style>{CSS}</style>'
        f"<h1>writeskew · convergence round</h1><p class=lead>{html.escape(lead)}</p>"
        f'<div class="grid">{head}{"".join(rows)}</div>{foot}<script>{JS}</script>'
    )


RANKING = [
    "D3 · Pixel-first s: the only direction that passes every small test (sharp at 16 px, "
    "readable at 120 px, clean avatar), so the small version should lead; the risk is that "
    "the stepped s looks like a glitch inside the smooth wordmark at large sizes, and a "
    "forked s sits near Impossible Foods' fork S.",
    "D1 · System, no merge: the most distinctive wordmark and CLI banner at large sizes, but "
    "it fails the two small tests: at 120 px the e vanishes into the colour knot "
    "(writ●kew), and at 16 px the fork reads as an E or a euro sign.",
    "D2 · The impossible s: one shape for name and icon, as asked, but the impossible read "
    "needs about 200 px, the fold line looks like an inline stripe, and at 16 px it is a "
    "plain blurred s, so it pays the cost of the idea without showing it.",
]

FINDINGS = [
    "Impossible Foods (2024): the S of IMPOSSIBLE becomes a three-prong meat fork. Closest "
    "match for D2 and D3 (an 'impossible' s that forks). Changed: two parallel prongs, "
    "round end faces, a block end at the back, the split inside the spine; no tines.",
    "Blivet as a logo: Industrial Camera used it on letterheads from 1952 (Analog, 1964); a "
    "1964 California Technical Industries ad. No current product found.",
    "Penrose-triangle marks: Palace 'Tri-Ferg', Society of Actuaries (2015). Not a blivet, "
    "not an s.",
    "Impossible-object S: two portfolio pieces (a Behance star mark, an 'SDCD' hexagon). Not "
    "products; neither splits into prongs.",
    "Tuning forks: Yamaha (three crossed forks in a circle). D1's fork is horizontal, open "
    "at one end, with no circle; still the nearest shape for D1.",
]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--next-regular", required=True)
    ap.add_argument("--github", required=True)
    ap.add_argument("--notion", required=True)
    a = ap.parse_args()
    refs = {
        "github": pathlib.Path(a.github).read_text(),
        "notion": pathlib.Path(a.notion).read_text(),
    }
    for k in refs:  # simple-icons have no fill: make them follow the text colour
        refs[k] = refs[k].replace("<svg ", '<svg fill="currentColor" ', 1)
    font_css = (
        f"@font-face{{font-family:'AHN';"
        f"src:url('{pathlib.Path(a.next_regular).resolve().as_uri()}')}}"
    )
    VERDICTS.update(
        {
            "d1": {
                "readme": "Fails: at 120 px the e and s become a colour knot. A reader sees "
                "writ●kew and has to work out the missing e."
            },
            "d2": {
                "readme": "Reads as writeskew at a glance. The s looks a little lighter than "
                "its neighbours (fold and gap); the impossible idea is invisible."
            },
            "d3": {
                "readme": "Reads as writeskew at a glance. The pixel s is slightly stepped "
                "and its coloured foot shows as a short line."
            },
        }
    )
    with tempfile.TemporaryDirectory() as tmp:
        t = pathlib.Path(tmp)
        cells = {}
        for d, _, _ in DIRECTIONS:
            page = t / f"term-{d}.html"
            page.write_text(terminal_page(d), encoding="utf-8")
            term_png = t / f"term-{d}.png"
            develop.node("page", str(page), str(term_png), "820")
            social = t / f"social-{d}.html"
            social.write_text(social_page(d, font_css), encoding="utf-8")
            social_png = OUT / f"{d}-social.png"
            develop.node("page", str(social), str(social_png), "1280", "640")
            cells[d] = cell(d, refs, term_png, social_png)
        out = t / "sheet.html"
        out.write_text(sheet(cells, RANKING, FINDINGS), encoding="utf-8")
        develop.node("page", str(out), str(OUT / "sheet.png"), "1960")
    print("wrote", OUT / "sheet.png")


if __name__ == "__main__":
    main()
