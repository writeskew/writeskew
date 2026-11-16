"""Self-host the Atkinson Hyperlegible subset for the landing page (task S3-E-01).

    uv run --with fonttools --with brotli python site/fonts.py \\
        --next <dir with @fontsource/atkinson-hyperlegible-next files> \\
        --mono <dir with @fontsource/atkinson-hyperlegible-mono files> \\
        --license <the package's LICENSE file>

Takes the Latin woff2 files, keeps printable ASCII and the few symbols the page uses, and
writes them to site/fonts/ with the OFL text next to them. The page makes no request to a
font CDN, and it still reads well on the system stack if these files are missing.
"""

from __future__ import annotations

import argparse
import io
import shutil
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont

OUT = Path(__file__).resolve().parent / "fonts"
# Printable ASCII, then: nbsp · – — ' ' " " … − ×  (→, ≥ and µ are not in the Latin files)
TEXT = [*range(0x20, 0x7F), 0xA0, 0xB7, 0x2013, 0x2014, 0x2018, 0x2019, 0x201C, 0x201D, 0x2026]
TEXT += [0x2212, 0xD7]
FAMILIES = {
    "next": ("atkinson-hyperlegible-next", (400, 700, 800)),
    "mono": ("atkinson-hyperlegible-mono", (400, 700)),
}


def cut(path: Path) -> tuple[bytes, list[int]]:
    """Return the subset as woff2, and the codepoints of TEXT that the font lacks."""
    font = TTFont(path, recalcTimestamp=False)
    missing = sorted(set(TEXT) - set(font.getBestCmap()))
    options = subset.Options()
    options.flavor = "woff2"
    options.layout_features = ["kern", "tnum", "ccmp", "locl", "mark", "mkmk"]
    options.name_IDs = [0, 1, 2, 13, 14]
    options.notdef_outline = True
    tool = subset.Subsetter(options)
    tool.populate(unicodes=TEXT)
    tool.subset(font)
    font.flavor = "woff2"
    out = io.BytesIO()
    font.save(out)
    return out.getvalue(), missing


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--next", required=True, type=Path, dest="next_dir")
    parser.add_argument("--mono", required=True, type=Path, dest="mono_dir")
    parser.add_argument("--license", required=True, type=Path)
    args = parser.parse_args()
    dirs = {"next": args.next_dir, "mono": args.mono_dir}
    OUT.mkdir(exist_ok=True)
    total = 0
    for key, (stem, weights) in FAMILIES.items():
        for weight in weights:
            data, missing = cut(dirs[key] / f"{stem}-latin-{weight}-normal.woff2")
            (OUT / f"{key}-{weight}.woff2").write_bytes(data)
            total += len(data)
            print(f"{key}-{weight}.woff2: {len(data)} bytes, missing {[hex(c) for c in missing]}")
    shutil.copyfile(args.license, OUT / "OFL.txt")
    print(f"total {total} bytes of woff2")


if __name__ == "__main__":
    main()
