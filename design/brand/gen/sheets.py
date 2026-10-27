"""Build the wild-round review sheets as HTML; render them with render.mjs.

    python design/brand/gen/sheets.py sheet1 out.html
    node design/brand/gen/render.mjs page out.html design/brand/concepts/round-wild/sheet-1.png 1800

Sheet 2 is built by develop.py, which also makes the lockups, banners and mocks.
"""

from __future__ import annotations

import html
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
WILD = HERE.parent / "concepts" / "round-wild"

INK_LIGHT, INK_DARK = "#1A1D21", "#E6EDF3"
BG_LIGHT, BG_DARK = "#FFFFFF", "#0D1117"
MUTED_LIGHT, MUTED_DARK = "#5B6470", "#8A939E"

# The developed four, then the other survivors, then the kills. One line each.
VERDICTS = {
    "pointer": (
        "develop",
        "Developed: strange, simple silhouette that is still a cursor at 16 px.",
    ),
    "seen1": ("develop", "Developed: the only mark drawn from the real race, and it shows the 1."),
    "overprint": (
        "develop",
        "Developed: the bug happens inside the name itself, and it still reads.",
    ),
    "fork": ("develop", "Developed: the impossible end state as an object: 1 block, 2 prongs."),
    "torn": ("survive", "Survives, not developed: the overprint says the same bug more exactly."),
    "carets": ("survive", "Survives, not developed: at 32 px it reads as a text-field icon."),
    "forks": (
        "survive",
        "Survives, not developed: good pun, but it looks like a food-delivery app.",
    ),
    "crate": ("kill", "Killed: reads as a stock 3D-cube icon; the impossible edge is too subtle."),
    "braid": ("kill", "Killed: real data, but it reads as hair at 256 px and noise at 32 px."),
    "boxes": ("kill", "Killed: two overlapping squares, the copy icon every app already has."),
    "braille": ("kill", "Killed: a scatter plot, not a mark. The Braille plot stays a CLI idea."),
    "worm": ("kill", "Killed: reads as a horseshoe magnet before it reads as a worm."),
    "hands": ("kill", "Killed: no silhouette; at 32 px it is a plus sign or a plug."),
    "checks": ("kill", "Killed: reads as WhatsApp's double tick, and as a W."),
}
ORDER = [
    "pointer",
    "seen1",
    "overprint",
    "fork",
    "torn",
    "carets",
    "forks",
    "crate",
    "braid",
    "boxes",
    "braille",
    "worm",
    "hands",
    "checks",
]

_uid = 0


def inline(name: str, w: float, h: float, ink: str) -> str:
    """Inline an SVG file with a fixed size, a text colour, and unique ids."""
    global _uid
    _uid += 1
    s = (WILD / name).read_text(encoding="utf-8")
    s = re.sub(r"<title>.*?</title>", "", s, flags=re.S)
    s = s.replace('id="', f'id="u{_uid}').replace("url(#", f"url(#u{_uid}")
    style = f'style="color:{ink};display:block"'
    return s.replace("<svg ", f'<svg width="{w:.1f}" height="{h:.1f}" {style} ', 1)


def fit(box: list[float], limit_w: float, limit_h: float) -> tuple[float, float]:
    bw, bh = box
    k = min(limit_w / bw, limit_h / bh)
    return bw * k, bh * k


def sheet1() -> str:
    index = {c["id"]: c for c in json.loads((WILD / "index.json").read_text())}
    race = json.loads((HERE / "data" / "race.json").read_text())
    tiles = []
    for cid in ORDER:
        c = index[cid]
        kind, verdict = VERDICTS[cid]
        wide = c["box"][0] > c["box"][1] * 1.5
        bw, bh = fit(c["box"], 400 if wide else 256, 256)
        big = inline(f"{cid}.svg", bw, bh, INK_LIGHT)
        smalls = "".join(
            f'<div class="sm {cls}">{inline(f"{cid}{suf}", 32, 32, ink)}</div>'
            for suf, cls, ink in (
                ("-small.svg", "", INK_LIGHT),
                ("-small-mono.svg", "", INK_LIGHT),
                ("-small.svg", "dk", INK_DARK),
                ("-small-mono.svg", "dk", INK_DARK),
            )
        )
        note = " (shown 400 px wide)" if wide else ""
        tiles.append(
            f'<div class="tile {kind}"><div class="hd"><span class="ter">'
            f"{html.escape(c['territory'])}</span><b>{html.escape(c['title'])}</b></div>"
            f'<p class="idea">{html.escape(c["idea"])}</p>'
            f'<div class="big">{big}</div><div class="cap">256 px{note} · reduced at 32 px: '
            f'colour, one colour, on light and dark</div><div class="smalls">{smalls}</div>'
            f'<div class="verdict">{html.escape(verdict)}</div></div>'
        )
    lead = (
        f"14 thumbnails: 6 territories × 2, plus 2 wildcards. Seven are killed. The race data "
        f"is real: burst {race['burst']} of a spike gate run on the planted bookshop, "
        f"{race['stock']} copy in stock, {race['orders']} orders "
        f"(reads {race['reads_before_first_commit']} before the first commit)."
    )
    css = f"""
*{{box-sizing:border-box}} body{{margin:0;padding:28px;width:1800px;background:#E9EBEE;
color:{INK_LIGHT};font:14px/1.4 system-ui,sans-serif}}
h1{{margin:0;font-size:26px}} .lead{{margin:4px 0 20px;color:{MUTED_LIGHT};max-width:1500px}}
.grid{{display:grid;grid-template-columns:repeat(4,1fr);gap:14px}}
.tile{{background:{BG_LIGHT};border-radius:10px;padding:14px;display:flex;flex-direction:column;
gap:8px;border:2px solid transparent}}
.tile.develop{{border-color:#1F7A4D}} .tile.kill .big,.tile.kill .smalls{{opacity:.45}}
.hd{{display:flex;gap:8px;align-items:baseline}} .hd b{{font-size:17px}}
.ter{{font-size:11px;text-transform:uppercase;letter-spacing:.04em;color:{MUTED_LIGHT}}}
.idea{{margin:0;min-height:60px;font-size:13px}}
.big{{height:262px;display:grid;place-items:center}}
.cap{{font-size:11px;color:{MUTED_LIGHT}}}
.smalls{{display:flex;gap:8px}} .sm{{padding:6px;border-radius:6px;background:{BG_LIGHT};
outline:1px solid #E1E4E8}} .sm.dk{{background:{BG_DARK};outline:none}}
.verdict{{margin-top:auto;font-size:13px;font-weight:600;padding:8px 10px;border-radius:6px}}
.develop .verdict{{background:#E3F4EA;color:#14532D}}
.survive .verdict{{background:#EEF1F4;color:#1A1D21}}
.kill .verdict{{background:#FBE7EE;color:#8A1538}}
"""
    return (
        f'<!doctype html><meta charset="utf-8"><style>{css}</style>'
        f"<h1>writeskew · wild round · sheet 1</h1><p class=lead>{html.escape(lead)}</p>"
        f'<div class="grid">{"".join(tiles)}</div>'
        "<script>document.body.dataset.ready='1'</script>"
    )


if __name__ == "__main__":
    which, out = sys.argv[1], sys.argv[2]
    pages = {"sheet1": sheet1}
    pathlib.Path(out).write_text(pages[which](), encoding="utf-8")
