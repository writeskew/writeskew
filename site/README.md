# site/

The writeskew.dev landing page (lane E). Static HTML and CSS, no framework and no build step. Built in tasks S2-E-04 (wireframe and copy) and S3-E-01 to S3-E-03, and deployed with GitHub Pages in S5-E-02.

```bash
python -m http.server -d site 8080    # then open http://localhost:8080
```

| File | What it is |
|---|---|
| `index.html` | The page. The copy comes from [`wireframe.md`](wireframe.md), and every claim keeps its source comment from there. |
| `styles.css` | The page's styles, on the shared tokens. |
| `copy.js` | A copy button on the install commands. Without JavaScript the commands are plain, selectable text. |
| `sim.js` | The two figures (S3-E-02): drag buyer B in the race window, and ten buyers, one book. Its render functions return HTML, so the no-JavaScript drawing in `index.html` is printed by the same code: after changing it, run `node site/sim.js fallback` and paste the output in place of the old drawing. |
| `tokens.css` | A copy of [`design/tokens.css`](../design/tokens.css): the site deploys from `site/` alone. `tests/test_site.py` fails if the two differ, so copy it again after every token change. |
| `fonts/` | Atkinson Hyperlegible Next (400, 700, 800) and Mono (400, 700), Latin subset, 31.8 KB in all, with `OFL.txt`. Made by `fonts.py`; the page reads fine on the system stack without them. |
| `wireframe.*` | The S2-E-04 wireframe, kept for reference. |

## The concept: two lanes

Buyer A (magenta) and buyer B (orange) run down the page margin as one time axis. They meet in the full-width hatched **race window** under the hero, print over each other through "The problem" (on paper they overprint with `multiply`), and part again after **Fix verified**. In the FAQ they end one after the other: one at a time again.

The lanes are decoration (`aria-hidden`). Every word on the page reads without them, and without JavaScript.

## Checked

- **16 November 2026.** Lighthouse 13.6.0 on `python -m http.server`: mobile 99 / 100 / 100 / 100, desktop 100 / 100 / 100 / 100 (performance, accessibility, best practices, SEO).
- **30 November 2026 (S5-E-02).** The hero terminal and the proof line are real scans from that day; their source comments say how they were run. axe-core 4.13 (WCAG 2.1 A and AA, and best practice) at 360 and 1280 px, light and dark: 0 violations, no sideways scroll, no request outside the page. Lighthouse was not run again: it is not installed on the machine used. Run it on the live URL before 6 December.

## Deploy

[`.github/workflows/pages.yml`](../.github/workflows/pages.yml) publishes this folder to GitHub Pages on every push to `main` that touches `site/`. It uploads the folder as it is (no build), minus the wireframe files and this README.

Before it can run, a repository admin has to:

1. **Allow Pages for the repository.** It is private, and GitHub Pages on a private repository needs a paid plan; on the free plan the repository must be public first. That is a team decision.
2. **Set Settings, Pages, Source to "GitHub Actions".**
3. **If a domain is bought:** add `site/CNAME` with the bare domain (for example `writeskew.dev`), point the domain's DNS at GitHub Pages, and tick "Enforce HTTPS".

Until then the URL would be `https://writeskew.github.io/writeskew/`. Every link on the page is relative, so it works under that path and on a domain.

## The figures

- **The race window** (in "The problem"): a range input moves buyer B, so mouse, touch and arrow keys all work, and `aria-valuetext` says when B arrives. The verdict under it is a live region.
- **Ten buyers, one book** (in "How it works"): one at a time, then all at once. The model spreads the buyers over 240 ms, not the reference page's 60 ms, so it gives an order to about as many buyers as our real bursts did (26.5% against 27%), not three times as many. The 10 real bursts sit under it; `tests/test_site.py` checks they match `design/brand/gen/data/race.json`.
- **Motion:** the burst plays once when it scrolls into view. With `prefers-reduced-motion` it shows the end state and a Play button.

## Rules

- **No request leaves the page.** No CDN, no analytics, no webfont service. `tests/test_site.py` checks every `src`, `href` and CSS `url()`.
- **Every number has a source** in an HTML comment next to it. No number without one (see `wireframe.md`, "Left out on purpose").
- **Brand colours are never text.** Text is ink on paper or on a wash; the colours are lanes, bars and stamps (`design/brand.md`).
- **Nothing under 13 px**, at any width from 360 px.
