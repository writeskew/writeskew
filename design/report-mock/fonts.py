"""Embed the Atkinson Hyperlegible subset in the report mock (task S2-E-01).

    uv run --with fonttools --with brotli python design/report-mock/fonts.py \\
        --next <dir with @fontsource/atkinson-hyperlegible-next files> \\
        --mono <dir with @fontsource/atkinson-hyperlegible-mono files>

Takes the Latin woff2 files, keeps printable ASCII and the few symbols the report uses, and
writes base64 @font-face rules between the "fonts" markers in index.html. The fonts are build
inputs and are not committed. The rupee sign is in a separate small face, because it lives in
the font's Latin Extended file.
"""

from __future__ import annotations

import argparse
import base64
import io
import re
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont

PAGE = Path(__file__).resolve().parent / "index.html"
TEXT = [*range(0x20, 0x7F), 0xA0, 0xB7, 0x2013, 0x2014, 0x2018, 0x2019, 0x201C, 0x201D, 0x2026]
TEXT += [0x2212]
RUPEE = [0x20B9]
FAMILIES = {
    "next": ("Atkinson Hyperlegible Next", "atkinson-hyperlegible-next", (400, 700, 800)),
    "mono": ("Atkinson Hyperlegible Mono", "atkinson-hyperlegible-mono", (400, 700)),
}
NOTICE = (
    "/* Atkinson Hyperlegible Next and Mono, subset. Copyright 2020-2024 The Atkinson Hyperlegible"
    "\n   Next and Mono Project Authors. SIL Open Font License 1.1. */"
)


def cut(path: Path, codepoints: list[int]) -> tuple[bytes, list[int]]:
    """Return the subset as woff2, and the codepoints that the file really has."""
    font = TTFont(path, recalcTimestamp=False)
    have = sorted(set(codepoints) & set(font.getBestCmap()))
    options = subset.Options()
    options.flavor = "woff2"
    options.layout_features = ["kern", "tnum", "ccmp", "locl", "mark", "mkmk"]
    options.name_IDs = [0, 1, 2, 13, 14]
    options.notdef_outline = True
    tool = subset.Subsetter(options)
    tool.populate(unicodes=have)
    tool.subset(font)
    font.flavor = "woff2"
    out = io.BytesIO()
    font.save(out)
    return out.getvalue(), have


def unicode_range(codepoints: list[int]) -> str:
    return ",".join(f"U+{c:X}" for c in codepoints)


def face(family: str, weight: int, data: bytes, codepoints: list[int] | None) -> str:
    encoded = base64.b64encode(data).decode()
    limit = f"unicode-range:{unicode_range(codepoints)};" if codepoints else ""
    return (
        f'@font-face{{font-family:"{family}";font-weight:{weight};font-style:normal;'
        f'font-display:swap;{limit}src:url(data:font/woff2;base64,{encoded}) format("woff2")}}'
    )


def build(next_dir: Path, mono_dir: Path) -> str:
    dirs = {"next": next_dir, "mono": mono_dir}
    rules = [NOTICE]
    total = 0
    for key, (family, stem, weights) in FAMILIES.items():
        for weight in weights:
            data, have = cut(dirs[key] / f"{stem}-latin-{weight}-normal.woff2", TEXT)
            missing = sorted(set(TEXT) - set(have))
            print(f"{family} {weight}: {len(data)} bytes, missing {[hex(c) for c in missing]}")
            rules.append(face(family, weight, data, None))
            total += len(data)
            if key == "next":
                data, have = cut(dirs[key] / f"{stem}-latin-ext-{weight}-normal.woff2", RUPEE)
                print(f"  rupee: {len(data)} bytes, {'ok' if have else 'NOT IN THE FONT'}")
                if have:
                    rules.append(face(family, weight, data, have))
                    total += len(data)
    print(f"total {total} bytes of woff2")
    return "\n".join(rules)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--next", required=True, type=Path, dest="next_dir")
    parser.add_argument("--mono", required=True, type=Path, dest="mono_dir")
    args = parser.parse_args()
    css = build(args.next_dir, args.mono_dir)
    html = PAGE.read_text()
    block = f"/* fonts: begin */\n{css}\n/* fonts: end */"
    if "/* fonts: begin */" in html:
        pattern = r"/\* fonts: begin \*/.*?/\* fonts: end \*/"
        html = re.sub(pattern, lambda _: block, html, flags=re.S)
    else:
        html = html.replace("<style>\n", f"<style>\n{block}\n", 1)
    PAGE.write_text(html)


if __name__ == "__main__":
    main()
