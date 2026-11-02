# Design brief (lane E)

Owner: Javeria. Product sign-off: Rafi. This brief sets the direction. The tasks in `scrum/sprints/` set the order.

## Who looks at what

| Surface | Who | What they need in 10 seconds |
|---|---|---|
| Terminal output | Backend developer, CI log | Pass or fail, which route, the one-line impact, where the code is |
| HTML report | Developer, reviewer, student | What broke, *why* (the timeline), where, how to fix, how sure we are |
| Landing page | Developer arriving from HN / Reddit / X | "This finds a bug class my tests can't. It runs locally. Try it in 2 minutes." |
| README | Same, on GitHub | The same, plus the 30-second recording |
| Demo (6 Dec) | Faculty, judges, developers | The "1 copy, 14 orders" moment, then fix → Fix verified |

## Principles

1. **The timeline is the product.** A race is two stories happening at the same time. Show buyer A and buyer B side by side on one time axis: both read `stock = 1`, both write. Everything else supports this view.
2. **Colour has three jobs only**: buyer A, buyer B (and more buyers as tints), and failure. Everything else is neutral. Never use colour alone to carry meaning: label every lane and every failure.
3. **Plain words.** Write like the PRD principle "Explain like a teacher": short sentences, one idea each, active voice, no jargon without a gloss ("race window: the time between a request's read and its write").
4. **Evidence, never confidence.** Show "Reproduced 9 of 10 bursts", never "92% confident".
5. **Distinctive, not templated.** No stock SaaS gradients, no generic hero illustration. The material is real: SQL, line numbers, the burst. Typography and the timeline carry the identity.
6. **Accessible by default.** WCAG 2.1 AA contrast in light and dark, keyboard reachable, works at 360 px wide.

## Starting points

- [`design/reference/problem-statement.html`](../../design/reference/problem-statement.html) (a copy of the page in the claude.ai Project): Atkinson Hyperlegible type, a draggable race-window diagram (vertical on phones), and the "ten buyers, one book" simulation. Reuse what works.
- `tests/fixtures/scan_report_bookshop.json` and `finding_ws001.json`: real data to design against. The report template receives exactly this shape.

## Deliverables and where they live

| Deliverable | Path | Task |
|---|---|---|
| Brand basics and design tokens (CSS custom properties, light and dark) | `design/tokens.css`, `design/brand.md` | S1-E-01 |
| Report wireframe and static mock | `design/report-mock/` | S1-E-02 |
| Explanation copy per bug class | `src/writeskew/output/explain/*.md` | S1-E-03 |
| Report HTML template (Jinja2, single file, no CDN) | `src/writeskew/output/report/templates/` | S2-E-01 .. S2-E-03 |
| Landing page | `site/` | S2-E-04, S3-E-01 .. S3-E-03 |
| Docs site theme and first pages | `docs/` + `mkdocs.yml` | S4-E-01, S4-E-02 |
| Demo storyboard, recording, launch visuals | `design/demo/` | S4-E-04, S5-E-01, S5-E-03 |

## Constraints

- The HTML report is **one file with no external requests** (no CDN fonts or scripts). It must open from disk, offline, inside CI artifacts. Fonts are embedded as a subset or fall back to the system stack.
- Report and landing page share the tokens in `design/tokens.css`.
- Any logo or mark is original. Do not echo another product's logo.
