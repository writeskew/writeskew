"""Assemble the README GIF from make.cjs frames and check its size (S5-E-01).

uv run --with pillow python design/demo/record/gif.py <frames dir> [out.gif] [fps]
"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image

LIMIT = 5 * 1024 * 1024  # GitHub shows GIFs up to 5 MB inline in a README; stay under it


def main() -> None:
    frames_dir = Path(sys.argv[1])
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).parents[1] / "readme.gif"
    fps = int(sys.argv[3]) if len(sys.argv) > 3 else 8
    paths = sorted(frames_dir.glob("f*.png"))
    first = Image.open(paths[0]).convert("RGB")
    # One shared palette from a few frames of every scene keeps the colours steady.
    sample = Image.new("RGB", (first.width, first.height * 6))
    for k, i in enumerate(range(0, len(paths), max(1, len(paths) // 6))):
        if k < 6:
            sample.paste(Image.open(paths[i]).convert("RGB"), (0, first.height * k))
    palette = sample.quantize(colors=96, method=Image.Quantize.MEDIANCUT)
    frames = [
        Image.open(p).convert("RGB").quantize(palette=palette, dither=Image.Dither.NONE)
        for p in paths
    ]
    frames[0].save(
        out,
        save_all=True,
        append_images=frames[1:],
        duration=int(1000 / fps),
        loop=0,
        optimize=True,
        disposal=1,
    )
    size = out.stat().st_size
    print(f"{out}: {len(frames)} frames, {first.width}x{first.height}, {size / 1024 / 1024:.2f} MB")
    if size > LIMIT:
        sys.exit(f"too big for a README GIF: {size} bytes > {LIMIT}")


if __name__ == "__main__":
    main()
