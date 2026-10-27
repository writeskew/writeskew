# writeskew brand

**Status: v1, final.** Mark chosen on 27 October 2026 after six concept rounds (the record is in [`brand/concepts/`](brand/concepts/)). Owner: Javeria (lane E). Every file named here is made by [`brand/gen/final.py`](brand/gen/final.py). Do not edit the SVGs by hand; change the generator and run it again.

## The idea

**Two writes, one cell, the cell breaks.**

1. Two requests write the same row at the same moment. In the mark, the e and the s share one stroke: both letters claim it.
2. The row is a cell. The mark sits in a rounded-square cell, like a cell in a database table.
3. The collision drives a wedge through the edge of the cell. The wedge is the failure: the thing writeskew finds.

## The mark

| Light background | Dark background | One colour |
|---|---|---|
| <img src="brand/mark.svg" width="96" alt="writeskew mark"> | <img src="brand/mark-dark.svg" width="96" alt="writeskew mark, dark variant"> | <img src="brand/mark-mono.svg" width="96" alt="writeskew mark, one colour"> |
| [`brand/mark.svg`](brand/mark.svg) | [`brand/mark-dark.svg`](brand/mark-dark.svg) | [`brand/mark-mono.svg`](brand/mark-mono.svg) (`currentColor`) |

- The letters are the real e and s of Atkinson Hyperlegible Next ExtraBold (SIL OFL), joined with boolean path operations. The s starts 390 font units after the e, so the s's left stroke is also the e's right side.
- The cell is a rounded square. Its corner radius is one fifth of its side.
- The wedge comes from above the cell, breaks its top edge and stops in the join of the e and the s. A gap separates the wedge from the cell and from the letters.
- In the one-colour version, the letters and the wedge are knocked out of the cell. The break is a gap, never a blob.
- Use the dark variant on dark backgrounds: the light cell (`#E6EDF3`) keeps the shape. The light-theme cell on `#0D1117` is only 1.12:1.

## Lockups

### Primary lockup: use it by default

<img src="brand/lockup.svg" height="48" alt="writeskew primary lockup">

Files: [`brand/lockup.svg`](brand/lockup.svg), [`brand/lockup-dark.svg`](brand/lockup-dark.svg), [`brand/lockup-mono.svg`](brand/lockup-mono.svg) (`currentColor`).

- The tile, then "writeskew" in plain ink (Atkinson Hyperlegible Next ExtraBold, converted to paths). No box round the word, and no collision in the word: the tile carries it.
- Use it in the README, the docs header, the site header, slides and anywhere else.

Spacing rule, measured from the font (x-height = 496 units; the lockup is 5961 × 901 units):

| Measure | Rule | At 48 px height |
|---|---|---|
| Tile side | 1.7 × x-height (0.936 of the lockup height) | 44.9 px |
| Tile position | Its top is level with the top of the k; its bottom is 135 units below the baseline | |
| Gap, tile to the first letter | 0.55 × x-height (0.324 × tile side) | 14.5 px |
| Wedge above the tile | 0.056 × tile side | 2.5 px |
| Word x-height | 0.55 of the lockup height | 26.4 px |
| Width | 6.6 × height | 317.5 px |

### Statement lockup: large sizes only

<img src="brand/lockup-statement.svg" width="400" alt="writeskew statement lockup">

Files: [`brand/lockup-statement.svg`](brand/lockup-statement.svg), [`brand/lockup-statement-dark.svg`](brand/lockup-statement-dark.svg).

- The whole word sits inside one cell, and the wedge breaks the cell's top border into the join of the e and the s.
- Use it only at large sizes: the social preview, the OG image, the landing page hero and the CLI banner. Minimum width: 400 px. Smaller than that, use the primary lockup.
- It has more space inside the cell than the concept on the colour-round sheet (160 units instead of 80), because it is now only used large.

## Clear space

<img src="brand/guide/clear-space.svg" width="360" alt="Clear space round the primary lockup">

Keep a clear space of **one quarter of the tile side** on every side of the mark and of both lockups. Measure it from the tile, from the top of the wedge and from the ends of the word. The tinted squares in the picture are one unit. For the primary lockup, the unit is 0.234 × the lockup height (11.2 px at 48 px).

## Minimum sizes

| Asset | Use at | Notes |
|---|---|---|
| [`brand/mark-16.svg`](brand/mark-16.svg) | 16 to 31 px | Hinted: key edges snap to the 16 px grid. Follows the viewer's colour scheme. |
| [`brand/mark-32.svg`](brand/mark-32.svg) | 32 to 47 px | Hinted to the 32 px grid. Follows the viewer's colour scheme. |
| `brand/mark.svg`, `mark-dark.svg`, `mark-mono.svg` | 48 px and up | Not hinted. |
| Primary lockup | 32 px high and up | Below 32 px, use the mark alone. |
| Statement lockup | 400 px wide and up | |

The smallest size of the mark is 16 px. Do not show it smaller.

## Colour

Colour has three jobs: buyer A, buyer B and failure. Everything else is ink.

| Name | Hex | Job in the mark |
|---|---|---|
| Ink, light theme | `#1A1D21` | The cell, the word, all text |
| Ink, dark theme | `#E6EDF3` | The cell, the word, all text |
| Buyer A, magenta | `#C2259E` | The first write: the e |
| Buyer B, orange | `#D4670A` | The second write: the s |
| Failure, crimson | `#D93D57` | The break: the wedge |

Why these three: magenta and orange are the two riso ink plates; printed over each other they make red, so the failure colour is what the two writes make together. There is no blue, so the mark stays out of the Google and link-blue family. Crimson leans to rose so colour-blind readers can tell it from the orange.

### Measured contrast

WCAG 2.1 ratios, computed from the hex values with `design/brand/gen/develop.py` (`ratio`), not estimated. Graphics and large text need 3:1; normal text needs 4.5:1.

| Colour | On `#FFFFFF` | On `#0D1117` | On the light-theme cell `#1A1D21` | On the dark-theme cell `#E6EDF3` |
|---|---|---|---|---|
| Ink `#1A1D21` | **16.91** | 1.12 | — | 14.31 |
| Ink `#E6EDF3` | 1.18 | **16.02** | 14.31 | — |
| Buyer A `#C2259E` | 5.18 | 3.65 | 3.26 | 4.39 |
| Buyer B `#D4670A` | 3.66 | 5.18 | 4.63 | 3.09 |
| Failure `#D93D57` | 4.42 | 4.29 | 3.83 | 3.74 |

Every place a brand colour touches in the mark passes 3:1: the letters on their cell (3.09 to 4.63) and the wedge on the page (4.29 and 4.42). In the statement lockup, the e and the s sit on the page (3.65 to 5.18).

### Rule: no brand colour for small text

| Colour | Graphics and large text (≥ 3:1) | Normal text (≥ 4.5:1) |
|---|---|---|
| Ink | Pass on its own background | Pass on its own background |
| Buyer A `#C2259E` | Pass on both backgrounds | Pass on white (5.18), **fail on dark** (3.65) |
| Buyer B `#D4670A` | Pass on both backgrounds | **Fail on white** (3.66), pass on dark (5.18) |
| Failure `#D93D57` | Pass on both backgrounds | **Fail on both** (4.42 and 4.29) |

- **Do not use buyer A, buyer B or failure for normal text**, on any background. This includes body text, labels, links, table cells and code. Use ink. One rule for both themes is safer than a rule per colour.
- The brand colours are for the mark, for large type, and for graphics such as the timeline lanes in the report. "Large text" in WCAG 2.1 is at least 24 px regular or 18.66 px bold.
- Never let colour alone carry meaning (brief, principle 2). Every coloured lane or failure also has a label.

## Do and don't

**Do** use the files as they are, pick the light or dark file for the background, and keep the clear space.

| Don't stretch or squash | Don't recolour the letters |
|---|---|
| <img src="brand/guide/dont-stretch.svg" width="300" alt="Wrong: the lockup stretched"> | <img src="brand/guide/dont-recolour.svg" width="220" alt="Wrong: the letters in other colours"> |
| Scale the width and the height together. | The e is buyer A and the s is buyer B, always. |

| Don't put a box round the primary wordmark | Never show the mark without its break |
|---|---|
| <img src="brand/guide/dont-box.svg" width="220" alt="Wrong: a box round the word"> | <img src="brand/guide/dont-no-break.svg" width="220" alt="Wrong: the cell without the wedge"> |
| Only the statement lockup has a cell round the word, and only at large sizes. | The break is the idea. A cell without its wedge is just two letters. |

Also do not: rebuild the mark or the word from a font (use the files: they are paths), add the collision to the word in the primary lockup, add effects (shadows, gradients, outlines), or put the mark on a background where the cell has less than 3:1.

## Motion

[`brand/motion.svg`](brand/motion.svg): about 2 seconds, plays once. The e and the s come in from the two sides of the cell, collide at 1 second, and the wedge breaks the cell's edge. It is CSS animation inside the SVG, so it runs in an `<img>` (README, landing page). With `prefers-reduced-motion`, or in a viewer that does not run CSS, it shows only the finished mark; the finished mark is also the last frame. The cell follows the viewer's colour scheme.

## Assets

| File | Size | Use |
|---|---|---|
| [`brand/github-avatar.png`](brand/github-avatar.png) | 500 × 500 | GitHub org avatar, Linear workspace logo, Notion icon. White background (works in GitHub's light and dark themes); the mark stays inside 90 % of the radius of a circle crop. |
| [`brand/github-social-preview.png`](brand/github-social-preview.png) | 1280 × 640 | Repository social preview. Statement lockup and the line "Find the race conditions your tests can't." The content is in the middle, away from the edges. |
| [`brand/og-image.png`](brand/og-image.png) | 1200 × 630 | Open Graph image for the site. The same design. |
| [`brand/cli-banner.txt`](brand/cli-banner.txt), [`brand/cli-banner.ansi`](brand/cli-banner.ansi) | 76 × 10 cells | The statement lockup in half blocks. In the `.ansi` file, ink uses the terminal's own text colour (so it works on dark and light terminals); the brand colours are 24-bit. Tested in JetBrains Mono. Not wired into the CLI yet (lane D). |
| [`../site/favicon.svg`](../site/favicon.svg) | 16 × 16 grid | Follows `prefers-color-scheme`: dark cell in light mode, light cell in dark mode. |
| [`../site/favicon.ico`](../site/favicon.ico) | 16 and 32 | For old browsers. The light-theme mark. |
| [`../site/favicon-32.png`](../site/favicon-32.png) | 32 × 32 | Transparent background. |
| [`../site/apple-touch-icon.png`](../site/apple-touch-icon.png) | 180 × 180 | No transparency: white background, like the avatar. |

## For Javeria: design tokens

These brand colours (the five hex values in [Colour](#colour)) are the input for `design/tokens.css` in task S1-E-01. That file is yours: it was not created with these assets.

## How the files are made

[`brand/gen/README.md`](brand/gen/README.md) lists every script and the order to run them. The final assets come from `final.py`; `final_sheet.py` renders the checks (favicon in a browser tab, avatar in a GitHub org header, README header, terminal) into [`brand/concepts/final-review/sheet.png`](brand/concepts/final-review/sheet.png).
