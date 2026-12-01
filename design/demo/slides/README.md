# Demo slides for 6 December

Eight slides that frame the 5-minute live demo in [`../storyboard.md`](../storyboard.md) (S5-E-04): the problem, the idea, the live part, the numbers, what's next. They follow the storyboard's speakers and backup clips.

| File | |
|---|---|
| [`writeskew-demo.html`](writeskew-demo.html) | Present from this: Chrome, `F` for full screen, `N` for the notes. |
| [`writeskew-demo.pdf`](writeskew-demo.pdf) | The backup, on the demo machine with the clips. |
| [`writeskew-demo.pptx`](writeskew-demo.pptx) | The editable deck, with speaker notes. |
| [`deck.cjs`](deck.cjs) | The content. Rebuild with `node design/deck/build.cjs design/demo/slides/deck.cjs` ([how](../../deck/README.md)). |

| # | Slide | Speaker | Storyboard part | On screen during the part |
|---|---|---|---|---|
| 1 | Your tests send one request at a time. We send them together. | All | before the start | this slide |
| 2 | Two buyers, one book, and no error anywhere | Javeria | 1, the problem | the landing page, live (B1) |
| 3 | One command. No test to write first. | Tejas | 2, the scan | this slide, then the terminal |
| 4 | Live: the scan, then the report | Tejas, Javeria | 2 and 3 | the terminal (B2), then the report (B3) |
| 5 | A coding agent found, fixed and proved all three | Rafi | 4, the agent loop | the recording at 2× (B4) |
| 6 | Measured, including on apps we never tuned on | Pawan | 5, the numbers | this slide (B5) |
| 7 | What's next | Rafi | 6, what's next | this slide (B6) |
| 8 | Thank you | All | questions | this slide |

Slides 2, 4 and 5 are the cue and the safety net: the speaker switches to the live window, and the slide shows the real output if a switch fails.

## Sources

| Slide | Numbers | From |
|---|---|---|
| 4 | The scan output, "At once: 9 rows" | The storyboard's real run on 26 November. The count changes each run: read it off the screen. |
| 5 | 0 human interventions, 104.27 s, all 3 bugs Fix verified 0 of 50 | [`docs/agents.md`](../../../docs/agents.md), recorded 24 November |
| 6 | Public 10 of 12, 0 false alarms, 10 of 10 lines, 35.3 s median | [`racebench/results/2026-11-21-public.md`](../../../racebench/results/2026-11-21-public.md) |
| 6 | Held-out 6 of 8, 0 false alarms, 6 of 6 lines, 33.2 s median | [`racebench/results/2026-11-30-heldout.md`](../../../racebench/results/2026-11-30-heldout.md) |
| 7 | v0.2, v0.3, the capacity module | [`docs/ROADMAP.md`](../../../docs/ROADMAP.md) |

## Before the demo

- If 0.1.0 is live on PyPI, change slide 7's last line to `pipx install writeskew` and rebuild.
- Rafi approves the deck, and the team rehearses with it on 5 December (the task's acceptance criteria).
- Copy the PDF to the demo machine with the backup clips (S5-B-04).
