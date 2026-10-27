"""Develop the wild-round survivors: lockups, CLI banners, social mocks, motion, sheet 2.

Run after wild.py. It calls render.mjs (Playwright) to rasterise marks and render pages.

    python design/brand/gen/develop.py \
        --next-regular atkinson-hyperlegible-next-latin-400-normal.woff \
        --mono atkinson-hyperlegible-mono-latin-400-normal.woff

Writes into concepts/round-wild/: <id>-lockup.svg, <id>-banner.txt (plain), <id>-banner.ansi
(24-bit colour), <id>-social.png (a 1280 x 640 mock), pointer-motion.svg (the motion idea),
and sheet-2.png.
"""

from __future__ import annotations

import argparse
import base64
import html
import json
import pathlib
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from wild import transform_d

HERE = pathlib.Path(__file__).resolve().parent
WILD = HERE.parent / "concepts" / "round-wild"
RENDER = HERE / "render.mjs"
GLYPHS = json.loads((HERE / "data" / "glyphs.json").read_text())
RACE = json.loads((HERE / "data" / "race.json").read_text())
GATE = json.loads((HERE / "data" / "gate.json").read_text())

INK_LIGHT, INK_DARK = "#1A1D21", "#E6EDF3"
BG_LIGHT, BG_DARK = "#FFFFFF", "#0D1117"
MUTED_LIGHT, MUTED_DARK = "#5B6470", "#8A939E"
A, B, F = "#3574E0", "#B26A00", "#D6336C"
TAGLINE = "Find the race conditions your tests can't."

# Ranked, strongest first: (id, title, one honest line: what is strong, what the risk is)
RANKED = [
    (
        "pointer",
        "Two-headed pointer",
        "Strong: one strange, simple silhouette that people remember and that is still a "
        "cursor at 16 px. Risk: it tells the retry story (one click, two requests) better than "
        "the oversell, and cursor marks can feel like a design tool.",
    ),
    (
        "seen1",
        "Eighteen ones",
        "Strong: drawn from a race we really caught, and it says the hook (everyone saw 1). "
        "Risk: at 16 px it is a 1 with a pink trail, and a 1 in a circle can recall 1Password.",
    ),
    (
        "overprint",
        "Two writes, one cell",
        "Strong: the bug happens inside the name, readable, no extra symbol needed. Risk: the "
        "reduced 'es' is the weakest small mark of the four, so the favicon carries less.",
    ),
    (
        "fork",
        "Impossible fork",
        "Strong: the cleverest idea, the impossible end state as an object (1 block, 2 prongs). "
        "Risk: the illusion needs a second look, and below 32 px it reads as an E or a euro sign.",
    ),
]
MOTION_FOR = "pointer"


# --- helpers ---------------------------------------------------------------------------


def lum(hex_: str) -> float:
    h = hex_.lstrip("#")
    c = [int(h[i : i + 2], 16) / 255 for i in (0, 2, 4)]
    c = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def ratio(a: str, b: str) -> float:
    la, lb = sorted((lum(a), lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def blend(fg: str, bg: str, alpha: float) -> str:
    """The colour a browser shows for fg at this opacity over bg (sRGB blending)."""
    f = [int(fg[i : i + 2], 16) for i in (1, 3, 5)]
    b = [int(bg[i : i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(
        f"{round(alpha * x + (1 - alpha) * y):02X}" for x, y in zip(f, b, strict=True)
    )


def inner(svg_text: str) -> str:
    s = re.sub(r"<title>.*?</title>", "", svg_text, flags=re.S)
    return re.sub(r"^\s*<svg[^>]*>|</svg>\s*$", "", s.strip()).strip()


def viewbox(svg_text: str) -> tuple[float, float]:
    m = re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', svg_text)
    assert m, "every concept SVG has a 0 0 w h viewBox"
    return float(m[1]), float(m[2])


_uid = 0


def inline(svg_text: str, w: float, h: float, ink: str) -> str:
    global _uid
    _uid += 1
    s = re.sub(r"<title>.*?</title>", "", svg_text, flags=re.S)
    s = s.replace('id="', f'id="d{_uid}').replace("url(#", f"url(#d{_uid}")
    return s.replace(
        "<svg ", f'<svg width="{w:.1f}" height="{h:.1f}" style="color:{ink};display:block" ', 1
    )


def data_uri(svg_text: str, ink: str) -> str:
    raw = svg_text.replace("currentColor", ink).encode()
    return "data:image/svg+xml;base64," + base64.b64encode(raw).decode()


def node(*args: str) -> str:
    out = subprocess.run(["node", str(RENDER), *args], check=True, capture_output=True, text=True)
    return out.stdout


def n(v: float) -> str:
    return f"{v:.2f}".rstrip("0").rstrip(".")


def word_d(run: str, scale: float, x: float, y: float) -> str:
    return "".join(transform_d(g["d"], scale, x + g["x"] * scale, y) for g in GLYPHS[run]["glyphs"])


# --- lockups ---------------------------------------------------------------------------


def lockup(cid: str) -> tuple[str, float, float]:
    """Mark plus wordmark (Atkinson Hyperlegible Next Bold, as paths)."""
    if cid == "overprint":  # the wordmark is the mark
        s = (WILD / "overprint.svg").read_text()
        w, h = viewbox(s)
        return s, w, h
    mark = inner((WILD / f"{cid}-small.svg").read_text())
    scale, gap, base = 0.52, 14.0, 46.0
    run = GLYPHS["wordmark"]
    w = 64 + gap + run["width"] * scale + 2
    body = (
        f'  <svg x="0" y="0" width="64" height="64" viewBox="0 0 64 64">{mark}</svg>\n'
        f'  <path fill="currentColor" d="{word_d("wordmark", scale, 64 + gap, base)}"/>'
    )
    title = f"writeskew lockup ({cid})"
    return (
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {n(w)} 64">\n'
            f"  <title>{title}</title>\n{body}\n</svg>\n"
        ),
        w,
        64.0,
    )


# --- CLI banners -----------------------------------------------------------------------

TERM_PALETTE = {"ink": INK_DARK, "a": A, "b": B, "f": F}


BANNER_COLOURS = {"pointer": "iab", "seen1": "if", "overprint": "iabf", "fork": "iabf"}


def nearest(rgb: tuple[int, int, int], allowed: str) -> str:
    def dist(hex_: str) -> int:
        c = [int(hex_[i : i + 2], 16) for i in (1, 3, 5)]
        return sum((x - y) ** 2 for x, y in zip(c, rgb, strict=True))

    keys = [k for k in TERM_PALETTE if k[0] in allowed]
    return min(keys, key=lambda k: dist(TERM_PALETTE[k]))


def banner_cells(
    svg_file: pathlib.Path,
    w: int,
    h: int,
    allowed: str,
) -> list[list[tuple[str, str, str]]]:
    """Half-block cells (char, fg, bg) for a dark terminal; two pixels per character."""
    px = json.loads(node("raster", str(svg_file), f"{w}x{h}", INK_DARK))["rgba"]

    def at(x: int, y: int) -> str | None:
        i = (y * w + x) * 4
        if px[i + 3] < 128:
            return None
        return nearest((px[i], px[i + 1], px[i + 2]), allowed)

    rows = []
    for y in range(0, h, 2):
        row = []
        for x in range(w):
            top, bot = at(x, y), at(x, y + 1) if y + 1 < h else None
            if top and bot:
                row.append(("█", top, "") if top == bot else ("▀", top, bot))
            elif top:
                row.append(("▀", top, ""))
            elif bot:
                row.append(("▄", bot, ""))
            else:
                row.append((" ", "", ""))
        rows.append(row)
    while rows and all(c[0] == " " for c in rows[-1]):
        rows.pop()
    while rows and all(c[0] == " " for c in rows[0]):
        rows.pop(0)
    return rows


def ansi(c: tuple[str, str, str]) -> str:
    ch, fg, bg = c
    if ch == " ":
        return " "
    rgb = [int(TERM_PALETTE[fg][i : i + 2], 16) for i in (1, 3, 5)]
    out = "\x1b[38;2;{};{};{}m".format(*rgb)
    if bg:
        out += "\x1b[48;2;{};{};{}m".format(
            *[int(TERM_PALETTE[bg][i : i + 2], 16) for i in (1, 3, 5)]
        )
    return out + ch + "\x1b[0m"


def banner_text_lines() -> list[str]:
    worst = max(b["state"]["orders.count"] for b in GATE["bursts"])
    n_ = GATE["args"]["n"]
    return [
        "",
        "writeskew 0.1.0.dev0",
        TAGLINE,
        "",
        f"FAIL WS-001 POST /checkout  limit overrun  Reproduced {GATE['violations']} of "
        f"{len(GATE['bursts'])} bursts",
        f"     {GATE['args']['stock']} copy in stock, {n_} buyers at once.",
        f"     One at a time: {GATE['serial']['orders.count']} order.  At once: {worst} orders.",
    ]


def banner(cid: str) -> tuple[list[list[tuple[str, str, str]]], list[str]]:
    if cid == "overprint":
        cells = banner_cells(WILD / "overprint.svg", 76, 20, BANNER_COLOURS[cid])
    else:
        cells = banner_cells(WILD / f"{cid}-small.svg", 16, 16, BANNER_COLOURS[cid])
    text = banner_text_lines()
    width = max(len(r) for r in cells)
    plain, colour = [], []
    for i in range(max(len(cells), 4)):
        row = cells[i] if i < len(cells) else []
        row = row + [(" ", "", "")] * (width - len(row))
        side = text[i] if i < 3 and cid != "overprint" else ""
        plain.append(
            ("".join("█" if c[0] != " " and c[2] else c[0] for c in row) + "  " + side).rstrip()
        )
        colour.append(("".join(ansi(c) for c in row) + "  " + side).rstrip())
    rest = text[3:] if cid != "overprint" else text[1:]
    return cells, [*plain, *rest, "\x00", *colour, *rest]


def write_banner(cid: str) -> list[list[tuple[str, str, str]]]:
    cells, lines = banner(cid)
    cut = lines.index("\x00")
    (WILD / f"{cid}-banner.txt").write_text("\n".join(lines[:cut]) + "\n", encoding="utf-8")
    (WILD / f"{cid}-banner.ansi").write_text("\n".join(lines[cut + 1 :]) + "\n", encoding="utf-8")
    return cells


def terminal_html(cid: str, cells: list[list[tuple[str, str, str]]]) -> str:
    text = banner_text_lines()
    out = []
    width = max(len(r) for r in cells)
    side_rows = 3 if cid != "overprint" else 0
    for i in range(max(len(cells), side_rows)):
        row = cells[i] if i < len(cells) else []
        row = row + [(" ", "", "")] * (width - len(row))
        spans = []
        for ch, fg, bg in row:
            if ch == " ":
                spans.append(" ")
                continue
            st = f"color:{TERM_PALETTE[fg]}"
            if bg:
                st += f";background:{TERM_PALETTE[bg]}"
            spans.append(f'<span style="{st}">{ch}</span>')
        side = html.escape(text[i]) if i < side_rows else ""
        if i == 1 and side:
            side = f"<b>{side}</b>"
        out.append("".join(spans) + "  " + side)
    rest = text[3:] if cid != "overprint" else [text[1], text[2], *text[3:]]
    for line in rest:
        esc = html.escape(line)
        esc = esc.replace("FAIL", '<span class="fail">FAIL</span>')
        out.append(esc)
    return "<span class=pr>$ writeskew scan .</span>\n" + "\n".join(out)


# --- social preview mock ---------------------------------------------------------------


def social_html(cid: str, fonts: dict[str, str]) -> str:
    lk, w, h = lockup(cid)
    lh = 150 if cid != "overprint" else 170
    lw = w * lh / h
    return (
        f"<!doctype html><meta charset=utf-8><style>{fonts['css']}"
        f"body{{margin:0;width:1280px;height:640px;background:{BG_LIGHT};display:grid;"
        f"place-items:center;font-family:'AHN',sans-serif;color:{INK_LIGHT}}}"
        f".c{{display:flex;flex-direction:column;align-items:center;gap:44px}}"
        f"p{{margin:0;font-size:44px}}</style>"
        f'<div class="c">{inline(lk, lw, lh, INK_LIGHT)}<p>{html.escape(TAGLINE)}</p></div>'
        f"<script>document.fonts.ready.then(()=>document.body.dataset.ready='1')</script>"
    )


# --- motion ----------------------------------------------------------------------------


def pointer_motion() -> str:
    """About 2 s: a pointer reaches the last copy, splits into two heads, the 1 doubles."""
    k = 1.6
    single = [
        (12, 8),
        (24, 16),
        (24, 16),
        (48, 32),
        (36, 32),
        (44, 50),
        (37, 53),
        (30, 37),
        (12, 49),
    ]
    double = [
        (12, 8),
        (24, 20),
        (24, 8),
        (48, 32),
        (36, 32),
        (44, 50),
        (37, 53),
        (30, 37),
        (12, 49),
    ]

    def d(pts: list[tuple[float, float]]) -> str:
        return "M" + "L".join(f"{n(x * k)} {n(y * k)}" for x, y in pts) + "Z"

    tip_a = d([(12, 8), (24, 20), (12, 20)])
    tip_b = d([(24, 8), (36, 20), (24, 20)])
    tip_local = (12 * k, 8 * k)
    start, target = (276.0, 134.0), (128.0, 66.0)
    t0 = (start[0] - tip_local[0], start[1] - tip_local[1])
    t1 = (target[0] - tip_local[0], target[1] - tip_local[1])
    one = GLYPHS["one"]
    one_d = transform_d(one["glyphs"][0]["d"], 1.0, 84 - one["width"] / 2, 112)
    dur = "2.4s"
    loop = f'dur="{dur}" repeatCount="indefinite"'
    spline = 'calcMode="spline" keySplines="0.3 0 0.2 1;0 0 1 1;0 0 1 1"'
    cell = "M58 28H110a10 10 0 0 1 10 10V122a10 10 0 0 1-10 10H58a10 10 0 0 1-10-10V38" + (
        "a10 10 0 0 1 10-10Z"
    )
    move = ";".join(f"{n(x)} {n(y)}" for x, y in (t0, t1, t1, t1))
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 160">
  <title>writeskew: one click, two requests</title>
  <desc>A pointer reaches the last copy of a book (the 1). It splits into two heads, one
  per request, and the 1 doubles: one copy in stock, two orders.</desc>
  <path fill="none" stroke="currentColor" stroke-width="3" d="{cell}"/>
  <g opacity="0">
    <path fill="{F}" d="{one_d}"/>
    <animate attributeName="opacity" values="0;0;1;1" keyTimes="0;0.44;0.58;1" {loop}/>
    <animateTransform attributeName="transform" type="translate"
      values="0 0;0 0;24 0;24 0" keyTimes="0;0.44;0.58;1" {loop}/>
  </g>
  <path fill="currentColor" d="{one_d}"/>
  <g>
    <animateTransform attributeName="transform" type="translate"
      values="{move}" keyTimes="0;0.32;0.9;1" {spline} {loop}/>
    <animate attributeName="opacity" values="0;1;1;0" keyTimes="0;0.08;0.9;1" {loop}/>
    <path fill="currentColor" d="{d(single)}">
      <animate attributeName="d" keyTimes="0;0.34;0.44;1" {loop}
        values="{d(single)};{d(single)};{d(double)};{d(double)}"/>
    </path>
    <g opacity="0">
      <path fill="{A}" d="{tip_a}"/>
      <path fill="{B}" d="{tip_b}"/>
      <animate attributeName="opacity" values="0;0;1;1" keyTimes="0;0.4;0.46;1" {loop}/>
    </g>
  </g>
</svg>
"""


# --- contrast --------------------------------------------------------------------------

USES = {
    "pointer": [("ink", None), ("A", A), ("B", B)],
    "seen1": [
        ("ink", None),
        ("failure", F),
        ("one-colour echo 80 %", 0.8),
        ("one-colour echo 55 %", 0.55),
    ],
    "overprint": [("ink", None), ("A", A), ("B", B), ("failure", F)],
    "fork": [("ink", None), ("A", A), ("B", B), ("failure", F)],
}


def contrast_rows(cid: str) -> list[tuple[str, str, float, str, float]]:
    rows = []
    for label, val in USES[cid]:
        if val is None:
            cl, cd = INK_LIGHT, INK_DARK
        elif isinstance(val, float):
            cl, cd = blend(INK_LIGHT, BG_LIGHT, val), blend(INK_DARK, BG_DARK, val)
        else:
            cl = cd = val
        rows.append((label, cl, ratio(cl, BG_LIGHT), cd, ratio(cd, BG_DARK)))
    return rows


# --- sheet 2 ---------------------------------------------------------------------------


def size_kb(p: pathlib.Path) -> str:
    return f"{p.stat().st_size / 1024:.1f} KB"


def section(
    rank: int, cid: str, title: str, line: str, fonts: dict[str, str], frames: list[str]
) -> str:
    big = (WILD / f"{cid}.svg").read_text()
    small = (WILD / f"{cid}-small.svg").read_text()
    small_m = (WILD / f"{cid}-small-mono.svg").read_text()
    bw, bh = viewbox(big)
    k = min(330 / bw, 330 / bh)
    bigs = (
        f'<div class="big">{inline(big, bw * k, bh * k, INK_LIGHT)}</div>'
        f'<div class="big dk">{inline(big, bw * k, bh * k, INK_DARK)}</div>'
    )

    def red_row(ink: str, cls: str) -> str:
        cells = "".join(
            f"<figure>{inline(small, s, s, ink)}<figcaption>{s}</figcaption></figure>"
            for s in (64, 32, 16)
        )
        cells += (
            f'<figure><canvas class="z" width="16" height="16" '
            f'data-src="{data_uri(small, ink)}" data-bg="{"#0D1117" if cls else "#FFFFFF"}">'
            f"</canvas><figcaption>16 zoom 4×</figcaption></figure>"
        )
        cells += f"<figure>{inline(small_m, 32, 32, ink)}<figcaption>32 mono</figcaption></figure>"
        av = (
            f'<figure><div class="av">{inline(small, 26, 26, INK_LIGHT)}</div>'
            f"<figcaption>avatar 40</figcaption></figure>"
        )
        return f'<div class="red {cls}">{cells}{av}</div>'

    lk, lw, lh = lockup(cid)
    lscale = 64 / lh if cid != "overprint" else 90 / lh
    lockups = (
        f'<div class="lk">{inline(lk, lw * lscale, lh * lscale, INK_LIGHT)}</div>'
        f'<div class="lk dk">{inline(lk, lw * lscale, lh * lscale, INK_DARK)}</div>'
    )
    cells = write_banner(cid)
    term = (
        f'<div class="term"><div class="bar"><i></i><i></i><i></i>'
        f"<span>Terminal · JetBrains Mono · {cid}-banner.ansi</span></div>"
        f"<pre>{terminal_html(cid, cells)}</pre></div>"
    )
    social = WILD / f"{cid}-social.png"
    soc = (
        f'<figure class="soc"><img src="{social.as_uri()}" width="640" height="320">'
        f"<figcaption>GitHub social preview mock, 1280 × 640 ({size_kb(social)})"
        f"</figcaption></figure>"
    )
    crows = "".join(
        f"<tr><td>{html.escape(lbl)}</td><td><i style='background:{cl}'></i>{cl}</td>"
        f"<td>{rl:.2f}:1</td><td><i style='background:{cd}'></i>{cd}</td><td>{rd:.2f}:1</td></tr>"
        for lbl, cl, rl, cd, rd in contrast_rows(cid)
    )
    mine = [WILD / f"{cid}.svg", *WILD.glob(f"{cid}-*.svg")]
    files = " · ".join(f"{p.name} {size_kb(p)}" for p in sorted(mine))
    table = (
        f"<table><tr><th>colour</th><th>on #FFFFFF</th><th></th><th>on #0D1117</th>"
        f"<th></th></tr>{crows}</table><p class=files>{html.escape(files)}</p>"
    )
    motion = ""
    if frames:
        imgs = "".join(
            f'<figure><img src="{pathlib.Path(f).as_uri()}" width="256" '
            f'height="128"><figcaption>{t}</figcaption></figure>'
            for f, t in zip(frames, ("0.2 s", "0.8 s", "1.05 s", "1.4 s", "2.1 s"), strict=True)
        )
        motion = (
            f'<div class="motion"><h3>Motion: pointer-motion.svg, 2.4 s loop, '
            f"SMIL, {size_kb(WILD / 'pointer-motion.svg')}</h3><div class=fr>{imgs}</div>"
            f"<p>The pointer reaches the last copy, splits into two heads at the click, "
            f"and the 1 doubles in pink: one copy, two orders.</p></div>"
        )
    return (
        f"<section><h2><span class=rk>#{rank}</span> {html.escape(title)}</h2>"
        f"<p class=line>{html.escape(line)}</p>"
        f'<div class="row">{bigs}<div class="col">{red_row(INK_LIGHT, "")}'
        f"{red_row(INK_DARK, 'dk')}{table}</div></div>"
        f'<div class="row">{lockups}</div><div class="row">{soc}{term}</div>{motion}'
        f"</section>"
    )


def sheet2(fonts: dict[str, str], frames: list[str]) -> str:
    secs = "".join(
        section(i + 1, cid, t, line, fonts, frames if cid == MOTION_FOR else [])
        for i, (cid, t, line) in enumerate(RANKED)
    )
    css = f"""{fonts["css"]}
*{{box-sizing:border-box}} body{{margin:0;padding:28px;width:1800px;background:#E9EBEE;
color:{INK_LIGHT};font:14px/1.4 system-ui,sans-serif}}
h1{{margin:0;font-size:26px}} .lead{{margin:4px 0 18px;color:{MUTED_LIGHT};max-width:1500px}}
section{{background:#F6F7F9;border-radius:12px;padding:18px;margin-bottom:22px}}
h2{{margin:0;font-size:22px}} .rk{{color:{MUTED_LIGHT}}} .line{{margin:4px 0 12px;max-width:1500px}}
.row{{display:flex;gap:14px;margin-top:12px;align-items:stretch}}
.big{{width:360px;height:360px;background:{BG_LIGHT};border-radius:10px;display:grid;place-items:center}}
.dk{{background:{BG_DARK}!important;color:{INK_DARK}}}
.col{{display:flex;flex-direction:column;gap:10px;flex:1}}
.red{{display:flex;gap:18px;align-items:flex-end;background:{BG_LIGHT};border-radius:10px;
padding:12px 16px}}
figure{{margin:0;display:flex;flex-direction:column;align-items:center;gap:4px}}
figcaption{{font-size:11px;color:{MUTED_LIGHT}}} .dk figcaption{{color:{MUTED_DARK}}}
canvas.z{{width:64px;height:64px;image-rendering:pixelated;outline:1px dashed #9AA1A9}}
.av{{width:40px;height:40px;border-radius:50%;background:#fff;display:grid;place-items:center;
box-shadow:0 0 0 1px rgba(127,127,127,.4)}}
table{{border-collapse:collapse;font-size:12px;background:{BG_LIGHT};border-radius:8px}}
td,th{{padding:3px 10px;text-align:left}} td i{{display:inline-block;width:10px;height:10px;
margin-right:6px;border-radius:2px;vertical-align:-1px}}
.files{{margin:0;font-size:11px;color:{MUTED_LIGHT}}}
.lk{{flex:1;background:{BG_LIGHT};border-radius:10px;padding:26px;display:grid;place-items:center}}
.soc{{flex:none}} .soc img{{border-radius:8px;outline:1px solid #D0D4D9}}
.term{{flex:1;background:#0D1117;border-radius:10px;overflow:hidden}}
.bar{{display:flex;gap:6px;align-items:center;padding:8px 12px;background:#1B2029;
color:{MUTED_DARK};font-size:11px}}
.bar i{{width:10px;height:10px;border-radius:50%;background:#3A414C}}
.bar span{{margin-left:8px}}
pre{{margin:0;padding:12px 16px;color:{INK_DARK};font:16.6667px/22px 'JetBrains Mono',monospace;
white-space:pre}}
pre b{{font-weight:700}} .pr{{color:{MUTED_DARK}}} .fail{{color:#FF7A9C;font-weight:700}}
.motion{{margin-top:12px;background:{BG_LIGHT};border-radius:10px;padding:12px 16px}}
.motion h3{{margin:0 0 8px;font-size:15px}} .fr{{display:flex;gap:12px}}
.fr img{{outline:1px solid #E1E4E8}} .motion p{{margin:8px 0 0}}
"""
    lead = (
        "The four survivors, ranked. Each: the big mark on light and dark; the reduced mark "
        "at 64, 32 and 16 px, the 16 px render zoomed 4× with hard pixels, one colour, and a "
        "40 px avatar circle; the lockup; a 1280 × 640 social preview mock; the CLI banner "
        "as the terminal prints it (half-block characters, rendered in JetBrains Mono; the "
        "Atkinson Mono web subset has no block characters). Contrast is measured, not "
        "estimated."
    )
    js = """(async()=>{for(const c of document.querySelectorAll('canvas.z')){const i=new Image();
i.src=c.dataset.src;await i.decode();const x=c.getContext('2d');x.fillStyle=c.dataset.bg;
x.fillRect(0,0,16,16);x.drawImage(i,0,0,16,16);}await document.fonts.ready;
document.body.dataset.ready='1';})();"""
    return (
        f'<!doctype html><meta charset="utf-8"><style>{css}</style>'
        f"<h1>writeskew · wild round · sheet 2</h1><p class=lead>{html.escape(lead)}</p>"
        f"{secs}<script>{js}</script>"
    )


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--next-regular", required=True, help="Atkinson Hyperlegible Next 400 woff")
    ap.add_argument("--mono", required=True, help="Atkinson Hyperlegible Mono 400 woff")
    a = ap.parse_args()
    css = (
        f"@font-face{{font-family:'AHN';src:url('{pathlib.Path(a.next_regular).resolve().as_uri()}')}}"
        f"@font-face{{font-family:'AHM';src:url('{pathlib.Path(a.mono).resolve().as_uri()}')}}"
    )
    fonts = {"css": css}
    with tempfile.TemporaryDirectory() as tmp:
        t = pathlib.Path(tmp)
        for cid, _, _ in RANKED:
            lk, _, _ = lockup(cid)
            (WILD / f"{cid}-lockup.svg").write_text(lk, encoding="utf-8")
            page = t / f"social-{cid}.html"
            page.write_text(social_html(cid, fonts), encoding="utf-8")
            node("page", str(page), str(WILD / f"{cid}-social.png"), "1280", "640")
        motion = WILD / "pointer-motion.svg"
        motion.write_text(pointer_motion(), encoding="utf-8")
        stage = t / "motion-stage.svg"
        stage.write_text(pointer_motion().replace("currentColor", INK_LIGHT), encoding="utf-8")
        node("frames", str(stage), str(t / "frame"), "512x256", "0.2,0.8,1.05,1.4,2.1")
        frames = [str(t / f"frame-{i}.png") for i in range(5)]
        sheet = t / "sheet2.html"
        sheet.write_text(sheet2(fonts, frames), encoding="utf-8")
        node("page", str(sheet), str(WILD / "sheet-2.png"), "1800")
    print("wrote lockups, banners, social mocks, pointer-motion.svg and sheet-2.png")


if __name__ == "__main__":
    main()
