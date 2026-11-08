# README picture: how it works

Task S1-E-04. The picture under the first line of the repository [README](../../README.md). It shows the idea of writeskew in one look: the same requests, one at a time and then all at once, give different results, and the difference is the bug.

| Light (GitHub light theme) | Dark (GitHub dark theme) |
|---|---|
| <img src="shots/light-720.png" width="360" alt="The light picture at desktop width"> | <img src="shots/dark-720.png" width="360" alt="The dark picture at desktop width"> |

At 343 px wide, the README column on a 375 px phone: [light](shots/light-343.png), [dark](shots/dark-343.png).

## What it says

Read it from top to bottom. Every number comes from [`tests/fixtures/finding_ws001.json`](../../tests/fixtures/finding_ws001.json), the planted bookshop:

| In the picture | From the fixture |
|---|---|
| `POST /checkout` | `route` |
| 1 copy in stock | `boundary[0].set.stock` |
| 20 buyers, 20 requests | `n` |
| 1 order, one at a time; 19 told it is sold out | `serial.metrics["orders.count"]`, and `n` minus it |
| 14 orders, all at once; 13 more orders than books | `worst_burst.metrics["orders.count"]`, and that minus the stock |

1. **One at a time.** The track is time. The 20 request cells sit one after another along it. The single order is an ink cell.
2. **All at once.** The same 20 cells, piled into one moment like a stack of cards seen from the side, over the hatched race window. The empty track to the right is the point: nothing waits.
3. **The result.** The 14 order cells line up under the 1, so the eye compares them without reading. The first is ink, like the order above it; the 13 extra ones are crimson, broken by the brand's wedge, like the broken bursts in the report.
4. **The verdict.** The "Different → bug" badge uses the report's solid failure fill.

## Rules it follows

- **Colours are tokens.** Every colour is a value from [`tokens.css`](../tokens.css) for its theme: buyer A, buyer B and their tints for the requests (in the order brand.md gives for more than two buyers), failure for the extra orders and the race window, and ink for all text. No brand colour is used for text.
- **Not colour alone.** Each part has words: the row labels, "20 requests in the same moment", "13 more orders than books" with a bracket, and the badge. The race window is hatched, not only tinted. The broken orders also carry the wedge.
- **Readable on a phone.** GitHub shows the picture about 343 px wide on a phone, so it is 720 units wide and the smallest text is 26 units: 12.4 px on the phone.
- **Same type everywhere.** The text is Atkinson Hyperlegible Next (400 and 800), drawn as outlines. Each glyph is one `<path>` in `<defs>`, placed with `<use>`, so the file stays small and needs no font. The font has no arrow, so the arrows are drawn at the font's stem weight.
- **Two files, not one.** GitHub switches the image with `<picture>` and `prefers-color-scheme`, following the reader's GitHub theme. A single SVG with a media query inside would follow the operating system instead.

## Make it again

`gen.py` reads the fixture and the tokens and writes both SVGs. Do not edit the SVGs by hand. The fonts are SIL OFL; get them with `npm pack @fontsource/atkinson-hyperlegible-next`. fontTools and uharfbuzz are build-time tools, not project dependencies.

```bash
uv run --with fonttools --with uharfbuzz python design/readme/gen.py \
    --regular atkinson-hyperlegible-next-latin-400-normal.woff \
    --heavy atkinson-hyperlegible-next-latin-800-normal.woff
uv run python design/readme/check.py
```

`check.py` (standard library only) fails when:

- a file is 30 KB or more;
- a file refers to anything outside itself;
- a file uses a colour that is not a token of its theme;
- the smallest text is under 12 px on a 343 px phone;
- a colour pair is below its WCAG minimum (4.5:1 for text, 3:1 for graphics);
- the `<title>` in the SVGs and the README's alt text differ.

Its last run:

```text
OK how-it-works.svg: 26,942 bytes, smallest text 26 units = 12.4 px on a 343 px phone, 13 colour pairs pass
OK how-it-works-dark.svg: 26,942 bytes, smallest text 26 units = 12.4 px on a 343 px phone, 13 colour pairs pass
OK alt text, 49 words: "With 1 copy in stock, 20 buyers send the same order. ..."
```

If the fixture's numbers change, run `gen.py` again and update the alt text in the README and `ALT` in `gen.py` together; `check.py` fails until they match.
