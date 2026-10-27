"""Final assets: render the checks and the review sheet.

Run final.py first. Then:

    python design/brand/gen/final_sheet.py --icons <simple-icons>/icons

Renders, each in light and dark: the favicon in a browser tab, the avatar in a GitHub org
header, the README header as GitHub shows it, and the CLI banner in a JetBrains Mono terminal.
The GitHub icon in the tab mock comes from simple-icons (CC0) and is not committed.
Writes concepts/final-review/sheet.png.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import pathlib
import re
import struct
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import develop

HERE = pathlib.Path(__file__).resolve().parent
BRAND = HERE.parent
ROOT = HERE.parents[2]
SITE = ROOT / "site"
OUT = BRAND / "concepts" / "final-review"
FACTS = json.loads((HERE / "data" / "final.json").read_text())
PAL, INK = FACTS["palette"], FACTS["ink"]
TAGLINE = develop.TAGLINE
GH = {  # GitHub's own colours (Primer), for the mocks only
    "light": {"bg": "#FFFFFF", "fg": "#1F2328", "muted": "#59636E", "line": "#D1D9E0"},
    "dark": {"bg": "#0D1117", "fg": "#F0F6FC", "muted": "#9198A1", "line": "#3D444D"},
}
TABS = {  # browser tab strip colours, for the mock only
    "light": {"bar": "#DEE1E6", "tab": "#FFFFFF", "fg": "#1F1F1F", "other": "#5F6368"},
    "dark": {"bar": "#1F1F1F", "tab": "#3C3C3C", "fg": "#E3E3E3", "other": "#A8A8A8"},
}
TERM = {"dark": ("#0D1117", "#E6EDF3"), "light": ("#FFFFFF", "#1A1D21")}
MOTION_TIMES = [0, 0.6, 1.03, 1.12, 2.0]
FILES = [
    "design/brand/mark.svg",
    "design/brand/mark-dark.svg",
    "design/brand/mark-mono.svg",
    "design/brand/mark-16.svg",
    "design/brand/mark-32.svg",
    "design/brand/lockup.svg",
    "design/brand/lockup-dark.svg",
    "design/brand/lockup-mono.svg",
    "design/brand/lockup-statement.svg",
    "design/brand/lockup-statement-dark.svg",
    "design/brand/motion.svg",
    "design/brand/github-avatar.png",
    "design/brand/github-social-preview.png",
    "design/brand/og-image.png",
    "design/brand/cli-banner.txt",
    "design/brand/cli-banner.ansi",
    "site/favicon.svg",
    "site/favicon.ico",
    "site/favicon-32.png",
    "site/apple-touch-icon.png",
]


def uri(p: pathlib.Path) -> str:
    return p.resolve().as_uri()


def ready(selector: str = "img") -> str:
    return (
        f"<script>Promise.all([...document.querySelectorAll('{selector}')].map(i=>i.decode()"
        ".catch(()=>0))).then(()=>document.fonts.ready).then(()=>document.body.dataset.ready"
        "='1')</script>"
    )


# --- mocks -------------------------------------------------------------------------------


def tab_page(scheme: str, github_svg: str) -> str:
    c = TABS[scheme]
    gh = github_svg.replace("<svg ", f'<svg fill="{c["other"]}" width="16" height="16" ', 1)
    return (
        "<!doctype html><meta charset=utf-8><style>"
        f"body{{margin:0;background:{c['bar']};font:12px system-ui,sans-serif;color:{c['fg']}}}"
        ".bar{display:flex;gap:2px;padding:8px 8px 0}"
        ".t{display:flex;align-items:center;gap:8px;width:200px;height:34px;padding:0 12px;"
        "border-radius:8px 8px 0 0;white-space:nowrap;overflow:hidden}"
        f".t.on{{background:{c['tab']}}} .t.off{{color:{c['other']}}}"
        f".url{{background:{c['tab']};height:36px}}"
        "</style><div class=bar>"
        f'<div class="t on"><img src="{uri(SITE / "favicon.svg")}" width=16 height=16>'
        "writeskew · Find the race co…</div>"
        f'<div class="t off">{gh}writeskew/writeskew</div>'
        f'<div class="t off"><img src="{uri(SITE / "favicon-32.png")}" width=16 height=16>'
        "favicon-32.png</div></div><div class=url></div>" + ready()
    )


def org_page(scheme: str) -> str:
    c = GH[scheme]
    av = uri(BRAND / "github-avatar.png")
    return (
        "<!doctype html><meta charset=utf-8><style>"
        f"body{{margin:0;padding:24px;background:{c['bg']};color:{c['fg']};"
        "font:14px -apple-system,system-ui,sans-serif}"
        ".head{display:flex;gap:16px;align-items:center}"
        f".big{{width:100px;height:100px;border-radius:12px;box-shadow:0 0 0 1px {c['line']}}}"
        "h2{margin:0 0 4px;font-size:24px;font-weight:600}"
        f".m{{color:{c['muted']}}} .row{{display:flex;gap:10px;align-items:center;"
        f"margin-top:18px;padding-top:14px;border-top:1px solid {c['line']}}}"
        f".c{{border-radius:50%;box-shadow:0 0 0 1px {c['line']}}}"
        "</style><div class=head>"
        f'<img class=big src="{av}">'
        f"<div><h2>writeskew</h2><div class=m>{html.escape(TAGLINE)}</div></div></div>"
        f'<div class=row><img class=c src="{av}" width=40 height=40>'
        f'<img class=c src="{av}" width=32 height=32><img class=c src="{av}" width=20 '
        "height=20><span><b>writeskew</b> <span class=m>opened this pull request · circle "
        "crops at 40, 32 and 20 px</span></span></div>" + ready()
    )


def readme_page(scheme: str) -> str:
    c = GH[scheme]
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    head = text[: text.index("</h1>") + 5]
    head = re.sub(r'(srcset|src)="(design/[^"]+)"', lambda m: f'{m[1]}="{uri(ROOT / m[2])}"', head)
    lead = text[text.index("</h1>") + 5 :].strip().split("\n\n")[0]
    lead = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", html.escape(lead))
    return (
        "<!doctype html><meta charset=utf-8><style>"
        f"body{{margin:0;padding:24px 32px;background:{c['bg']};color:{c['fg']};"
        "font:16px/1.5 -apple-system,system-ui,sans-serif}"
        f"h1{{margin:0 0 16px;padding-bottom:.3em;border-bottom:1px solid {c['line']};"
        "font-size:2em;line-height:1.25}h1 img{vertical-align:middle}"
        f".box{{border:1px solid {c['line']};border-radius:6px;overflow:hidden}}"
        f".hd{{padding:8px 16px;border-bottom:1px solid {c['line']};font-size:14px;"
        "font-weight:600}.bd{padding:16px 32px 4px}"
        f"</style><div class=box><div class=hd>README</div><div class=bd>{head}"
        f"<p>{lead}</p></div></div>" + ready()
    )


def ansi_html(line: str, fg: str) -> str:
    out, cur_fg, cur_bg = [], fg, ""
    for tok in re.split(r"(\x1b\[[0-9;]*m)", line):
        m = re.fullmatch(r"\x1b\[([0-9;]*)m", tok)
        if m:
            codes = m[1].split(";")
            if codes == ["0"]:
                cur_fg, cur_bg = fg, ""
                continue
            i = 0
            while i < len(codes):
                rgb = "#" + "".join(f"{int(v):02X}" for v in codes[i + 2 : i + 5])
                if codes[i] == "38":
                    cur_fg = rgb
                else:
                    cur_bg = rgb
                i += 5
            continue
        if tok:
            st = f"color:{cur_fg}" + (f";background:{cur_bg}" if cur_bg else "")
            out.append(f'<span style="{st}">{html.escape(tok)}</span>')
    return "".join(out)


def terminal_page(scheme: str) -> str:
    bg, fg = TERM[scheme]
    art = (BRAND / "cli-banner.ansi").read_text(encoding="utf-8").rstrip("\n").split("\n")
    rest = ["", "writeskew 0.1.0.dev0", TAGLINE]
    return (
        "<!doctype html><meta charset=utf-8><style>"
        f"body{{margin:0;background:{bg}}}pre{{margin:0;padding:14px 18px;color:{fg};"
        "font:16.6667px/22px 'JetBrains Mono',monospace}</style><pre>"
        + "\n".join(ansi_html(r, fg) for r in art)
        + "\n"
        + "\n".join(html.escape(r) for r in rest)
        + "</pre><script>document.fonts.load(\"16px 'JetBrains Mono'\").then(()=>"
        "document.fonts.ready).then(()=>document.body.dataset.ready='1')</script>"
    )


# --- facts -------------------------------------------------------------------------------


def png_size(data: bytes) -> tuple[int, int, str]:
    w, h, _depth, ctype = struct.unpack(">IIBB", data[16:26])
    return w, h, {2: "RGB", 6: "RGBA", 3: "palette", 0: "grey", 4: "grey + alpha"}[ctype]


def describe(rel: str) -> str:
    p = ROOT / rel
    data = p.read_bytes()
    if rel.endswith(".png"):
        w, h, mode = png_size(data)
        return f"{w} × {h}, {mode}"
    if rel.endswith(".ico"):
        n = struct.unpack("<H", data[4:6])[0]
        sizes = [data[6 + 16 * i] or 256 for i in range(n)]
        return "ICO: " + " + ".join(f"{s} px" for s in sizes)
    if rel.endswith(".svg"):
        m = re.search(r'viewBox="([^"]+)"', data.decode())
        return f"viewBox {m[1] if m else '?'}"
    lines = data.decode().rstrip("\n").split("\n")
    return f"{len(lines)} lines"


def size_text(n: int) -> str:
    return f"{n / 1024:.1f} KB" if n >= 1024 else f"{n} B"


def file_table() -> str:
    rows = "".join(
        f"<tr><td><code>{html.escape(f)}</code></td><td>{size_text(os.path.getsize(ROOT / f))}"
        f"</td><td>{html.escape(describe(f))}</td></tr>"
        for f in FILES
    )
    return f"<table class=t><tr><th>File</th><th>Size</th><th>Format</th></tr>{rows}</table>"


def contrast_table() -> str:
    bgs = [
        ("page #FFFFFF", "#FFFFFF"),
        ("page #0D1117", "#0D1117"),
        ("cell #1A1D21", INK["light"]),
        ("cell #E6EDF3", INK["dark"]),
    ]
    items = [
        ("ink, light", INK["light"]),
        ("ink, dark", INK["dark"]),
        ("buyer A", PAL["a"]),
        ("buyer B", PAL["b"]),
        ("failure", PAL["f"]),
    ]
    head = "<tr><th></th><th>colour</th>" + "".join(f"<th>on {n}</th>" for n, _ in bgs) + "</tr>"
    rows = []
    for label, c in items:
        cells = []
        for _, bg in bgs:
            r = develop.ratio(c, bg)
            cls = "ok" if r >= 4.5 else "mid" if r >= 3 else "no"
            cells.append(f'<td class="{cls}">{r:.2f}</td>')
        rows.append(
            f"<tr><td>{label}</td><td><i style='background:{c}'></i>{c}</td>{''.join(cells)}</tr>"
        )
    return (
        f"<table class=t>{head}{''.join(rows)}</table><p class=n>Green ≥ 4.5 (normal text), "
        "amber ≥ 3 (graphics and large text), grey < 3. Rule: brand colours for the mark and "
        "large type only; small text is ink.</p>"
    )


# --- sheet -------------------------------------------------------------------------------

CSS = """
*{box-sizing:border-box} body{margin:0;padding:24px;width:1800px;background:#E9EBEE;
color:#1A1D21;font:13px/1.45 system-ui,sans-serif}
h1{margin:0;font-size:26px} h2{margin:22px 0 8px;font-size:18px}
.lead{margin:4px 0 0;color:#5B6470;max-width:1500px}
.g{display:grid;gap:10px} .c2{grid-template-columns:1fr 1fr}
.c3{grid-template-columns:repeat(3,1fr)}
.p{background:#fff;border-radius:10px;padding:12px} .p.dk{background:#0D1117;color:#E6EDF3}
.p h3{margin:0 0 8px;font-size:13px} .row{display:flex;gap:16px;align-items:flex-end;flex-wrap:wrap}
.cap{font-size:11px;color:#5B6470;margin-top:4px} .dk .cap{color:#8A939E}
img.shot{display:block;max-width:100%;border-radius:6px;outline:1px solid #D0D7DE}
.zoom{overflow:hidden;border-radius:6px;outline:1px dashed #9AA1A9}
.zoom img{image-rendering:pixelated;display:block}
canvas.z{image-rendering:pixelated;outline:1px dashed #9AA1A9}
.t{border-collapse:collapse;width:100%} .t td,.t th{padding:4px 8px;text-align:left;
border-bottom:1px solid #EEF0F2} .t i{display:inline-block;width:10px;height:10px;
border-radius:2px;margin-right:5px;vertical-align:-1px}
td.ok{background:#DCF5E5} td.mid{background:#FFF1D6} td.no{color:#8A939E}
.n{margin:6px 0 0;font-size:12px;color:#5B6470}
.circ{position:relative;display:inline-block} .circ:after{content:"";position:absolute;inset:0;
border-radius:50%;box-shadow:0 0 0 2px #D93D57 inset}
.strip{display:flex;gap:8px} .strip figure{margin:0;text-align:center;font-size:11px;color:#5B6470}
"""

JS = """(async()=>{for(const c of document.querySelectorAll('canvas.z')){const i=new Image();
i.src=c.dataset.src;await i.decode();const x=c.getContext('2d');x.fillStyle=c.dataset.bg;
x.fillRect(0,0,c.width,c.height);x.drawImage(i,0,0,c.width,c.height);}
for(const i of document.images){try{await i.decode()}catch(e){}}await document.fonts.ready;
document.body.dataset.ready='1'})();"""


def img(p: pathlib.Path, w: float | None = None, h: float | None = None, cls: str = "") -> str:
    a = (f' width="{w:g}"' if w else "") + (f' height="{h:g}"' if h else "")
    return f'<img src="{uri(p)}"{a} class="{cls}" alt="">'


def zoom(p: pathlib.Path, size: int, bg: str, k: int = 4) -> str:
    return (
        f'<canvas class="z" width="{size}" height="{size}" style="width:{size * k}px;'
        f'height:{size * k}px" data-src="{uri(p)}" data-bg="{bg}"></canvas>'
    )


def crop(shot: pathlib.Path, x: int, y: int, w: int, h: int, k: int, full_w: int) -> str:
    return (
        f'<div class="zoom" style="width:{w * k}px;height:{h * k}px"><img src="{uri(shot)}" '
        f'style="width:{full_w * k}px;margin:{-y * k}px 0 0 {-x * k}px"></div>'
    )


def sheet(m: dict[str, pathlib.Path], frames: list[pathlib.Path]) -> str:
    b = BRAND
    lk = FACTS["lockup"]
    marks = (
        '<div class="g c3">'
        '<div class="p"><h3>mark.svg · mark-mono.svg</h3><div class="row">'
        f"{img(b / 'mark.svg', 128)}{img(b / 'mark-mono.svg', 128)}</div></div>"
        f'<div class="p dk"><h3>mark-dark.svg</h3>{img(b / "mark-dark.svg", 128)}</div>'
        '<div class="p"><h3>Hinted mark-16.svg, mark-32.svg: 1× and 4×</h3><div class="row">'
        f"{img(b / 'mark-16.svg', 16)}{img(b / 'mark-32.svg', 32)}"
        f"{zoom(b / 'mark-16.svg', 16, '#FFFFFF')}{zoom(b / 'mark-32.svg', 32, '#FFFFFF')}</div>"
        "</div></div>"
    )
    lockups = (
        '<div class="g c2">'
        f'<div class="p"><h3>Primary lockup: lockup.svg at 48 and 96 px; lockup-mono.svg</h3>'
        f'<div class="row">{img(b / "lockup.svg", h=48)}{img(b / "lockup-mono.svg", h=48)}</div>'
        f'<div class="row" style="margin-top:12px">{img(b / "lockup.svg", h=96)}</div>'
        f'<p class="n">Tile side 1.7 × x-height ({lk["tile_side"]} units), top level with the '
        f"k; gap 0.55 × x-height ({lk['gap']}); clear space ¼ tile side ({lk['clear_space']})."
        "</p></div>"
        f'<div class="p dk"><h3>lockup-dark.svg at 48 and 96 px</h3>'
        f'<div class="row">{img(b / "lockup-dark.svg", h=48)}</div><div class="row" '
        f'style="margin-top:12px">{img(b / "lockup-dark.svg", h=96)}</div></div>'
        f'<div class="p"><h3>Statement lockup at 400 and 640 px (large sizes only)</h3>'
        f"{img(b / 'lockup-statement.svg', 400)}<br>{img(b / 'lockup-statement.svg', 640)}</div>"
        f'<div class="p dk"><h3>lockup-statement-dark.svg</h3>'
        f"{img(b / 'lockup-statement-dark.svg', 400)}<br>"
        f"{img(b / 'lockup-statement-dark.svg', 640)}</div></div>"
    )
    github = (
        '<div class="g c3">'
        '<div class="p"><h3>github-avatar.png (500 × 500), circle crop in red</h3>'
        f'<span class="circ">{img(b / "github-avatar.png", 220, 220)}</span>'
        f'<p class="n">The mark stays inside {round(100 * 0.9)} % of the circle\'s radius; its '
        f"farthest point is {FACTS['mark_reach_of_side']} of its square.</p></div>"
        f'<div class="p" style="grid-column:span 2"><h3>github-social-preview.png (1280 × 640) '
        f'and og-image.png (1200 × 630), at half size</h3><div class="row">'
        f"{img(b / 'github-social-preview.png', 640, cls='shot')}"
        f"{img(b / 'og-image.png', 600, cls='shot')}</div></div></div>"
    )
    tabs = (
        '<div class="g c2">'
        + "".join(
            f'<div class="p"><h3>Favicon in a browser tab, {s} (favicon.svg follows the '
            f"colour scheme)</h3>{img(m[f'tab-{s}'], cls='shot')}"
            f'<div class="row" style="margin-top:8px">'
            f"{crop(m[f'tab-{s}'], 8, 8, 216, 34, 3, 900)}</div></div>"
            for s in ("light", "dark")
        )
        + "</div>"
    )
    org = (
        '<div class="g c2">'
        + "".join(
            f'<div class="p"><h3>Avatar in a GitHub org header, {s}</h3>'
            f"{img(m[f'org-{s}'], cls='shot')}</div>"
            for s in ("light", "dark")
        )
        + "</div>"
    )
    readme = (
        '<div class="g c2">'
        + "".join(
            f'<div class="p"><h3>README header as GitHub shows it, {s} (the &lt;picture&gt; '
            f"picks the file)</h3>{img(m[f'readme-{s}'], cls='shot')}</div>"
            for s in ("light", "dark")
        )
        + "</div>"
    )
    term = (
        '<div class="g c2">'
        + "".join(
            f'<div class="p"><h3>cli-banner.ansi in JetBrains Mono, {s} terminal</h3>'
            f"{img(m[f'term-{s}'], cls='shot')}</div>"
            for s in ("dark", "light")
        )
        + "</div>"
    )
    site_icons = (
        '<div class="p"><h3>site/: favicon.svg, favicon-32.png, apple-touch-icon.png</h3>'
        f'<div class="row">{img(SITE / "favicon.svg", 16)}{img(SITE / "favicon.svg", 32)}'
        f"{img(SITE / 'favicon-32.png', 32)}{zoom(SITE / 'favicon-32.png', 32, '#FFFFFF')}"
        f"{img(SITE / 'apple-touch-icon.png', 180, 180)}</div></div>"
    )
    guide = (
        '<div class="p"><h3>Clear space, and the four don\'ts (design/brand/guide/)</h3>'
        f'<div class="row">{img(b / "guide" / "clear-space.svg", 330)}'
        + "".join(
            img(b / "guide" / f"dont-{n}.svg", w)
            for n, w in (("stretch", 330), ("recolour", 240), ("box", 240), ("no-break", 240))
        )
        + "</div></div>"
    )
    strip = "".join(
        f"<figure>{img(f, 96, 96, 'shot')}{t:g} s</figure>"
        for f, t in zip(frames[:-1], MOTION_TIMES, strict=True)
    )
    strip += f"<figure>{img(frames[-1], 96, 96, 'shot')}reduced motion</figure>"
    motion = f'<div class="p"><h3>motion.svg</h3><div class="strip">{strip}</div></div>'
    facts = (
        '<div class="g c2">'
        f'<div class="p"><h3>Contrast (measured, WCAG 2.1)</h3>{contrast_table()}</div>'
        f'<div class="p"><h3>Files (sizes measured)</h3>{file_table()}</div></div>'
    )
    return (
        f'<!doctype html><meta charset="utf-8"><style>{CSS}</style>'
        "<h1>writeskew · final brand assets</h1><p class=lead>The C2 'Broken cell' mark in "
        "palette P2: two writes, one cell, the cell breaks. Every image below is a real render "
        "of the committed files (Chromium); the mocks use GitHub's and a browser's own colours."
        "</p>"
        f"<h2>Mark</h2>{marks}<h2>Lockups</h2>{lockups}<h2>GitHub</h2>{github}{org}"
        f"<h2>README</h2>{readme}<h2>Site icons</h2>{tabs}<div style='height:10px'></div>"
        f"{site_icons}<h2>CLI banner</h2>{term}<h2>Usage</h2>{guide}"
        f"<div style='height:10px'></div>{motion}<h2>Measured</h2>{facts}<script>{JS}</script>"
    )


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--icons", required=True, help="folder with the simple-icons SVGs")
    ap.add_argument("--keep", help="keep the work files (mock pages and shots) here")
    a = ap.parse_args()
    github_svg = (pathlib.Path(a.icons) / "github.svg").read_text()
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        t = pathlib.Path(a.keep or tmp)
        t.mkdir(parents=True, exist_ok=True)
        shots: dict[str, pathlib.Path] = {}
        pages = {
            **{f"tab-{s}": (tab_page(s, github_svg), 900, 86, s) for s in ("light", "dark")},
            **{f"org-{s}": (org_page(s), 700, 0, s) for s in ("light", "dark")},
            **{f"readme-{s}": (readme_page(s), 860, 0, s) for s in ("light", "dark")},
            **{f"term-{s}": (terminal_page(s), 860, 0, s) for s in ("dark", "light")},
        }
        for name, (page, w, h, scheme) in pages.items():
            src = t / f"{name}.html"
            src.write_text(page, encoding="utf-8")
            shots[name] = t / f"{name}.png"
            develop.node("page", str(src), str(shots[name]), str(w), str(h), scheme)
        motion = BRAND / "motion.svg"
        times = ",".join(f"{x:g}" for x in MOTION_TIMES)
        develop.node("frames", str(motion), str(t / "motion"), "192x192", times)
        develop.node("frames", str(motion), str(t / "still"), "192x192", "0", "#FFFFFF", "reduce")
        frames = [t / f"motion-{i}.png" for i in range(len(MOTION_TIMES))] + [t / "still-0.png"]
        (t / "sheet.html").write_text(sheet(shots, frames), encoding="utf-8")
        develop.node("page", str(t / "sheet.html"), str(OUT / "sheet.png"), "1800")
    print("wrote", OUT / "sheet.png", size_text(os.path.getsize(OUT / "sheet.png")))


if __name__ == "__main__":
    main()
