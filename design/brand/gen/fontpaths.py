"""Turn the brand's text into SVG outlines once, so the mark generators need no font.

Shapes text with HarfBuzz (kerning) and draws the glyph outlines with fontTools, then writes
data/glyphs.json. The fonts are SIL OFL; get them from the Fontsource npm packages:

    npm pack @fontsource/atkinson-hyperlegible-next @fontsource/atkinson-hyperlegible-mono

Run (the two libraries are build-time tools, not project dependencies):

    uv run --with fonttools --with uharfbuzz python design/brand/gen/fontpaths.py \
        --next-bold atkinson-hyperlegible-next-latin-700-normal.woff \
        --next-extra atkinson-hyperlegible-next-latin-800-normal.woff \
        --mono-bold atkinson-hyperlegible-mono-latin-700-normal.woff \
        > design/brand/gen/data/glyphs.json
"""

from __future__ import annotations

import argparse
import io
import json
import sys

import uharfbuzz as hb
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

SIZE = 100.0  # every run is drawn at a 100 px font size; scale in the generators


def _num(v: float) -> str:
    return f"{v:.2f}".rstrip("0").rstrip(".")


def run(font_file: str, text: str) -> dict:
    tt = TTFont(font_file)
    tt.flavor = None
    buf = io.BytesIO()
    tt.save(buf)
    face = hb.Face(hb.Blob(buf.getvalue()))
    font = hb.Font(face)
    hbuf = hb.Buffer()
    hbuf.add_str(text)
    hbuf.guess_segment_properties()
    hb.shape(font, hbuf, {"kern": True, "liga": False})
    scale = SIZE / face.upem
    glyphset = tt.getGlyphSet()
    order = tt.getGlyphOrder()
    glyphs = []
    x = 0.0
    for ch, info, pos in zip(text, hbuf.glyph_infos, hbuf.glyph_positions, strict=True):
        pen = SVGPathPen(glyphset, ntos=_num)
        tpen = TransformPen(pen, (scale, 0, 0, -scale, 0, 0))  # y-down, baseline at 0
        glyphset[order[info.codepoint]].draw(tpen)
        glyphs.append(
            {
                "ch": ch,
                "x": round(x, 2),
                "adv": round(pos.x_advance * scale, 2),
                "d": pen.getCommands(),
            }
        )
        x += pos.x_advance * scale
    os2 = tt["OS/2"]
    return {
        "text": text,
        "size": SIZE,
        "width": round(x, 2),
        "ascent": round(tt["hhea"].ascent * scale, 2),
        "xheight": round(os2.sxHeight * scale, 2),
        "capheight": round(os2.sCapHeight * scale, 2),
        "glyphs": glyphs,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--next-bold", required=True)
    ap.add_argument("--next-extra", required=True)
    ap.add_argument("--mono-bold", required=True)
    a = ap.parse_args()
    out = {
        "wordmark": run(a.next_bold, "writeskew"),
        "wordmark_extra": run(a.next_extra, "writeskew"),
        "one": run(a.next_extra, "1"),
        "es": run(a.next_extra, "es"),
        "mono_one": run(a.mono_bold, "1"),
        "mono_word": run(a.mono_bold, "writeskew"),
    }
    json.dump(out, sys.stdout, indent=1)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
