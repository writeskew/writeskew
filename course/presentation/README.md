# CCA presentation

The course presentation (S5-E-05, SKEW-107): 16 slides, every member speaks, and every item of the oral-demonstration list in [`course/README.md`](../README.md) is covered. It is separate from the 5-minute product demo ([`design/demo/storyboard.md`](../../design/demo/storyboard.md)).

| File | |
|---|---|
| [`writeskew-cca.html`](writeskew-cca.html) | Present from this. Open it in Chrome inside the repository, press `F`. `N` shows the notes; click a figure to zoom. |
| [`writeskew-cca.pdf`](writeskew-cca.pdf) | The backup: one page per slide, works anywhere. |
| [`writeskew-cca.pptx`](writeskew-cca.pptx) | The editable deck, with speaker notes and one section per speaker. |
| [`deck.cjs`](deck.cjs) | The content. Edit this, then rebuild: `node design/deck/build.cjs course/presentation/deck.cjs` ([how](../../design/deck/README.md)). |

## Who says what

Each part goes to the member who wrote that course section. The team can move a slide by changing its `who` in `deck.cjs`.

| # | Slide | Speaker | Course item | Source |
|---|---|---|---|---|
| 1 | Finding the bugs that only appear when requests arrive together | All (Rafi opens) | | |
| 2 | Tested one at a time. Used all at once. | Rafi | Problem and scope | `report/01-introduction.md` §1.1 |
| 3 | Objectives and scope of version 0.1 | Rafi | Problem and scope | §1.2, §1.3 |
| 4 | Scrum with five parallel lanes and a gate every week | Rafi | Process model | `report/03-process-model.md`, Fig. 3.1 |
| 5 | The plan: 97 scheduled tasks in 29 work packages | Javeria | Project plan | `planning/wbs.md`, Fig. 4.1 |
| 6 | Six sprints, six gates, one board | Javeria | Plan and Jira tracking | Fig. 4.2, `report/06-tools.md` §6.1 |
| 7 | The risks we planned for, and who owns them | Pawan | Project plan | `planning/risk-register.md`, `planning/responsibility-matrix.md` |
| 8 | Data flow: the context, then the scan pipeline | Tejas | DFDs | `report/05a-dfd.md`, Fig. 5.1, 5.2 |
| 9 | Inside discovery, and every name defined once | Tejas | DFDs | Fig. 5.3, `report/05b-data-dictionary.md` |
| 10 | One scan, and the life of a finding | Rafi | Sequence and state | `report/05c-sequence.md`, Fig. 5.3a, 5.3b |
| 11 | Architecture: five layers, four containers, no way out | Pawan | Architecture | `report/05d-architecture.md`, Fig. 5.4 |
| 12 | GitHub workflow, and who did what | Javeria | GitHub workflow and contribution | `report/06-tools.md` Table 6.1 |
| 13 | Safety and honesty are hard limits, not guidelines | Rafi | Ethics | `report/07-ethics.md` |
| 14 | Live: scan, read the report, verify the fix | Tejas, Javeria | Live product walkthrough | `design/demo/storyboard.md` §1 |
| 15 | Measured on apps we never tuned on | Pawan | (results) | `racebench/results/2026-11-30-heldout.md` |
| 16 | Questions | All | | |

Rafi has five parts and the others three or four, because Rafi wrote five of the course sections.

## Before 6 December

- **Timed run-through with the team.** Not done yet. At about a minute a slide plus the live part, expect 15 to 18 minutes; cut slide 10 or 11 to the figure alone if the course gives less.
- **Slide 6:** after the slide, switch to the Jira board live (board, timeline, burndown). The deck holds no Jira screenshot until the evidence screenshots in `course/evidence/` are taken.
- **Slide 12:** the counts are from 2 December, the same as Table 6.1 in the report. Update both together.
- **Slide 14:** read the count off the screen. It changes each run.
