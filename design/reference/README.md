# design/reference/

Read-only starting points for lane E. Do not edit them; build the new versions in `design/` or `site/`.

## problem-statement.html

The interactive problem-statement page ("The Race Window") from the claude.ai Project: Atkinson Hyperlegible type, the draggable race-window diagram, and the "ten buyers, one book" simulation. Open it in a browser.

- **Version:** draft 1, 15 October 2026, from before the product had a name. The text has moved on: [`docs/problem-statement.md`](../../docs/problem-statement.md) (draft 2) is the source of truth for the wording and the numbers.
- **External requests:** it loads Atkinson Hyperlegible Next and Mono from Google Fonts. That is fine for a reference page; the HTML report must still make no external requests.
- **Used by:** S0-E-01 (audit: keep / change / drop) and S3-E-02 (port the diagram and the simulation to `site/sim.js`).
