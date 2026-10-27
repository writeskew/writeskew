# writeskew brand

**Status: working draft.** The mark is not chosen yet. The current candidates are in [`brand/concepts/round-d1/`](brand/concepts/round-d1/). This file holds only the rules that are already fixed. The final version (mark, clear space, minimum size, do and don't) comes with the final assets in task S3-E-03.

## Colours

Colour has three jobs: buyer A, buyer B and failure. Everything else is ink.

| Name | Hex | Job | On `#FFFFFF` | On `#0D1117` |
|---|---|---|---|---|
| Ink (light theme) | `#1A1D21` | Text, neutral parts of the mark | 16.91:1 | — |
| Ink (dark theme) | `#E6EDF3` | Text, neutral parts of the mark | — | 16.02:1 |
| Buyer A | `#3574E0` | The first request, or the first writer | 4.44:1 | 4.26:1 |
| Buyer B | `#B26A00` | The second request, or the second writer | 4.24:1 | 4.46:1 |
| Failure | `#D6336C` | The collision, the corrupted data | 4.62:1 | 4.10:1 |

Ratios use the WCAG 2.1 formula. They were computed from the hex values by `design/brand/gen/develop.py` (`ratio`), not estimated.

### What each colour may be used for

| Colour | Graphics and large text (≥ 3:1) | Normal text (≥ 4.5:1) |
|---|---|---|
| Ink | Pass on both backgrounds | Pass on both backgrounds |
| Buyer A `#3574E0` | Pass on both | **Fail on both** (4.44 and 4.26) |
| Buyer B `#B26A00` | Pass on both | **Fail on both** (4.24 and 4.46) |
| Failure `#D6336C` | Pass on both | Pass on white (4.62), **fail on dark** (4.10) |

"Large text" in WCAG 2.1 is at least 24 px regular or 18.66 px bold.

### Rule: no brand colour for small text

- **Do not use buyer A, buyer B or failure for normal text**, on any background. This includes body text, labels, links, table cells and code. Use ink.
- Failure passes 4.5:1 on white only. To keep one rule for both themes, it is not used for small text either.
- The brand colours are for the mark, for large type, and for graphics such as the timeline lanes in the report.
- Never let colour alone carry meaning (brief, principle 2). Every coloured lane or failure also has a label.

## Wordmark sizes

The wordmark is Atkinson Hyperlegible Next ExtraBold (SIL OFL), converted to paths. It has three versions, chosen by the width it is shown at:

| Version | Width | Use |
|---|---|---|
| Large | 400 px and up | Social card, CLI banner, landing page hero |
| Medium | 120 to 400 px | README header, docs header |
| One colour | any width from 120 px | Print, one-colour contexts, places where colour is not allowed |

Below 120 px, use the icon, not the wordmark. The rule behind the medium version: the word must read as "writeskew" at 120 px with no colour (greyscale). Colour must never carry the legibility.
