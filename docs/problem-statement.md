# Problem statement

Draft 2, 18 October 2026. Full requirements: [PRD](PRD.md). The interactive version (a draggable race-window timing diagram and the "ten buyers, one book" simulation) lives in the claude.ai Project as `problem-statement.html`; a copy of draft 1 is in [`design/reference/`](../design/reference/problem-statement.html). Lane E ports it to the landing page (task S3-E-02).

## One line

Apps are tested one user at a time. Real users arrive together. No open tool finds the data-corruption bugs that only appear when two requests hit the same data at once, without a human first telling it where to look.

## The problem

Web apps are tested one request at a time. Developers click through them, CI runs tests in sequence, and AI coding agents check their own code with single requests. Real users do not wait their turn.

When two requests change the same data at the same moment, ordinary "check, then write" code fails:

- the last item is sold twice,
- a single-use coupon is redeemed many times,
- a retry charges a card twice,
- two accounts are created with the same email,
- a counter or balance loses updates.

These bugs pass every test. They corrupt data in production, and they are hard to reproduce afterwards.

The bug class is real and common, and it has been measured:

- **Feral Concurrency Control** (Bailis et al., SIGMOD 2015) studied 67 open-source Rails apps. Validations were 13.6 times more common than transactions. In a concurrent test, a uniqueness validation still let about 700 duplicates through.
- **ACIDRain** (Warszawski and Bailis, SIGMOD 2017) found 22 such bugs in 12 popular self-hosted e-commerce platforms. Those platforms back over 60% of the top 1M e-commerce sites.

AI coding agents now write check-then-write code faster than anyone reviews it, and they test it with one request at a time.

## The gap

Today, a developer can find these bugs only if they already know where to look:

| Existing approach | Who picks the target | Who defines "correct" | Leaves a regression test |
|---|---|---|---|
| Security race tools (Turbo Intruder, race-the-web, h2spacex) | A human | A human reads the responses | No |
| Small dev testers (idempotency-tester, interleave, raceproof; 0 to 4 GitHub stars, Oct 2026) | A human, in YAML or code | A human writes the assertion | interleave and raceproof: yes |
| Static scanners with race rules | Pattern match | None (no proof) | No |
| Research (ACIDRain's 2AD analysis) | Automatic, from SQL logs | Serializability | No public dev tool |

No open tool takes an app and, with zero hand-written scenarios:

1. **finds** which operations can race,
2. **knows** what "correct" means for them,
3. **proves** a violation against the real database, and
4. **leaves** a failing test that turns green when the bug is fixed.

## Goal

Given a repo (or a running app with an OpenAPI file) and its PostgreSQL database, find data-corruption bugs that appear only under concurrent requests. Prove each one with a reproducible failure, attach the code location, and verify the fix. Do this in under 2 minutes, with zero hand-written tests, from a developer's laptop, CI, or an AI coding agent.

## The core idea: serial equivalence

The tool does not need the developer to write assertions for the basic case.

1. Start from a database snapshot. Send N copies of a write request **one at a time**. Record the result.
2. Restore the same snapshot. Send the same N requests **at the same moment**. Record the result.
3. A correct app gives a concurrent result that some one-at-a-time order could also give. If it does not, that is a bug, and the diff explains it:

> 1 copy in stock. 10 buyers at once. One-at-a-time result: 1 order. Concurrent result: 6 orders.

Results are compared after normalization (row counts, sums, unique values, and the set of response codes), because the winner and the generated IDs can differ legally.

This builds on ACIDRain's serializability idea, but checks it dynamically at the API level with a real burst. The output is a concrete failure that a developer can see and rerun, not an analysis report.

A second oracle adds rules proposed from the schema and the code, which a human approves: columns that must not go negative (stock, balance, seats), values that should be unique but have no constraint (email, code, slug), single-use flags (used, redeemed), and idempotency keys.

## Scope for v0.1 (demo on 6 December 2026)

- Stack: FastAPI + SQLAlchemy + PostgreSQL. HTTP only.
- Bug classes: limit overrun (oversell, coupon, quota), duplicate creation, lost update, retry duplication.
- Outputs: a terminal summary, a single-file HTML report, a generated failing test (pytest) for each finding, and an MCP server so AI coding agents can run it on their own changes.

**Not in v0.1:** capacity and load testing (module 2, see [ROADMAP.md](ROADMAP.md)), message queues, multiple databases, browser flows, remote targets.

## Success criteria

- **RaceBench:** at least 3 small apps with several planted bugs per class in different code shapes, plus clean control versions and a held-out set. Report recall per class and precision per evidence level. Zero findings on clean controls.
- **Speed:** a first scan in under 2 minutes on the reference app, warm setup.
- **Real bugs:** at least 3 genuine bugs found in public open-source apps, run on local copies only and reported to the maintainers through responsible disclosure.
- **Agent use:** an AI coding agent can call the MCP tool, read the finding, apply a fix, and see the test turn green.
