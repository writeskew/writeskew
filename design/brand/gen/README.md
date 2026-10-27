# design/brand/gen/

Scripts that make every brand round in `../concepts/` and the final assets in `../` and `../../../site/`. Run them from the repo root, in this order. Each one is safe to run again.

| Step | Command | Needs | Output |
|---|---|---|---|
| 1. Capture a real race | `python design/brand/gen/capture_race.py postgres.log > design/brand/gen/data/race.json` | A PostgreSQL statement log of a `spike/gate.py` run (`log_min_duration_statement = 0`, `log_line_prefix = '%m [%p] '`) | `data/race.json` |
| 2. Font outlines | `uv run --with fonttools --with uharfbuzz python design/brand/gen/fontpaths.py ...` (see the file) | The Atkinson Hyperlegible Next and Mono `.woff` files (SIL OFL, `npm pack @fontsource/...`) | `data/glyphs.json` |
| 3. Marks | `python design/brand/gen/wild.py` | Standard library only | 4 SVGs per concept, `index.json`, two text banners |
| 4. Sheet 1 | `python design/brand/gen/sheets.py sheet1 /tmp/s1.html` then `node design/brand/gen/render.mjs page /tmp/s1.html design/brand/concepts/round-wild/sheet-1.png 1800` | Playwright + Chromium (already installed in the dev container) | `sheet-1.png` |
| 5. Develop | `python design/brand/gen/develop.py --next-regular <400.woff> --mono <mono-400.woff>` | Playwright | lockups, CLI banners, social mocks, `pointer-motion.svg`, `sheet-2.png` |
| 6. Convergence marks | `python design/brand/gen/converge.py marks` | Standard library only | `../concepts/round-final/d1-*`, `d2-*`, `d3-*` SVGs |
| 7. Convergence tests | `python design/brand/gen/converge_sheet.py --next-regular <400.woff> --github <github.svg> --notion <notion.svg>` | Playwright; the two reference icons from `npm pack simple-icons` (CC0) | banners, social previews, `round-final/sheet.png` |
| 8. D1 refinement marks | `python design/brand/gen/refine.py marks` | Standard library only | `../concepts/round-d1/` wordmarks (large, medium, one colour) and icons |
| 9. D1 refinement gates | `python design/brand/gen/refine_sheet.py` | Playwright | banners, `round-d1/sheet.png` |
| 10. Glyph round marks | `uv run --with fonttools --with skia-pathops python design/brand/gen/glyph.py --font <800.woff>` | fontTools and skia-pathops (build tools: boolean operations on the real outlines) | `../concepts/round-glyph/` glyphs, hinted 16 and 32 px icons, wordmarks; `data/glyph-metrics.json` |
| 11. Glyph round gates | `python design/brand/gen/glyph_sheet.py --icons <simple-icons>/icons` | Playwright; the simple-icons SVGs (CC0) for the era test, not committed | banners, `round-glyph/sheet.png` |
| 12. Colour round marks | `uv run --with fonttools --with skia-pathops python design/brand/gen/colour.py --font <800.woff>` | Same as step 10 | `../concepts/round-colour/` C1, C2, C3 × P1, P2 (light and dark), one-colour versions, `c2-p2-motion.svg`; `data/colour.json` |
| 13. Colour round gates | `python design/brand/gen/colour_sheet.py --icons <simple-icons>/icons` | Playwright; the simple-icons SVGs (CC0), with `slack.svg` from simple-icons 10.4.0 (later versions dropped it), not committed | banners, `round-colour/sheet.png` |

| 14. Final assets | `uv run --with fonttools --with skia-pathops python design/brand/gen/final.py --font <800.woff> --regular <400.woff>` | Same as step 10, and Playwright | `design/brand/` mark, lockups, `motion.svg` (copied from step 12), avatar, social preview, OG image, CLI banner, `guide/`; `site/` favicons; `data/final.json` |
| 15. Final checks | `python design/brand/gen/final_sheet.py --icons <simple-icons>/icons` | Playwright; `github.svg` from simple-icons (CC0) for the tab mock, not committed | `../concepts/final-review/sheet.png` |

Steps 1 and 2 are already done: `data/` holds their output, so steps 3 to 9, 11, 13 and 15 need no database and no font tools. Steps 10, 12 and 14 read the font file itself.

The race in `data/race.json` was captured on 27 October 2026 from a local copy of the planted bookshop (`racebench/apps/bookshop/planted`, 4 workers, PostgreSQL 16, N = 20, 10 bursts). Burst 3: 18 requests read stock = 1 within 9 ms, then all 18 committed an order. `data/gate.json` is the gate's own JSON for the same run. PostgreSQL logs time to the millisecond, so `capture_race.py` keeps the log line number to order events inside one millisecond.

None of these tools is a project dependency. Do not add them to `pyproject.toml`.
