"""Check every text and graphic pair in design/tokens.css against WCAG 2.1 AA.

Text needs 4.5:1. Graphics (lanes, marks, borders that mark a boundary, the focus ring) and
large text need 3:1. `--rule` is decoration and is not checked.

Usage:
    uv run python design/contrast.py            # check, print a summary, exit 1 on a failure
    uv run python design/contrast.py --markdown # print the table for design/brand.md

Standard library only. Exits 1 when a pair fails or when the two dark-theme copies in
tokens.css differ.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

TOKENS = Path(__file__).with_name("tokens.css")

TEXT = 4.5
GRAPHIC = 3.0

TEXT_ON = ["ink", "ink-muted", "ink-subtle"]
TEXT_BG = [
    "paper",
    "paper-raised",
    "paper-sunken",
    "buyer-a-wash",
    "buyer-b-wash",
    "failure-wash",
    "pass-wash",
    "selection",
]
GRAPHIC_ON = [
    "buyer-a",
    "buyer-b",
    "buyer-a-tint",
    "buyer-b-tint",
    "failure",
    "pass",
    "rule-strong",
    "focus",
]
GRAPHIC_BG = ["paper", "paper-raised", "paper-sunken"]

# (foreground, background, need, use)
EXTRA = [
    ("on-solid", "failure-solid", TEXT, "badge text: Reproduced"),
    ("on-solid", "pass-solid", TEXT, "badge text: Fix verified"),
    ("buyer-a", "buyer-a-wash", GRAPHIC, "buyer A bar on its own wash"),
    ("buyer-b", "buyer-b-wash", GRAPHIC, "buyer B bar on its own wash"),
    ("failure", "failure-wash", GRAPHIC, "failure mark on its wash"),
    ("pass", "pass-wash", GRAPHIC, "pass mark on its wash"),
]

DECL = re.compile(r"--([a-z0-9-]+):\s*(#[0-9A-Fa-f]{6})\s*;")


def blocks(css: str) -> tuple[str, str, str]:
    """The light block, the prefers-color-scheme dark block and the [data-theme] dark block."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    light = re.search(r"^:root\s*\{(.*?)\n\}", css, flags=re.S | re.M)
    media = re.search(r':root:not\(\[data-theme="light"\]\)\s*\{(.*?)\n  \}', css, flags=re.S)
    attr = re.search(r':root\[data-theme="dark"\]\s*\{(.*?)\n\}', css, flags=re.S)
    if not (light and media and attr):
        raise SystemExit(f"{TOKENS}: could not find the light and both dark blocks")
    return light[1], media[1], attr[1]


def colours(block: str) -> dict[str, str]:
    return {name: value.upper() for name, value in DECL.findall(block)}


def luminance(hex_: str) -> float:
    def channel(c: int) -> float:
        s = c / 255
        return s / 12.92 if s <= 0.04045 else ((s + 0.055) / 1.055) ** 2.4

    r, g, b = (int(hex_[i : i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def ratio(a: str, b: str) -> float:
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def pairs() -> list[tuple[str, str, float, str]]:
    out = [(fg, bg, TEXT, "text") for fg in TEXT_ON for bg in TEXT_BG]
    out += [(fg, bg, GRAPHIC, "graphic, large text") for fg in GRAPHIC_ON for bg in GRAPHIC_BG]
    return out + EXTRA


def rows(
    light: dict[str, str], dark: dict[str, str]
) -> list[tuple[str, str, float, str, float, float]]:
    return [
        (fg, bg, need, use, ratio(light[fg], light[bg]), ratio(dark[fg], dark[bg]))
        for fg, bg, need, use in pairs()
    ]


def markdown(table: list[tuple[str, str, float, str, float, float]]) -> str:
    lines = [
        "| Foreground | Background | Use | Needs | Light | Dark |",
        "|---|---|---|---|---|---|",
    ]
    for fg, bg, need, use, lt, dk in table:
        lines.append(f"| `--{fg}` | `--{bg}` | {use} | {need:g}:1 | {lt:.2f} | {dk:.2f} |")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--markdown", action="store_true", help="print the brand.md table")
    args = parser.parse_args()

    light_css, media_css, attr_css = blocks(TOKENS.read_text())
    light, dark, attr = colours(light_css), colours(media_css), colours(attr_css)
    problems = []
    if dark != attr:
        diff = sorted(k for k in dark.keys() | attr.keys() if dark.get(k) != attr.get(k))
        problems.append(f"the two dark blocks differ: {', '.join(diff)}")
    if light.keys() != dark.keys():
        missing = sorted(light.keys() ^ dark.keys())
        problems.append(f"light and dark name different tokens: {', '.join(missing)}")

    table = rows(light, dark)
    for fg, bg, need, _use, lt, dk in table:
        for theme, value in (("light", lt), ("dark", dk)):
            if value < need:
                problems.append(f"{theme}: --{fg} on --{bg} is {value:.2f}, needs {need:g}")

    if args.markdown:
        print(markdown(table))
    else:
        low = min(min(lt / need, dk / need) for _fg, _bg, need, _u, lt, dk in table)
        print(f"{len(table)} pairs x 2 themes checked; tightest is {low:.2f} x its minimum")
    for p in problems:
        print(f"FAIL {p}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
