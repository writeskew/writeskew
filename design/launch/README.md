# Launch visuals

Task S5-E-03. Images for the launch posts in the PRD launch plan: Reddit, X, LinkedIn, dev.to, and the IEEE CIS and college communities. Show HN gets no image. Every image leads with the real timeline from the report, as Javeria chose.

## The files

| File | Size | For | Alt text (paste it with the image) |
|---|---|---|---|
| [`x-1600x900.png`](x-1600x900.png) | 1600 × 900 | X (Twitter) post | 12 orders from 1 copy in stock. writeskew sent one burst of 20 requests to a benchmark bookshop with this race planted in it. Its report shows two of the buyers reading stock = 1 before either one saved, at app/checkout.py line 23. |
| [`linkedin-1200x627.png`](linkedin-1200x627.png) | 1200 × 627 | LinkedIn link post | Same as X. |
| [`reddit-1200x900.png`](reddit-1200x900.png) | 1200 × 900 | Reddit image post | 12 orders from 1 copy in stock. One burst of 20 requests, on a benchmark bookshop with this race planted in it. Below, writeskew's report shows two of the buyers reading stock = 1 before either one saved, at app/checkout.py line 23. |
| [`devto-1000x420.png`](devto-1000x420.png) | 1000 × 420 | dev.to cover image | writeskew: 12 orders from 1 copy in stock. One burst of 20 requests, on a benchmark bookshop with this race planted in it. On the right, the race on one time axis from writeskew's report. |
| [`square-1080x1080.png`](square-1080x1080.png) | 1080 × 1080 | LinkedIn, Instagram and WhatsApp communities | Same as Reddit. |
| [`poster-square-1080x1080.png`](poster-square-1080x1080.png) | 1080 × 1080 | Community groups, with the QR code | 12 orders from 1 copy in stock: one burst of 20 requests on a benchmark bookshop with this race planted in it, with writeskew's race timeline. A QR code opens the writeskew site. Your tests send one request at a time; writeskew sends them together. |
| [`poster-a3.pdf`](poster-a3.pdf) | A3 portrait | Printing (IEEE CIS, college notice boards) | Poster. Your tests send one request at a time; writeskew sends them together. 12 orders from 1 copy in stock: one burst of 20 requests on a benchmark bookshop with this race planted in it. Two of the buyers read stock = 1 before either one saved. The real race timeline. Find, prove, keep: it maps your routes, sends the same requests one at a time and then all at once against your real database, shows the two lines of code and writes a failing test. A QR code opens the writeskew site. Open source, Apache-2.0. |
| [`poster-a3.png`](poster-a3.png) | 1754 × 2479 | A3 preview at 150 dpi, for chats | Same as the A3 PDF. |

## Sources: no invented numbers

| On the image | From |
|---|---|
| 12 orders, 1 copy in stock, 20 requests at once | The scan of 30 November 2026 on a fresh copy of `racebench/apps/bookshop/planted`: "books.stock = 1, 20 requests at once. One at a time: 1 row in orders. At once: 12 rows." It is take 2 of 3, the same take as the README video (`design/demo/record/casts/scan.cast`). The count changes from run to run: the other two takes printed 2, so **12 is one burst, not a typical one**. The images say "one burst" and "benchmark bookshop" for that reason. Keep both when you write the post. |
| The timeline, and `app/checkout.py:23` | The report of that scan, [`src/report-bookshop-2026-11-30.html`](src/report-bookshop-2026-11-30.html). [`stills.cjs`](stills.cjs) captures its timeline at 4× ([`src/timeline.png`](src/timeline.png)), with buyer B's read selected so its line of code shows. |
| Find, prove, keep | `README.md`, How it works, shortened. |
| Open source, Apache-2.0, the stack | `README.md` and `docs/adr/0001-license-apache-2.md`. |

## The QR code

It opens **`https://writeskew.github.io/writeskew/`**, the live site. Checked on 3 December: the address answers 200, and both QR codes decode to it (macOS Vision). If the site moves to a domain, rebuild with:

```bash
node design/launch/build.cjs --url https://<the domain>/
```

## Make them again

```bash
export NODE_PATH=<a folder with playwright and qrcode>/node_modules
node design/launch/stills.cjs     # only if the report changes
node design/launch/build.cjs
```

Each image is an HTML page drawn at the platform's exact size from `design/tokens.css` and the brand fonts in `site/fonts/`, then captured by Chromium. The build fails if any block comes within 3% of the edge. The A3 poster is also printed to a vector PDF (text stays sharp at any print size; the timeline is a 3664 px picture, about 310 dpi across A3).

## Checks

- **Each at its real size:** looked at every PNG at its pixel size and on one contact sheet. Not checked inside the platforms' own previews: posting is not part of this task.
- **Brand:** ink on paper. The failure colour is used only for "12 orders", which is large text (`design/brand.md`). The real lockup is used unchanged. No shadows, no gradients.
- **Print:** the A3 PDF is one page, 297 × 420 mm.
