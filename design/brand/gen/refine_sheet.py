"""D1 refinement round: run the six gates and build concepts/round-d1/sheet.png.

Run refine.py marks first. Then:

    python design/brand/gen/refine_sheet.py
"""

from __future__ import annotations

import base64
import html
import pathlib
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import develop
import refine

OUT = refine.OUT
INK_L, INK_D = develop.INK_LIGHT, develop.INK_DARK
BG_L, BG_D = develop.BG_LIGHT, develop.BG_DARK
MUTED_L, MUTED_D = develop.MUTED_LIGHT, develop.MUTED_DARK
A, B, F = refine.A, refine.B, refine.F
TAGLINE = develop.TAGLINE

ICONS = {
    "i1": {
        "title": "I1 · Fork, pixel-first",
        "small": f"{refine.I1}-icon-16.svg",
        "small_mono": f"{refine.I1}-icon-16-mono.svg",
        "big": "i1-icon.svg",
        "big_mono": "i1-icon-mono.svg",
        "colours": "iab",
    },
    "i2": {
        "title": "I2 · The collision cell",
        "small": "i2-icon-16.svg",
        "small_mono": "i2-icon-16-mono.svg",
        "big": "i2-icon.svg",
        "big_mono": "i2-icon-mono.svg",
        "colours": "iabf",
    },
}

# Written after looking at the renders in this sheet. (verdict, evidence note)
GATES: dict[str, dict[str, tuple[str, str]]] = {
    "i1": {
        "1": (
            "PASS",
            "First read: a paintbrush or a pen with a blue and an amber blob. Not a "
            "letter or symbol, but not a fork either. (Dropped before the gate: "
            "i1a read as C, i1b read as <.)",
        ),
        "2": ("PASS", "Clear diagonal silhouette at 40 px, light and dark."),
        "3": (
            "PASS",
            "Shared wordmark: reads as writeskew in greyscale at 120 px. The e "
            "and s are mid-grey, lighter than the rest, but whole.",
        ),
        "4": (
            "FAIL",
            "In one colour the hollow end faces turn the 16 px icon into scissors "
            "(two rings and a blade). With solid end faces it read as a mitten.",
        ),
        "5": ("PASS", "Banner reads as writeskew; the icon prints as a diagonal block."),
        "6": (
            "PASS",
            "Not close to Yamaha (three forks in a circle) or Impossible Foods (a "
            "tined S). No diagonal two-prong mark found.",
        ),
    },
    "i2": {
        "1": (
            "PASS",
            "First read: es, a blue e and an amber s that overlap. The letters are "
            "the intended ones.",
        ),
        "2": ("PASS", "Clear at 40 px in the org header and the PR row, light and dark."),
        "3": (
            "PASS",
            "Shared wordmark: reads as writeskew in greyscale at 120 px. The e "
            "and s are mid-grey, lighter than the rest, but whole.",
        ),
        "4": (
            "PASS",
            "One colour: the s wins and cuts a gap into the e. Reads as es at "
            "16 px; at 512 px the cut e is close to an E.",
        ),
        "5": (
            "PASS",
            "Banner reads as writeskew; the icon prints exactly, 16 columns by 8 "
            "rows, because it was drawn for half-blocks.",
        ),
        "6": (
            "PASS",
            "No brand with an overlapping es found, only stock monogram templates. "
            "No fork, so not close to Impossible Foods or Yamaha.",
        ),
    },
}

RANKING = [
    "I2 · The collision cell: the only direction that passes all six gates, and it fixes "
    "failure 3 because the icon is literally the e and s from the name; the risk is that a "
    "two-letter icon reads as plain 'es' to people who have not seen the wordmark.",
]
OUT_OF_RANKING = [
    "I1 · Fork, pixel-first: out (gate 4). In colour it no longer reads as E, but in one "
    "colour it reads as scissors, and it still tells a second story next to the wordmark.",
    "I3 · Skipped: I have no idea I believe in. The one I considered (the prongs as the e's "
    "crossbar and the s's spine) gives two parallel bars, which is the lanes-on-a-time-axis "
    "territory killed in the wild round.",
]
FINDINGS = [
    "Overlapping 'es' monogram: no brand found; only stock and for-sale templates (Adobe "
    "Stock, Scalebranding).",
    "Pixel 'es' in blue and orange: none found.",
    "Yamaha: three crossed tuning forks in a circle (2025: flat 2D version). Not close to "
    "I2; I1 shares only the idea of a two-prong fork.",
    "Impossible Foods (2024): the S of IMPOSSIBLE is a three-prong meat fork. I2 has no fork; "
    "I1 is not an S and has round ends, no tines.",
    "Blivet marks: only Industrial Camera's 1952 letterhead and a 1964 ad (found last round).",
]


def text(name: str) -> str:
    return (OUT / name).read_text(encoding="utf-8")


def uri(name: str, ink: str) -> str:
    raw = text(name).replace("currentColor", ink).encode()
    return "data:image/svg+xml;base64," + base64.b64encode(raw).decode()


def img(name: str, w: float, h: float, ink: str, pixel: bool = False, style: str = "") -> str:
    st = ("image-rendering:pixelated;" if pixel else "") + "display:block;" + style
    return f'<img src="{uri(name, ink)}" width="{w:.0f}" height="{h:.0f}" style="{st}" alt="">'


def wm_h(name: str, w: float) -> float:
    vw, vh = develop.viewbox(text(name))
    return w * vh / vw


def badge(v: str) -> str:
    return f'<span class="b {v.lower()}">{v}</span>'


def zoom(name: str, ink: str, bg: str) -> str:
    return (
        f'<canvas class="z" width="16" height="16" data-src="{uri(name, ink)}" '
        f'data-bg="{bg}"></canvas>'
    )


def avatar(name: str, size: int, round_: bool) -> str:
    r = "50%" if round_ else "6px"
    return (
        f'<div class="av" style="width:{size}px;height:{size}px;border-radius:{r}">'
        f"{img(name, 32, 32, INK_L, True)}</div>"
    )


def gh_rows(icon: dict) -> str:
    out = []
    for dark in (False, True):
        ink, bg, mut, line = (
            (INK_D, BG_D, MUTED_D, "#30363D") if dark else (INK_L, BG_L, MUTED_L, "#D0D7DE")
        )
        out.append(
            f'<div class="gh" style="background:{bg};color:{ink}">'
            f"{avatar(icon['small'], 40, False)}<div><b>writeskew</b>"
            f'<div style="color:{mut}">{html.escape(TAGLINE)}</div></div></div>'
        )
        out.append(
            f'<div class="gh" style="background:{bg};color:{ink}">'
            f'{avatar(icon["small"], 40, True)}<div class="bubble" '
            f'style="border-color:{line}"><div style="color:{mut}"><b style="color:{ink}">'
            "writeskew</b> bot commented 2 minutes ago</div><code>FAIL WS-001 POST "
            "/checkout · 1 copy in stock, 18 orders</code></div></div>"
        )
    return "".join(out)


def readme(icon: dict) -> str:
    out = []
    for dark in (False, True):
        ink, bg, mut, line = (
            (INK_D, BG_D, MUTED_D, "#30363D") if dark else (INK_L, BG_L, MUTED_L, "#D0D7DE")
        )
        out.append(
            f'<div class="rd" style="background:{bg};color:{ink};border-color:{line};'
            f'filter:grayscale(1)"><div class="rdh" style="border-color:{line};color:{mut}">'
            f'README.md · greyscale</div><div class="rdb"><div class="lk">'
            f"{img(icon['small'], 20, 20, ink, True)}"
            f"{img('wordmark-medium.svg', 120, wm_h('wordmark-medium.svg', 120), ink)}</div>"
            "<p>Your tests send one request at a time. writeskew sends them together and "
            "shows what breaks.</p></div></div>"
        )
    return "".join(out)


def one_colour(icon: dict) -> str:
    cells = []
    for ink, bg, cls in ((INK_L, BG_L, ""), (INK_D, BG_D, "dk")):
        cells.append(
            f'<div class="mono {cls}"><div class="row">'
            f"{img(icon['small_mono'], 16, 16, ink, True)}{zoom(icon['small_mono'], ink, bg)}"
            f"{img(icon['big_mono'], 110, 110, ink, icon is ICONS['i2'])}</div>"
            f"{img('wordmark-mono.svg', 240, wm_h('wordmark-mono.svg', 240), ink)}</div>"
        )
    return "".join(cells)


def terminal(key: str, icon: dict) -> tuple[str, list[str], list[str]]:
    wm = develop.banner_cells(OUT / "wordmark-medium.svg", 76, 20, "iabf")
    ic = develop.banner_cells(OUT / icon["small"], 16, 16, icon["colours"])
    lines = develop.banner_text_lines()

    def html_row(row: list[tuple[str, str, str]]) -> str:
        spans = []
        for ch, fg, bg in row:
            if ch == " ":
                spans.append(" ")
                continue
            st = f"color:{develop.TERM_PALETTE[fg]}"
            if bg:
                st += f";background:{develop.TERM_PALETTE[bg]}"
            spans.append(f'<span style="{st}">{ch}</span>')
        return "".join(spans)

    def plain_row(row: list[tuple[str, str, str]]) -> str:
        return "".join("█" if c[0] != " " and c[2] else c[0] for c in row).rstrip()

    def ansi_row(row: list[tuple[str, str, str]]) -> str:
        return "".join(develop.ansi(c) for c in row).rstrip()

    side = [
        "",
        f"<b>{lines[1]}</b>",
        html.escape(lines[2]),
        "",
        *[html.escape(x).replace("FAIL", '<span class="fail">FAIL</span>') for x in lines[4:]],
    ]
    side_plain = ["", lines[1], lines[2], "", *lines[4:]]
    width = max(len(r) for r in ic)
    rows_h = [html_row(r) for r in wm] + [""]
    rows_p = [plain_row(r) for r in wm] + [""]
    rows_a = [ansi_row(r) for r in wm] + [""]
    for i in range(max(len(ic), len(side))):
        r = ic[i] if i < len(ic) else []
        r = r + [(" ", "", "")] * (width - len(r))
        rows_h.append(html_row(r) + "  " + (side[i] if i < len(side) else ""))
        rows_p.append(
            (
                plain_row(r).ljust(width) + "  " + (side_plain[i] if i < len(side_plain) else "")
            ).rstrip()
        )
        rows_a.append(
            (
                ansi_row(r)
                + " " * (width - len(plain_row(r)))
                + "  "
                + (side_plain[i] if i < len(side_plain) else "")
            ).rstrip()
        )
    page = (
        "<!doctype html><meta charset=utf-8><style>body{margin:0;background:#0D1117}"
        ".bar{display:flex;gap:6px;align-items:center;padding:8px 12px;background:#1B2029;"
        "color:#8A939E;font:11px system-ui}.bar i{width:10px;height:10px;border-radius:50%;"
        "background:#3A414C}pre{margin:0;padding:14px 18px;color:#E6EDF3;"
        "font:16.6667px/22px 'JetBrains Mono',monospace}.p{color:#8A939E}"
        ".fail{color:#FF7A9C;font-weight:700}</style>"
        f"<div class=bar><i></i><i></i><i></i><span>Terminal · JetBrains Mono · "
        f"{key}-banner.ansi</span></div><pre><span class=p>$ writeskew scan .</span>\n"
        + "\n".join(rows_h)
        + "</pre><script>document.fonts.ready.then(()=>document.body.dataset.ready='1')"
        "</script>"
    )
    return page, rows_p, rows_a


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
        "<tr><th></th>" + "<th>colour</th><th>ratio</th><th>graphics, large text ≥ 3</th>"
        "<th>normal text ≥ 4.5</th>" * 2 + "</tr>"
    )
    return f"<table class=ct>{head}{''.join(rows)}</table>"


CSS = f"""
*{{box-sizing:border-box}} body{{margin:0;padding:26px;width:1700px;background:#E9EBEE;
color:{INK_L};font:13px/1.4 system-ui,sans-serif}}
h1{{margin:0;font-size:26px}} h2{{margin:22px 0 10px;font-size:20px}}
.lead{{margin:4px 0 12px;color:{MUTED_L};max-width:1500px}}
.wm{{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}}
.card{{background:#fff;border-radius:10px;padding:14px}} .card h3{{margin:0 0 8px;font-size:15px}}
.card.dk{{background:{BG_D};color:{INK_D}}}
.grey{{display:flex;gap:12px}} .gcell{{background:#fff;border-radius:10px;padding:14px;flex:1}}
.grid{{display:grid;grid-template-columns:170px 1fr 1fr 360px;gap:10px 14px}}
.rowh{{font-weight:700;font-size:14px;padding-top:4px}}
.colh{{background:#fff;border-radius:10px;padding:10px 12px;font-size:17px;font-weight:700}}
.c{{background:#F6F7F9;border-radius:10px;padding:10px;display:flex;flex-direction:column;gap:8px}}
.skip{{background:#fff;border-radius:10px;padding:14px;grid-row:span 7;color:{MUTED_L}}}
.b{{display:inline-block;font-weight:800;font-size:12px;padding:2px 8px;border-radius:4px}}
.b.pass{{background:#DCF5E5;color:#14532D}} .b.fail{{background:#FBDCE5;color:#8A1538}}
.note{{margin:0;font-size:12px}}
.row{{display:flex;gap:12px;align-items:center}}
canvas.z{{width:64px;height:64px;image-rendering:pixelated;outline:1px dashed #9AA1A9}}
.blind{{display:flex;gap:18px;align-items:center;background:#fff;border-radius:8px;padding:12px}}
.gh{{display:flex;gap:12px;align-items:center;padding:8px 12px;border-radius:8px}}
.av{{background:#fff;display:grid;place-items:center;flex:none;overflow:hidden;
box-shadow:0 0 0 1px rgba(127,127,127,.35)}}
.bubble{{border:1px solid;border-radius:6px;padding:5px 10px;flex:1}}
.bubble code{{font:12px 'JetBrains Mono',monospace}}
.rd{{border:1px solid;border-radius:8px;overflow:hidden}} .rdh{{padding:5px 12px;
border-bottom:1px solid;font-size:12px}} .rdb{{padding:12px 16px}} .rdb p{{margin:8px 0 0}}
.lk{{display:flex;gap:6px;align-items:center}}
.mono{{background:#fff;border-radius:8px;padding:12px;display:flex;flex-direction:column;gap:10px}}
.mono.dk{{background:{BG_D}}}
.shot{{border-radius:8px;display:block;width:100%}}
.ct{{border-collapse:collapse;background:#fff;border-radius:10px;font-size:12px;width:100%}}
.ct td,.ct th{{padding:5px 8px;text-align:left}} .ct i{{display:inline-block;width:10px;
height:10px;border-radius:2px;margin-right:5px;vertical-align:-1px}}
.foot{{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin-top:14px}}
.box{{background:#fff;border-radius:10px;padding:14px 18px}} .box h3{{margin:0 0 6px}}
.box li{{margin:4px 0}}
"""

JS = """(async()=>{for(const c of document.querySelectorAll('canvas.z')){const i=new Image();
i.src=c.dataset.src;await i.decode();const x=c.getContext('2d');x.fillStyle=c.dataset.bg;
x.fillRect(0,0,16,16);x.drawImage(i,0,0,16,16);}for(const i of document.images){
try{await i.decode()}catch(e){}}await document.fonts.ready;document.body.dataset.ready='1'})();"""


def wordmark_section() -> str:
    big = img("wordmark-large.svg", 470, wm_h("wordmark-large.svg", 470), INK_L)
    med = img("wordmark-medium.svg", 300, wm_h("wordmark-medium.svg", 300), INK_L)
    med120 = img("wordmark-medium.svg", 120, wm_h("wordmark-medium.svg", 120), INK_L)
    mono_l = img("wordmark-mono.svg", 300, wm_h("wordmark-mono.svg", 300), INK_L)
    mono_d = img("wordmark-mono.svg", 300, wm_h("wordmark-mono.svg", 300), INK_D)
    cards = (
        f'<div class="card"><h3>Large · 400 px and up · social card, CLI banner</h3>{big}'
        "<p class=note>The full collision, unchanged from D1.</p></div>"
        f'<div class="card"><h3>Medium · 120 to 400 px</h3>{med}<div style="height:10px"></div>'
        f"{med120}<p class=note>The s overlaps the e by a fixed 5 units (about 1 px at 120 px "
        "wide), like misprinted ink. Both letters stay whole.</p></div>"
        f'<div class="card"><h3>One colour</h3>{mono_l}<div class="card dk" style="margin-top:8px">'
        f"{mono_d}</div><p class=note>The s wins; the e loses what is under it plus a gap "
        "(the lost update), not a blob.</p></div>"
    )
    grey = []
    for name, verdict, note in (
        ("wordmark-medium.svg", "PASS", "Medium, greyscale, 120 px: reads as writeskew."),
        ("wordmark-mono.svg", "PASS", "One colour, 120 px: reads as writeskew."),
        (
            "wordmark-large.svg",
            "FAIL",
            "Large at 120 px (not allowed by the size rule): "
            "writ●kew. This is why the medium size exists.",
        ),
    ):
        grey.append(
            f'<div class="gcell">{badge(verdict)}<div style="height:8px"></div>'
            f"{img(name, 120, wm_h(name, 120), INK_L, style='filter:grayscale(1)')}"
            f'<p class="note">{note}</p></div>'
        )
    return (
        f'<h2>Wordmark: three sizes</h2><div class="wm">{cards}</div>'
        f'<h2>Wordmark gate: 120 px, greyscale, no colour</h2><div class="grey">'
        f"{''.join(grey)}</div>"
    )


def gate_section(term_pngs: dict[str, pathlib.Path]) -> str:
    head = (
        "<div></div>"
        + "".join(f'<div class="colh">{ICONS[k]["title"]}</div>' for k in ("i1", "i2"))
        + '<div class="colh">I3 · Your best idea</div>'
    )
    rows = []
    big_cells = "".join(
        f'<div class="c"><div class="row">{img(ICONS[k]["big"], 160, 160, INK_L, k == "i2")}'
        f'<div class="card dk" style="padding:0">'
        f"{img(ICONS[k]['big'], 160, 160, INK_D, k == 'i2')}</div></div>"
        '<p class="note">Big version (512 px source). Not a gate.</p></div>'
        for k in ("i1", "i2")
    )
    skip = '<div class="skip"><b>Skipped.</b><p>' + html.escape(OUT_OF_RANKING[1]) + "</p></div>"
    rows.append(f'<div class="rowh">Icon, big</div>{big_cells}{skip}')
    evidence = {
        "1": lambda k, i: (
            f'<div class="blind">{img(i["small"], 16, 16, INK_L, True)}'
            f"{zoom(i['small'], INK_L, BG_L)}"
            f'<div class="card dk" style="padding:8px">'
            f"{img(i['small'], 16, 16, INK_D, True)}</div>"
            f"{zoom(i['small'], INK_D, BG_D)}</div>"
        ),
        "2": lambda k, i: gh_rows(i),
        "3": lambda k, i: readme(i),
        "4": lambda k, i: one_colour(i),
        "5": lambda k, i: f'<img class="shot" src="{term_pngs[k].as_uri()}">',
        "6": lambda k, i: "",
    }
    names = {
        "1": "Gate 1 · Blind read at 16 px",
        "2": "Gate 2 · Avatar 40 px",
        "3": "Gate 3 · README 120 px, greyscale",
        "4": "Gate 4 · One colour",
        "5": "Gate 5 · CLI banner",
        "6": "Gate 6 · Originality",
    }
    for g in ("1", "2", "3", "4", "5", "6"):
        cells = []
        for k in ("i1", "i2"):
            v, note = GATES[k][g]
            cells.append(
                f'<div class="c"><div>{badge(v)}</div>{evidence[g](k, ICONS[k])}'
                f'<p class="note">{html.escape(note)}</p></div>'
            )
        rows.append(f'<div class="rowh">{names[g]}</div>{"".join(cells)}')
    return (
        f'<h2>Icon directions through the gates</h2><div class="grid">{head}{"".join(rows)}</div>'
    )


def build(term_pngs: dict[str, pathlib.Path]) -> str:
    passed = [k for k in ICONS if all(v == "PASS" for v, _ in GATES[k].values())]
    lead = (
        "D1 refinement. The wordmark is fixed once and shared; each icon direction then "
        "goes through six pass/fail gates. Renders are real (16 CSS px at 1×, greyscale "
        "by CSS filter, JetBrains Mono terminal); contrast is computed from the hex "
        f"values. Directions that pass every gate: {', '.join(passed) or 'none'}."
    )
    foot = (
        '<div class="foot"><div class="box"><h3>Ranking of the directions that pass</h3><ol>'
        + "".join(f"<li>{html.escape(r)}</li>" for r in RANKING)
        + "</ol><h3>Out</h3><ul>"
        + "".join(f"<li>{html.escape(r)}</li>" for r in OUT_OF_RANKING)
        + "</ul></div>"
        '<div class="box"><h3>Originality check</h3><ul>'
        + "".join(f"<li>{html.escape(f_)}</li>" for f_ in FINDINGS)
        + "</ul></div></div>"
    )
    return (
        f'<!doctype html><meta charset="utf-8"><style>{CSS}</style>'
        f"<h1>writeskew · D1 refinement round</h1><p class=lead>{html.escape(lead)}</p>"
        f"{wordmark_section()}{gate_section(term_pngs)}"
        f"<h2>Contrast (measured)</h2>{contrast_table()}<p class=note>Brand colours are for "
        "the mark and large type only. Normal text uses ink. See design/brand.md.</p>"
        f"{foot}<script>{JS}</script>"
    )


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        t = pathlib.Path(tmp)
        pngs = {}
        for k, icon in ICONS.items():
            page, plain, ansi = terminal(k, icon)
            (OUT / f"{k}-banner.txt").write_text("\n".join(plain) + "\n", encoding="utf-8")
            (OUT / f"{k}-banner.ansi").write_text("\n".join(ansi) + "\n", encoding="utf-8")
            (t / f"term-{k}.html").write_text(page, encoding="utf-8")
            pngs[k] = t / f"term-{k}.png"
            develop.node("page", str(t / f"term-{k}.html"), str(pngs[k]), "900")
        (t / "sheet.html").write_text(build(pngs), encoding="utf-8")
        develop.node("page", str(t / "sheet.html"), str(OUT / "sheet.png"), "1700")
    print("wrote", OUT / "sheet.png")


if __name__ == "__main__":
    main()
