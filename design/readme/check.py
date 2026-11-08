"""Check the README's how-it-works pictures (task S1-E-04). Standard library only.

    uv run python design/readme/check.py

Fails (exit 1) when a picture is 30 KB or more, is not valid XML, refers to anything outside
itself, uses a colour that is not a token of its theme, has text smaller than the minimum,
uses a colour pair below its WCAG 2.1 minimum, or when the README's alt text and the
pictures' <title> differ.
"""

from __future__ import annotations

import pathlib
import re
import sys
import xml.etree.ElementTree as ET

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
TOKENS = ROOT / "design" / "tokens.css"
README = ROOT / "README.md"
NS = "{http://www.w3.org/2000/svg}"

LIMIT = 30 * 1024
PHONE = 343  # the README column on a 375 px wide phone, in CSS px
MIN_PHONE_PX = 12.0  # smallest text, as rendered on that phone

# Every pair the picture uses. Graphics and large text need 3:1, normal text 4.5:1.
PAIRS = [
    ("ink", "paper", 4.5, "headline, labels, numbers"),
    ("ink-muted", "paper", 4.5, "captions"),
    ("ink-muted", "paper-sunken", 4.5, "caption inside the track"),
    ("ink", "paper-sunken", 4.5, "label inside the track"),
    ("ink-subtle", "paper", 4.5, "the time key"),
    ("on-solid", "failure-solid", 4.5, "the verdict badge"),
    ("buyer-a", "paper-sunken", 3.0, "request cells"),
    ("buyer-b", "paper-sunken", 3.0, "request cells"),
    ("buyer-a-tint", "paper-sunken", 3.0, "request cells"),
    ("buyer-b-tint", "paper-sunken", 3.0, "request cells"),
    ("failure", "paper", 3.0, "extra order cells"),
    ("ink", "paper", 3.0, "order cells"),
    ("rule-strong", "paper", 3.0, "the bracket"),
]


def tokens(theme: str) -> dict[str, str]:
    css = TOKENS.read_text()
    light, dark = r":root\s*\{(.*?)\n\}", r':root\[data-theme="dark"\]\s*\{(.*?)\n\}'
    pattern = light if theme == "light" else dark
    body = re.search(pattern, css, re.S)
    assert body
    return {k: v.upper() for k, v in re.findall(r"--([a-z-]+):\s*(#[0-9A-Fa-f]{6})", body.group(1))}


def luminance(hex_colour: str) -> float:
    def channel(c: int) -> float:
        s = c / 255
        return s / 12.92 if s <= 0.04045 else ((s + 0.055) / 1.055) ** 2.4

    r, g, b = (int(hex_colour[i : i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def ratio(a: str, b: str) -> float:
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def alt_text() -> str:
    m = re.search(r'<img src="design/readme/how-it-works\.svg" alt="([^"]+)"', README.read_text())
    return m.group(1) if m else ""


def check(path: pathlib.Path, theme: str) -> list[str]:
    errors: list[str] = []
    raw = path.read_bytes()
    t = tokens(theme)
    name = path.name

    if len(raw) >= LIMIT:
        errors.append(f"{name}: {len(raw):,} bytes, limit {LIMIT:,}")
    root = ET.fromstring(raw)
    width = float(root.get("viewBox", "0 0 0 0").split()[2])

    for el in root.iter():
        for attr in ("href", "{http://www.w3.org/1999/xlink}href", "src"):
            ref = el.get(attr)
            if ref is not None and not ref.startswith("#"):
                errors.append(f"{name}: outside reference {ref!r}")
        for attr in ("fill", "stroke", "clip-path"):
            v = el.get(attr, "")
            if v.startswith("url(") and not v.startswith("url(#"):
                errors.append(f"{name}: outside reference {v!r}")
        if el.tag in (NS + "text", NS + "style", NS + "image", NS + "foreignObject", NS + "script"):
            errors.append(f"{name}: unexpected <{el.tag.removeprefix(NS)}>")

    used = {c.upper() for c in re.findall(rb"#[0-9A-Fa-f]{6}\b", raw) for c in [c.decode()]}
    stray = used - set(t.values())
    if stray:
        errors.append(f"{name}: colours that are not {theme} tokens: {sorted(stray)}")

    scales = [float(s) for s in re.findall(rb"scale\(([0-9.]+)\)", raw)]
    smallest = min(scales) * 1000  # glyphs are in 1000-unit font space
    on_phone = smallest * PHONE / width
    if on_phone < MIN_PHONE_PX:
        errors.append(f"{name}: smallest text {on_phone:.1f} px on a phone, minimum {MIN_PHONE_PX}")

    for fg, bg, need, use in PAIRS:
        r = ratio(t[fg], t[bg])
        if r < need:
            errors.append(f"{name}: {fg} on {bg} ({use}) is {r:.2f}:1, needs {need}:1")

    title = root.find(NS + "title")
    if title is None or title.text != alt_text():
        errors.append(f"{name}: <title> differs from the README alt text")

    if not errors:
        print(
            f"OK {name}: {len(raw):,} bytes, smallest text {smallest:.0f} units = "
            f"{on_phone:.1f} px on a {PHONE} px phone, {len(PAIRS)} colour pairs pass"
        )
    return errors


def main() -> int:
    alt = alt_text()
    errors = [] if alt.endswith(".") and alt[0].isupper() else ["README alt text is not a sentence"]
    errors += check(HERE / "how-it-works.svg", "light")
    errors += check(HERE / "how-it-works-dark.svg", "dark")
    for e in errors:
        print("FAIL", e)
    if not errors:
        print(f'OK alt text, {len(alt.split())} words: "{alt}"')
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
