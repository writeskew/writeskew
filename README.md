<h1>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="design/brand/lockup-dark.svg">
    <img src="design/brand/lockup.svg" alt="writeskew" height="48">
  </picture>
</h1>

**Your tests send one request at a time. writeskew sends them together and shows what breaks.**

<a href="design/demo/readme.mp4"><img src="design/demo/readme.gif" width="720" alt="A 30-second recording. writeskew scans the bookshop app: with 1 copy in stock, 20 requests at once made 12 orders. The report's timeline shows both buyers read stock = 1 before either one saved, at app/checkout.py line 23. The fix locks the row in one line, and writeskew verify reports Fix verified, 0 of 50 bursts."></a>

<sub>A real scan and verify on the bookshop app in our benchmark, 30 November 2026. The waits are sped up and say so. The count at once changes from run to run. [MP4, 1080p](design/demo/readme.mp4) · [how it was made](design/demo/record/README.md)</sub>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="design/readme/how-it-works-dark.svg">
  <img src="design/readme/how-it-works.svg" alt="With 1 copy in stock, 20 buyers send the same order. Sent one at a time, 1 order is made and 19 buyers are told it is sold out. Sent all at once, 14 orders are made for the 1 copy. The results differ, so writeskew reports a bug." width="720">
</picture>

writeskew finds data-corruption bugs that appear only when requests arrive at the same moment: the last book sold twice, a coupon redeemed many times, a retry that charges a card twice, two accounts with one email, a deposit that disappears. It proves each bug against the real database, points to the lines of code, and writes a failing regression test. You do not write any test or scenario first.

> **Status: pre-alpha, in active development.** Nothing here is installable yet. Version 0.1 is planned for **6 December 2026**. Follow the plan in [`scrum/CALENDAR.md`](scrum/CALENDAR.md).

```text
$ writeskew scan .                                     # planned output for v0.1
FAIL WS-001 POST /checkout   limit overrun   Reproduced 9 of 10 bursts
     1 copy in stock, 20 buyers at once.
     One at a time: 1 order.  At once: 14 orders.
     read   app/checkout.py:23   SELECT ... FROM books WHERE id = :id
     write  app/checkout.py:37   UPDATE books SET stock = :stock
     test   tests/writeskew/test_ws_001_checkout.py
```

The numbers above are real: they come from the [week 1 spike](spike/README.md) against the planted bookshop in [`racebench/`](racebench/).

## How it works

1. **Map the app.** Read the OpenAPI schema and the SQLAlchemy models. Run each route that changes data once, and record every SQL statement with the line of code that sent it.
2. **Pick targets.** A route that reads a table and later writes the same table, with no row lock, no conditional update and no unique constraint.
3. **Put the data at its limit.** Stock 1, coupon unused, balance equal to one withdrawal.
4. **One at a time, then all at once.** Send N copies in sequence. Restore the database. Send the same N copies in one synchronized burst.
5. **Compare.** A correct app gives a result that some one-at-a-time order could also give (*serial equivalence*). Any other result is a bug, and the difference explains it.
6. **Prove, point, keep.** Repeat the burst and report the rate. Show the read and write lines. Write a pytest test that fails now and passes after the fix.

Everything runs in a Docker sandbox that writeskew controls: an internal network with no internet, no host ports, and synthetic data only. writeskew refuses any database outside that sandbox. No LLM is needed, and nothing leaves your machine.

## For v0.1

- **Stack:** FastAPI, SQLAlchemy 2 (sync and async), PostgreSQL 14+, Docker Compose v2.
- **Bug classes:** limit overrun, duplicate creation, lost update, retry duplication.
- **Outputs:** terminal summary (non-zero exit when a bug is reproduced), HTML report, JSON, one pytest test per finding, and an MCP server for AI coding agents.

After v0.1: deterministic replay, more stacks, and a capacity module that tells you how much server you need for N users. It measures locally instead of renting machines, and can export a k6 script. See [`docs/ROADMAP.md`](docs/ROADMAP.md).

## Measured results (held-out)

Measured by `racebench/measure.py` on the private 4-app held-out benchmark (`16` scans: `3` planted + `1` clean per app) at frozen commit [`ef3eb79`](https://github.com/writeskew/writeskew/commit/ef3eb7912b2d58660b7b81418ab7a9f25526ee0a). Full report: [`racebench/results/2026-11-30-heldout.md`](racebench/results/2026-11-30-heldout.md).

| Metric | Definition | Target at the demo | Measured (held-out) |
|---|---|---|---|
| Recall per class | Share of planted bugs found, held-out set | At least 80% for each class | **75.0% overall (6/8)**: `lost_update` **100.0%** (2/2), `retry_duplication` **100.0%** (2/2), `limit_overrun` **50.0%** (1/2), `duplicate_creation` **50.0%** (1/2) |
| False alarms | Reproduced findings on the clean twins | 0 | **0** (across 4 clean twins) |
| Attribution | Findings whose read and write lines are correct | At least 90% | **100.0%** (6/6 reproduced findings) |
| Stability | Same Reproduced findings across 3 repeat scans | At least 95% | **100.0%** (8/8 evaluation slots) |
| Time to first finding | Fresh clone / sandbox scan runtime | Under 2 minutes | **33.2s** mean (**33.2s** median) |
| Real bugs | Genuine bugs in public FastAPI apps, reported privately | At least 3 | Scheduled in Sprint 5 bug hunt |
| Agent loop | An AI agent scans, fixes and reaches Fix verified with no human input | All 4 classes on RaceBench | Verified via MCP ([`docs/agents.md`](docs/agents.md)) |

## Repository map

| Path | What |
|---|---|
| `src/writeskew/` | The tool. `core/` holds the contracts between the lanes |
| `racebench/` | Our benchmark: small apps with planted bugs, and a clean twin of each |
| `spike/` | Week 1 proof that a hand-written burst reproduces the oversell |
| `docs/` | [PRD](docs/PRD.md), [architecture](docs/architecture.md), [roadmap](docs/ROADMAP.md), [ADRs](docs/adr/) |
| `scrum/` | How we work, the team, every sprint and every task |
| `design/`, `site/` | Brand, report UI design and the landing page |
| `AGENTS.md` | Instructions for AI coding agents working in this repo |

## Contributing

We work in public. Read [CONTRIBUTING.md](CONTRIBUTING.md) and [scrum/README.md](scrum/README.md). Do not report security problems in public issues: see [SECURITY.md](SECURITY.md).

## License

[Apache-2.0](LICENSE).
