<h1>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="design/brand/lockup-dark.svg">
    <img src="design/brand/lockup.svg" alt="writeskew" height="48">
  </picture>
</h1>

**Your tests send one request at a time. writeskew sends them together and shows what breaks.**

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
