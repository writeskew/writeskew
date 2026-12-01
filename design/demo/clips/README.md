# Backup clips for the 6 December demo

Task S5-E-01. One clip for each live step of the demo in [`../storyboard.md`](../storyboard.md). The speaker plays the clip the moment the live step fails and keeps talking over it. All clips are 1920 × 1080, 30 fps, H.264 MP4, with no sound and no captions, so they look like the live screen.

| Clip | Storyboard | What it shows | Length | Size |
|---|---|---|---|---|
| [`b1-race-window.mp4`](b1-race-window.mp4) | B1, Javeria | The landing page (`site/index.html`). Buyer B starts at +90 ms (one at a time, 1 order), moves into the race window at +8 ms (2 orders), then the page scrolls to "Ten buyers, one book" and the burst plays. | 24.0 s | 2.96 MB |
| [`b2-scan.mp4`](b2-scan.mp4) | B2, Tejas | `writeskew scan --route 'POST /checkout'` on the bookshop app, at real speed: 12.2 s, then "At once: 12 rows". | 19.6 s | 0.77 MB |
| [`b3-report.mp4`](b3-report.mp4) | B3, Javeria | The report of that scan: the verdict, where the bug is (lines 23 and 29), what changed (1 order against 12), the timeline with buyer B's read showing `app/checkout.py:23`, then how to fix it. | 29.0 s | 4.38 MB |
| [`b2b-verify.mp4`](b2b-verify.mp4) | (spare) | `writeskew verify WS-001` after the one-line fix, at real speed: 17.2 s, then "Fix verified 0 of 50 bursts". | 24.6 s | 0.32 MB |

**Not here:**

- **B4, the agent loop.** That is Rafi's recording of the Claude Code session (S4-D-02, `docs/agents.md`), and the storyboard plays it either way. Not recorded as video in the repository yet.
- **B5 and B6.** These are static slides: slides 6 and 7 of `design/demo/slides/writeskew-demo.pdf` (S5-E-04).

## What is real

- **B2, B2b, B3:** the terminal output, its timing and the report come from one real run on a fresh copy of the planted bookshop on 30 November 2026 ([`../record/casts/`](../record/casts/)). Only the typed command is scripted. The count at once changes from run to run: of three takes that day, this one (12 rows) was the clearest. [`../record/README.md`](../record/README.md) says more.
- **B1:** the landing page itself, driven by the same input the slider gets from a mouse.

## On the demo machine (Pawan, S5-B-04)

Copy this folder and `design/demo/slides/writeskew-demo.pdf` to the demo machine. Open each clip once in the video player you will use, full screen, before the demo starts. Remake the clips with `design/demo/record/clips.cjs` and `mp4.swift` ([how](../record/README.md#make-it-again)).
