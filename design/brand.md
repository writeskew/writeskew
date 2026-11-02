# writeskew brand

**Status: v1, final.** Mark chosen on 27 October 2026 after six concept rounds (the record is in [`brand/concepts/`](brand/concepts/)). Owner: Javeria (lane E). Every file named here is made by [`brand/gen/final.py`](brand/gen/final.py). Do not edit the SVGs by hand; change the generator and run it again.

## The idea

**Two writes, one cell, the cell breaks.**

1. Two requests write the same row at the same moment. In the mark, the e and the s share one stroke: both letters claim it.
2. The row is a cell. The mark sits in a rounded-square cell, like a cell in a database table.
3. The collision drives a wedge through the edge of the cell. The wedge is the failure: the thing writeskew finds.

## The name

Write it **`writeskew`**: one word, always lower case, also at the start of a sentence and in titles. It is the name of the command, and the command is what people type.

| Right | Wrong |
|---|---|
| writeskew finds the race. | Writeskew finds the race. |
| Install writeskew | WriteSkew, Write Skew, write-skew, WRITESKEW |

"Write skew" with a space is the database anomaly the tool is named after. Use it only for the anomaly itself, in plain text, never as the product name. In a header, use the [primary lockup](#primary-lockup-use-it-by-default): the word in it is Atkinson Hyperlegible Next ExtraBold, already converted to paths. In running text the name is just text in the text font, never coloured and never in bold to stand in for the lockup.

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

## Design tokens

[`tokens.css`](tokens.css) is the one set of CSS custom properties that the HTML report, the landing page and the docs share (task S1-E-01). Direction: **Overprint**. The page is warm paper. Buyer A and buyer B are the two riso ink plates. Where their writes collide, the failure colour shows.

Link it, or paste it into the report's single file. Set `data-theme="dark"` or `data-theme="light"` on `<html>` to override the viewer's setting; without it, the page follows `prefers-color-scheme`.

### Colour roles

| Token | Light | Dark | Job |
|---|---|---|---|
| `--paper` | `#F7F4EE` | `#11100E` | The page |
| `--paper-raised` | `#FDFBF7` | `#1A1916` | Cards and panels |
| `--paper-sunken` | `#EEEAE2` | `#0A0908` | Code, inputs, the timeline track |
| `--rule` | `#DDD7CC` | `#2E2C28` | Hairlines between things. Decoration only, so it is not contrast-checked |
| `--rule-strong` | `#80786B` | `#6E6A62` | Borders that mark a boundary, the time axis, icons |
| `--ink` | `#1A1D21` | `#E6EDF3` | Text, the mark's cell. The brand inks from [Colour](#colour) |
| `--ink-muted` | `#57524A` | `#B4B0A8` | Secondary text |
| `--ink-subtle` | `#6B655B` | `#9C978E` | Captions, axis labels, placeholders |
| `--buyer-a` | `#C2259E` | `#C2259E` | Buyer A's lane and marks |
| `--buyer-b` | `#D4670A` | `#D4670A` | Buyer B's lane and marks |
| `--buyer-a-tint` | `#93237B` | `#CC5DB6` | Buyers C, E, …: a second strength of plate A (deeper on paper, lighter on dark, so it keeps 3:1) |
| `--buyer-b-tint` | `#A05210` | `#D98D4B` | Buyers D, F, … |
| `--failure` | `#D93D57` | `#D93D57` | The break: the race window, a violated metric |
| `--pass` | `#08716B` | `#2BA89C` | Fix verified, no finding |
| `--*-wash` | 8 % on paper | 20 % on paper | Backgrounds of callouts and rows. Text on a wash is ink |
| `--failure-solid`, `--pass-solid` + `--on-solid` | `#B02842`, `#08716B` + `#F7F4EE` | `#E46A80`, `#2BA89C` + `#11100E` | Badges that carry a word: "Reproduced", "Fix verified" |
| `--focus` | `#1A1D21` | `#E6EDF3` | The keyboard focus ring, drawn with `--focus-ring` (a 2 px paper gap, then 2 px ink) |

- **Pass is the only colour added to the brand's three jobs**, and only for one meaning: this finding is fixed, or this route passed. Teal stays far from the crimson for red-green colour-blind readers and from the link-blue the brand avoids.
- **Text never sits on a brand-colour fill.** It sits on paper or on a wash, in ink. The two solid fills are the exception, and they are darker (light theme) or lighter (dark theme) than the brand colour so the word on them passes 4.5:1.
- **More than two buyers**: A, B, A tint, B tint, then repeat. Every lane is labelled with its name, so the colour never has to tell 20 lanes apart.
- **Overprint**: `--overprint` is `multiply` on paper, so lane bars that cross look printed, and `normal` on dark, where multiply would darken them away. Meaning never depends on it: the race window is always painted with `--failure`, hatched with `--race-hatch`, and labelled.
- **The dark page is warm**, `#11100E`, not the `#0D1117` used in [Measured contrast](#measured-contrast). The dark mark's cell `#E6EDF3` on it is 16.09:1, and the light mark's cell `#1A1D21` on `--paper` is 15.41:1.

### Token contrast

Made by `uv run python design/contrast.py --markdown`, from the values in `tokens.css`. Run it again after any colour change; it exits 1 when a pair fails or when the two dark copies in the file differ. **Every pair passes AA in both themes.** The tightest is buyer B on `--paper-sunken` in light (3.05:1 against 3:1), so do not make the sunken paper any darker.

| Foreground | Background | Use | Needs | Light | Dark |
|---|---|---|---|---|---|
| `--ink` | `--paper` | text | 4.5:1 | 15.41 | 16.09 |
| `--ink` | `--paper-raised` | text | 4.5:1 | 16.36 | 14.88 |
| `--ink` | `--paper-sunken` | text | 4.5:1 | 14.10 | 16.84 |
| `--ink` | `--buyer-a-wash` | text | 4.5:1 | 13.66 | 13.87 |
| `--ink` | `--buyer-b-wash` | text | 4.5:1 | 14.12 | 12.77 |
| `--ink` | `--failure-wash` | text | 4.5:1 | 13.84 | 13.36 |
| `--ink` | `--pass-wash` | text | 4.5:1 | 13.84 | 12.19 |
| `--ink` | `--selection` | text | 4.5:1 | 13.66 | 13.87 |
| `--ink-muted` | `--paper` | text | 4.5:1 | 7.06 | 8.80 |
| `--ink-muted` | `--paper-raised` | text | 4.5:1 | 7.49 | 8.13 |
| `--ink-muted` | `--paper-sunken` | text | 4.5:1 | 6.46 | 9.21 |
| `--ink-muted` | `--buyer-a-wash` | text | 4.5:1 | 6.26 | 7.59 |
| `--ink-muted` | `--buyer-b-wash` | text | 4.5:1 | 6.47 | 6.98 |
| `--ink-muted` | `--failure-wash` | text | 4.5:1 | 6.34 | 7.30 |
| `--ink-muted` | `--pass-wash` | text | 4.5:1 | 6.34 | 6.66 |
| `--ink-muted` | `--selection` | text | 4.5:1 | 6.26 | 7.59 |
| `--ink-subtle` | `--paper` | text | 4.5:1 | 5.26 | 6.55 |
| `--ink-subtle` | `--paper-raised` | text | 4.5:1 | 5.59 | 6.05 |
| `--ink-subtle` | `--paper-sunken` | text | 4.5:1 | 4.81 | 6.85 |
| `--ink-subtle` | `--buyer-a-wash` | text | 4.5:1 | 4.66 | 5.64 |
| `--ink-subtle` | `--buyer-b-wash` | text | 4.5:1 | 4.82 | 5.20 |
| `--ink-subtle` | `--failure-wash` | text | 4.5:1 | 4.73 | 5.43 |
| `--ink-subtle` | `--pass-wash` | text | 4.5:1 | 4.73 | 4.96 |
| `--ink-subtle` | `--selection` | text | 4.5:1 | 4.66 | 5.64 |
| `--buyer-a` | `--paper` | graphic, large text | 3:1 | 4.72 | 3.67 |
| `--buyer-a` | `--paper-raised` | graphic, large text | 3:1 | 5.01 | 3.39 |
| `--buyer-a` | `--paper-sunken` | graphic, large text | 3:1 | 4.32 | 3.84 |
| `--buyer-b` | `--paper` | graphic, large text | 3:1 | 3.33 | 5.20 |
| `--buyer-b` | `--paper-raised` | graphic, large text | 3:1 | 3.54 | 4.81 |
| `--buyer-b` | `--paper-sunken` | graphic, large text | 3:1 | 3.05 | 5.44 |
| `--buyer-a-tint` | `--paper` | graphic, large text | 3:1 | 6.91 | 5.26 |
| `--buyer-a-tint` | `--paper-raised` | graphic, large text | 3:1 | 7.34 | 4.86 |
| `--buyer-a-tint` | `--paper-sunken` | graphic, large text | 3:1 | 6.33 | 5.50 |
| `--buyer-b-tint` | `--paper` | graphic, large text | 3:1 | 5.16 | 7.12 |
| `--buyer-b-tint` | `--paper-raised` | graphic, large text | 3:1 | 5.48 | 6.58 |
| `--buyer-b-tint` | `--paper-sunken` | graphic, large text | 3:1 | 4.72 | 7.45 |
| `--failure` | `--paper` | graphic, large text | 3:1 | 4.02 | 4.31 |
| `--failure` | `--paper-raised` | graphic, large text | 3:1 | 4.27 | 3.98 |
| `--failure` | `--paper-sunken` | graphic, large text | 3:1 | 3.68 | 4.51 |
| `--pass` | `--paper` | graphic, large text | 3:1 | 5.34 | 6.51 |
| `--pass` | `--paper-raised` | graphic, large text | 3:1 | 5.67 | 6.01 |
| `--pass` | `--paper-sunken` | graphic, large text | 3:1 | 4.88 | 6.81 |
| `--rule-strong` | `--paper` | graphic, large text | 3:1 | 3.97 | 3.53 |
| `--rule-strong` | `--paper-raised` | graphic, large text | 3:1 | 4.22 | 3.27 |
| `--rule-strong` | `--paper-sunken` | graphic, large text | 3:1 | 3.63 | 3.70 |
| `--focus` | `--paper` | graphic, large text | 3:1 | 15.41 | 16.09 |
| `--focus` | `--paper-raised` | graphic, large text | 3:1 | 16.36 | 14.88 |
| `--focus` | `--paper-sunken` | graphic, large text | 3:1 | 14.10 | 16.84 |
| `--on-solid` | `--failure-solid` | badge text: Reproduced | 4.5:1 | 5.93 | 6.04 |
| `--on-solid` | `--pass-solid` | badge text: Fix verified | 4.5:1 | 5.34 | 6.51 |
| `--buyer-a` | `--buyer-a-wash` | buyer A bar on its own wash | 3:1 | 4.19 | 3.16 |
| `--buyer-b` | `--buyer-b-wash` | buyer B bar on its own wash | 3:1 | 3.05 | 4.13 |
| `--failure` | `--failure-wash` | failure mark on its wash | 3:1 | 3.61 | 3.57 |
| `--pass` | `--pass-wash` | pass mark on its wash | 3:1 | 4.79 | 4.93 |

### Type

| Font | License | Weights | Source |
|---|---|---|---|
| **Atkinson Hyperlegible Next** (Braille Institute) | SIL Open Font License 1.1 | 200 to 800; we use 400, 500, 700, 800 | Google Fonts, or `@fontsource/atkinson-hyperlegible-next` |
| **Atkinson Hyperlegible Mono** (Braille Institute) | SIL Open Font License 1.1 | 200 to 800; we use 400 and 700 | Google Fonts, or `@fontsource/atkinson-hyperlegible-mono` |

Why these: they were drawn so that letters that are easy to confuse look different (l, I and 1; O and 0; b and d), which is what SQL, file paths and timings need. The wordmark is cut from the same family, so the name and the text belong together.

Offline: the report never loads a font from the network. It embeds a subset as a base64 `woff2` `@font-face` (task S2-E-01), or falls back to:

- `--font-sans`: `"Atkinson Hyperlegible Next", "Atkinson Hyperlegible", ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif`
- `--font-mono`: `"Atkinson Hyperlegible Mono", ui-monospace, "SF Mono", SFMono-Regular, Menlo, Consolas, "Liberation Mono", monospace`

The landing page self-hosts the `woff2` files from `site/`, so it makes no request to a font CDN either.

| Role | Family | Size | Weight | Leading | Notes |
|---|---|---|---|---|---|
| Headline number ("14 orders") | sans | `--text-display` (51 to 90 px) | 800 | `--leading-display` | `--tracking-display`, `--numeric` |
| Page title | sans | `--text-xl` (38 px) | 700 | `--leading-heading` | |
| Section title | sans | `--text-lg` (28 px) | 700 | `--leading-heading` | |
| Lead, section label | sans | `--text-md` (21 px) | 400 or 700 | `--leading-heading` | Counts as large text only in 700 |
| Body | sans | `--text-base` (16 px) | 400 | `--leading-body` | At most `--measure` (68 ch) wide |
| Label: BUYER A, RACE WINDOW | sans | `--text-xs` (13 px) | 700 | 1 | Upper case, `--tracking-label`, ink, next to the colour it names |
| SQL, file paths, commands | mono | `--text-sm` (14 px) | 400 | `--leading-code` | On `--paper-sunken` |
| Timings, counts, money | mono or sans | as the context | as the context | | Always `--numeric` (tabular), so columns line up |

The scale is a perfect fourth (× 1.333) from 16 px. 13 px is the smallest text anywhere.

### Space and shape

- Space tokens count in 4 px: `--space-4` is 16 px. The page gutter is `--gutter`: 16 px at 360 px wide, up to 40 px.
- Radius follows the mark's cell, one fifth of the height: `--radius-1` (4 px) for 20 px badges, `--radius-2` (8 px) for 40 px buttons, `--radius-3` (12 px) as the cap for cards. `--radius-cell` (20 %) is for square tiles only.
- No drop shadows. Paper lies flat: separate things with `--rule`, `--rule-strong` and space.
- Motion uses `--ease-out` and the three durations. Under `prefers-reduced-motion` every duration is 0.

### Do and don't with the tokens

| Do | Don't |
|---|---|
| Label a lane "BUYER A" in `--ink`, next to a `--buyer-a` bar. | Write "Buyer A" in magenta: brand colours fail as normal text. |
| Mark the race window with `--failure`, `--race-hatch` **and** the words "race window". | Show the failure with a red dot alone: colour must never carry meaning by itself. |
| Say "Reproduced: 9 of 10 bursts" on a `--failure-solid` badge with `--on-solid` text. | Say "92 % confident", or put text on the plain `--failure` colour (3.68 to 4.51:1). |
| Separate a panel from the page with a `--rule` line and `--space-8`. | Lift it with a drop shadow, a glow or a gradient. |

## How the files are made

[`brand/gen/README.md`](brand/gen/README.md) lists every script and the order to run them. The final assets come from `final.py`; `final_sheet.py` renders the checks (favicon in a browser tab, avatar in a GitHub org header, README header, terminal) into [`brand/concepts/final-review/sheet.png`](brand/concepts/final-review/sheet.png).
