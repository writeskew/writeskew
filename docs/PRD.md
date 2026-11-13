# writeskew PRD v0.1

18 October 2026 · Shaik Mohammed Mustaqeem Rafi (Product Owner)

> This is the Markdown copy of the PRD for the repo. The living version with comments is the Claude Doc (rev 21). Changes made since 18 October are listed in [Changes since v0.1](#changes-since-v01), and each one has an ADR. The PRD text below is not edited, so it stays a record of what was agreed.

## Changes since v0.1

| Date | Change | Record |
|---|---|---|
| 22 Oct | Week 1 spike: the burst reproduces the oversell 50 of 50 times at N = 2; N = 20 is less reliable on 2 vCPUs | [spike/README.md](../spike/README.md) |
| 27 Oct | License decided: **Apache-2.0** | [ADR-0001](adr/0001-license-apache-2.md) |
| 27 Oct | Team of 4, owners per lane; GitHub + Linear + Notion (Jira replaced Linear on 12 Nov, [ADR-0008](adr/0008-jira-replaces-linear.md)) | [ADR-0002](adr/0002-tracking-github-linear-notion.md), [scrum/team.yaml](../scrum/team.yaml) |
| 27 Oct | Build restarts 1 Nov in 5 one-week sprints; demo stays **6 Dec**; P1 requirements become stretch | [ADR-0005](adr/0005-rebaseline-5-sprints.md) |
| 27 Oct | Burst defaults proposed: detect at small N, show impact at N = 20 | [ADR-0003](adr/0003-burst-defaults.md) (Proposed) |
| 27 Oct | Lanes build against shared contracts and fixtures | [ADR-0004](adr/0004-contracts-first-lanes.md) |
| 27 Oct | Long-term direction: capacity module and full suite for v1.0 | [ROADMAP.md](ROADMAP.md) |
| 4 Nov | Burst defaults decided (replaces FR-13's "N = 20, 10 bursts"): warm up through the route, detect at N = 2 with up to 10 bursts and stop at the 2nd violation, then one N = 20 burst for the headline. Config: `burst_size = 2`, `bursts = 10`, `impact_size = 20` | [ADR-0003](adr/0003-burst-defaults.md) (Accepted) |

## Summary

writeskew finds data-corruption bugs that appear only when requests arrive at the same moment, and proves each one against the real database. It is an open-source command-line tool for FastAPI, SQLAlchemy and PostgreSQL apps, and it needs no hand-written tests.

**One line:** Your tests send one request at a time. writeskew sends them together and shows what breaks.

**What it does:** finds routes that check, then write; sends synchronized bursts in a sandbox; compares the result with a one-at-a-time run; points to the lines of code; and writes a failing test for each bug.

**For:** backend developers, CI pipelines, and AI coding agents (through an MCP server).

**Version 0.1 demo:** 6 December 2026.

**Name:** writeskew is final as of 18 October 2026. It is free on GitHub, PyPI and npm, and writeskew.dev did not resolve when checked.

**License:** Apache-2.0 (proposed). *Decided 27 Oct: ADR-0001.*

**Background:** the interactive problem statement ([problem-statement.md](problem-statement.md)). This PRD replaces the load-testing spec v0.3 for version 0.1.

## Problem

Web apps are tested one request at a time, but real users arrive together. When two requests read the same row and both act on what they read, "check, then write" code sells the last item twice, redeems a coupon many times, charges a card twice on a retry, or creates duplicate accounts. Every test passes, and the bad data reaches production.

This bug class is common, and research has measured it:

- In 67 open-source Ruby on Rails apps, validations were 13.6 times more common than transactions. Under concurrency, a uniqueness validation still let about 700 duplicates through (Feral Concurrency Control, SIGMOD 2015).
- ACIDRain found 22 such bugs in 12 popular self-hosted e-commerce platforms. Those platforms back over 60% of the top 1 million e-commerce sites (ACIDRain, SIGMOD 2017).

Today a developer finds these bugs only if they already know where to look. Every existing tool needs a person to pick the endpoint and write the rule. Many developers now let AI coding agents write and check their handlers, and agents also check one request at a time.

## Goals and non-goals

Version 0.1 succeeds when a developer runs one command on a FastAPI app and gets a proven race bug, a pointer to the code, and a failing test, with no setup beyond Docker.

**Goals for version 0.1**

1. Find race bugs with zero hand-written tests or scenarios.
2. Prove every reported bug against the real PostgreSQL database, with a concrete difference the developer can see.
3. Point to the code: the route, the handler, and the file and line of the read and the write.
4. Leave a regression test (pytest) for each finding. It fails before the fix and passes after it.
5. Be fast enough for CI and agent loops: a first scan in under 2 minutes on the reference app, with setup done.
6. Work without an LLM. An LLM may help with setup, but detection and proof are deterministic code.

**Not in version 0.1**

- Load and capacity testing. This becomes module 2, from spec v0.3.
- Stacks other than FastAPI, SQLAlchemy and PostgreSQL.
- Message queues, background jobs, and more than one database.
- Browser flows and UI testing.
- Runs against production or servers the user does not own.
- Deterministic schedule replay. This is planned for version 0.2.
- Automatic code changes. writeskew may suggest a fix; a person applies it.

## Users and jobs to be done

The primary user for version 0.1 is a backend developer on FastAPI. AI coding agents are the second user, and they shape the speed and output requirements.

| User | Situation | Job to be done | How they run it |
|---|---|---|---|
| Backend developer (indie or startup) | Ships features with payments, stock, coupons or sign-ups | "Tell me before launch if two requests can corrupt my data." | `writeskew scan .` on a laptop |
| AI coding agent | Writes and checks handlers in a loop | "Check my change under concurrency and tell me what to fix." | MCP tool, on changed routes |
| Team with CI | Many contributors change handlers every week | "Fail the pull request that adds a race." | GitHub Action, `--changed` |
| Open-source maintainer | Gets reports of rare duplicates that nobody can reproduce | "Reproduce the bug and keep a test for it." | `writeskew scan --route "POST /checkout"` |
| Student learning backend | Has never seen a race condition | "Show me why this code is wrong." | The HTML report and its timeline |

## Product principles

When two requirements conflict, these principles decide, in this order.

1. **Proof over suspicion.** A finding needs a reproduced difference against the real database. A pattern match alone is a "Suspected" note and never fails a build.
2. **Zero scenarios.** If a user must write a test before writeskew finds anything, the product has failed. Configuration exists only for overrides.
3. **Safe by default.** writeskew runs only against a sandbox it controls. It refuses production databases and unknown hosts.
4. **Deterministic core.** Discovery, bursts and comparison run without an LLM. LLM output is always shown as a suggestion.
5. **Seconds, not hours.** A burst is about 20 requests, not a load test. Speed makes the tool usable in CI and agent loops.
6. **Local and private.** No code, data or telemetry leaves the machine unless the user opts in.
7. **Explain like a teacher.** Every finding shows, in plain words, who read what and who wrote what, so a junior developer understands the bug.

## How it works

writeskew turns a repo into proven findings in eight steps, all inside a Docker sandbox it controls. No step needs an LLM.

```
1 Map the app ─► 2 Pick targets ─► 3 Seed boundary state ─► 4 One at a time ─► 5 All at once
                                                                                     │
          8 Report ◄─ prove it (repeat, shrink, find lines) ◄─ different ◄─ 6 Compare ─► same: no finding
```

Steps 4 and 5 send the same N requests from the same snapshot, and only a difference between their results becomes a finding, so correct code produces no noise.

## Functional requirements

Version 0.1 ships the 21 P0 requirements below; P1 items ship only if they fit, and P2 items wait for a later version. *Since 27 Oct, P1 items are stretch goals (ADR-0005). The working backlog is the task list in `scrum/`.*

| ID | Area | Requirement | Priority |
|---|---|---|---|
| FR-1 | Discovery | Read the app's OpenAPI schema (FastAPI generates it) and list the routes that change data: POST, PUT, PATCH and DELETE. | P0 |
| FR-2 | Discovery | Read the SQLAlchemy models: tables, unique and check constraints, foreign keys and numeric columns. | P0 |
| FR-3 | Discovery | Run each data-changing route once in the sandbox with valid inputs (from OpenAPI examples, Schemathesis, or user overrides). Record every SQL statement per request with its call site. | P0 |
| FR-4 | Discovery | Mark a route as a target when a request reads a table and later writes the same table without a row lock (`SELECT ... FOR UPDATE`), a conditional atomic update, or a unique constraint that blocks the duplicate. | P0 |
| FR-5 | Discovery | Rank targets by risk: money, stock and quota columns, uniqueness checks, and counters first. | P1 |
| FR-6 | Discovery | `--changed` limits the scan to routes whose handlers changed in the current git diff. | P1 |
| FR-7 | Sandbox | Start the app with Docker Compose under writeskew's own override: internal network, third-party stubs, resource limits, and at least 4 concurrent workers. | P0 |
| FR-8 | Sandbox | Warn when the app server handles one request at a time, because that hides races that production would show. | P0 |
| FR-9 | Sandbox | Snapshot the database and restore it before every run. | P0 |
| FR-10 | Sandbox | Seed boundary state for each target: put the values the handler checks at their limit (stock 1, coupon unused, balance equal to one withdrawal). Users can override it in config. | P0 |
| FR-11 | Sandbox | Support two identity modes: one user sends every copy, or each copy comes from a different seeded user. | P0 |
| FR-12 | Execution | One-at-a-time run: from the snapshot, send N copies of the request in sequence and record the result. | P0 |
| FR-13 | Execution | Burst run: restore the snapshot and send the same N copies at the same moment, with pre-opened connections and last-byte synchronization. Defaults: N = 20, 10 bursts. | P0 |
| FR-14 | Execution | Run the one-at-a-time baseline twice. If the two results differ, mark the route nondeterministic and check it with approved rules only. | P0 |
| FR-15 | Execution | Retry mode: resend a request with the same idempotency key while the first copy is still running. | P1 |
| FR-16 | Oracle | Serial-equivalence check: compare the burst result with the one-at-a-time result after normalization (row counts per table, sums of numeric columns, unique values, the set of response codes, and calls to stubbed third parties). Any difference is a violation. | P0 |
| FR-17 | Oracle | Rules check: propose rules from the schema (stock or balance not below zero, unique email or code, single-use flags, one row per idempotency key). A person approves each rule once. | P1 |
| FR-18 | Evidence | Repeat each violation across bursts and report the rate, for example 7 of 10. | P0 |
| FR-19 | Evidence | Shrink each violation to the smallest N that still reproduces it, often 2. | P1 |
| FR-20 | Evidence | Show the route, the handler, and the file and line of the read and the write, from the SQL call-site hook. | P0 |
| FR-21 | Evidence | Explain each finding as a plain-language timeline: who read what, who wrote what, and what the data looked like after. | P0 |
| FR-22 | Output | Print a terminal summary and exit with a non-zero code when any finding is Reproduced. | P0 |
| FR-23 | Output | Write a single-file HTML report and a JSON file. | P0 |
| FR-24 | Output | Generate one pytest test per finding that runs the burst and checks serial equivalence. | P0 |
| FR-25 | Output | `writeskew verify WS-001` reruns the burst after a fix; 0 violations in 50 bursts marks the finding Fix verified. | P0 |
| FR-26 | Output | An MCP server with tools to scan, list findings, read a finding, and verify a fix. | P0 |
| FR-27 | Output | A GitHub Action that runs `writeskew scan --changed` on pull requests. | P1 |
| FR-28 | Output | SARIF output, so findings show as code-scanning alerts on GitHub. | P2 |
| FR-29 | Assist | Optional LLM assist (`--assist`): propose request bodies, boundary values, rules and fix suggestions. Local models are supported. | P1 |

## Bug classes and evidence

Version 0.1 covers four bug classes, and one check finds all of them: the burst result must match the one-at-a-time result. The class is only a label, taken from the SQL pattern, that helps the developer read the finding.

| Class | Example | Code shape | What the burst shows |
|---|---|---|---|
| Limit overrun | The last book is sold twice; a coupon is used twice | Read a count or a flag, check it, then write | More rows (orders, redemptions) than the one-at-a-time run created |
| Duplicate creation | Two accounts with one email | Check "does it exist?", then insert, with no unique constraint | Duplicate values in a column that the one-at-a-time run kept unique |
| Lost update | Two deposits arrive, one disappears | Read a value, compute in the app, write the new value | A different sum in a numeric column |
| Retry duplication | A retry charges the card twice | The idempotency key is checked, then stored, or never checked | More stub calls (charges) or more rows per key |

Every finding carries one evidence level, never a confidence percentage:

| Level | Meaning | Fails the build |
|---|---|---|
| Reproduced | The burst result differed from the one-at-a-time result in at least 2 bursts, and the report shows the difference | Yes |
| Fix verified | After a change, 50 bursts showed 0 violations | No; it closes the finding |
| Suspected | The SQL pattern matches, but no burst reproduced a difference | No |

## Developer experience

One command finds and proves the bugs; every other command explains a finding or keeps it fixed. The output below is a proposed design with illustrative numbers.

```bash
pipx install writeskew            # or: uv tool install writeskew
writeskew init                    # detect the stack, write writeskew.toml
writeskew scan .                  # find, prove and report race bugs
writeskew scan --changed          # only routes changed in this branch
writeskew show WS-001             # timeline, code and difference for one finding
writeskew verify WS-001           # rerun the burst after a fix
writeskew report --open           # open the HTML report
writeskew mcp                     # start the MCP server for AI coding agents
writeskew doctor                  # check Docker, ports, egress block and workers
```

Terminal output of a scan:

```text
writeskew 0.1.0   bookshop-api   FastAPI, SQLAlchemy 2, PostgreSQL 16
Mapped 23 routes. 9 change data. 4 read, then write, the same table.

FAIL WS-001 POST /checkout   limit overrun   Reproduced 9 of 10 bursts
     1 copy in stock, 20 buyers at once.
     One at a time: 1 order. At once: 6 orders.
     read   app/api/checkout.py:41   SELECT stock FROM books WHERE id = :id
     write  app/api/checkout.py:48   UPDATE books SET stock = :stock
     test   tests/writeskew/test_ws_001_checkout.py

FAIL WS-002 POST /signup     duplicate creation   Reproduced 4 of 10 bursts
     ...

2 routes passed. 1 suspected (see the report). Exit code 1.
```

Generated regression test (proposed API):

```python
# tests/writeskew/test_ws_001_checkout.py, generated by writeskew 0.1.0
from writeskew.testing import burst, one_at_a_time, same_result


def test_last_copy_is_sold_once(app_client, sandbox_db):
    sandbox_db.seed(books=[{"id": 7, "stock": 1}])
    request = ("POST", "/checkout", {"book_id": 7, "qty": 1})
    serial = one_at_a_time(app_client, request, n=20, db=sandbox_db)
    together = burst(app_client, request, n=20, db=sandbox_db, attempts=10)
    assert same_result(serial, together, compare=["orders.count", "books.stock.sum"])
```

The test repeats the burst because a race is a matter of timing. Version 0.2 adds deterministic replay so each test fails the same way every time.

MCP tools for AI coding agents:

| Tool | Input | Returns |
|---|---|---|
| `writeskew_scan` | path, routes or `changed` | Findings with level, class, route and summary |
| `writeskew_list_findings` | none | Finding IDs and their levels |
| `writeskew_get_finding` | finding ID | Timeline, read and write lines, the difference, a suggested fix |
| `writeskew_verify` | finding ID | Fix verified, or still Reproduced with the new rate |

Config (`writeskew.toml`, only for overrides):

```toml
[app]
compose = "docker-compose.yml"
service = "api"
workers = 4

[scan]
burst_size = 20
bursts = 10
identities = ["same-user", "many-users"]

[[boundary]]          # change the seeded state for one route
route = "POST /checkout"
set = { "books.stock" = 1 }

[[rule]]              # approved once, checked after every run
name = "stock never below zero"
sql = "SELECT count(*) = 0 FROM books WHERE stock < 0"
```

## Non-functional requirements

The tool must be fast enough for an agent loop, quiet on correct code, and runnable on an ordinary laptop. Targets are proposals to confirm on RaceBench.

| Area | Requirement | Target |
|---|---|---|
| Speed | First full scan of the reference app, setup done | Under 2 minutes |
| Speed | One route with the default burst settings | Under 15 seconds |
| Accuracy | Reproduced findings on clean RaceBench apps | 0 |
| Stability | The same Reproduced findings across 3 repeat scans | At least 95% |
| Compatibility | Python 3.11+, FastAPI, SQLAlchemy 2.x (sync and async engines), PostgreSQL 14+, Docker Compose v2 | Version 0.1 |
| Install | `pipx` or `uv tool`; Docker is the only system dependency | Under 5 minutes on a clean machine |
| Resources | Runs beside the app's containers | A laptop with 8 GB of RAM |
| Privacy | No telemetry. No code or data leaves the machine unless `--assist` uses a remote model | Default |
| Licensing | Apache-2.0; third-party licenses listed in the repo | Version 0.1 |

## Safety

writeskew changes database data on purpose, so version 0.1 runs only inside a sandbox it starts and controls.

- **Sandbox only.** writeskew starts the app with Docker Compose and its own override: an internal network, no host networking, no privileged mode, no Docker socket, and no host mounts outside the repo.
- **No outside databases.** It refuses a database URL that points outside the sandbox network. No flag turns this off in version 0.1.
- **No outside traffic.** Outbound traffic is blocked. Known third parties (payments, email, SMS) go to local stubs that record each call. `writeskew doctor` proves the block by trying to reach the internet from the app container.
- **Synthetic data only.** Seed data comes from generators, never from a production copy.
- **LLM boundaries.** The assist mode is off by default. When it is on, app responses reach the model as quoted data, the model has no tools, and its output never runs as code.
- **Supply chain.** Dependencies are pinned with hashes, and every upgrade is reviewed. The LiteLLM PyPI compromise of 24 March 2026 is the reason to keep the dependency list short.
- **Real-world bug hunting.** For the launch, the team scans only local copies of open-source apps and reports bugs privately to maintainers before publishing anything.

## Success metrics

Version 0.1 is ready when it meets these bars on RaceBench and finds at least 3 real bugs in public code. Targets are proposals for the team to confirm before any measurement.

RaceBench is our own benchmark: at least 3 small FastAPI apps, each bug class planted at least 3 times in different code shapes, a clean twin of every app, and a held-out set that we never tune on.

| Metric | Definition | Target at the demo |
|---|---|---|
| Recall per class | Share of planted bugs found, held-out set | At least 80% for each class |
| False alarms | Reproduced findings on the clean twins | 0 |
| Attribution | Findings whose read and write lines are correct | At least 90% |
| Stability | Same Reproduced findings across 3 repeat scans | At least 95% |
| Time to first finding | Fresh clone of the reference app, setup done | Under 2 minutes |
| Real bugs | Genuine bugs in public FastAPI apps, reported privately | At least 3 |
| Agent loop | An AI agent scans, fixes and reaches Fix verified with no human input | All 4 classes on RaceBench |

Launch indicators for the first 30 days after release (goals, not forecasts): 500 GitHub stars, 2,000 PyPI installs, 10 issues or pull requests from people outside the team, and 3 public repos that run the GitHub Action.

## Competitive landscape

Several small tools in 2026 make a race easier to test once a person knows where to look. None decides where to look or what "correct" means, and that is writeskew's whole edge. Details were read in October 2026.

| Tool | What it does | Who picks what to race | Who decides "correct" | Leaves a test | Traction |
|---|---|---|---|---|---|
| raceproof (Python) | Runs async calls in parallel and checks invariants; HTTP, ASGI and pytest | A person, in code | A person writes invariants | Yes | 0 stars, first commit 3 Oct 2026 |
| raceproof (TypeScript) | Explores event orders of a modelled system | A person writes the model | A person writes invariants | Replayable counterexample | 1 star |
| interleave | Controls the order of real SQL commands in PostgreSQL | A person, in code | A person writes the assertion | Yes | 2 stars |
| idempotency-tester | Fires N identical requests or events, checks database state | A person, in YAML | A person writes the checks | No | 4 stars |
| Turbo Intruder, h2spacex | Security tools that send requests at the same moment | A person | A person reads the responses | No | Widely used in security |
| ACIDRain (research) | Finds anomalies from database logs | Automatic | Serializability | No | 2017 paper; no public developer tool found |
| **writeskew** | Finds targets, proves them against the real database, writes a test, serves AI agents | Automatic | Automatic (the one-at-a-time result), plus rules approved once | Yes | This PRD |

The risk is that these projects add discovery. Our answer is to ship first, publish RaceBench so anyone can compare tools, and make the MCP server the default way agents check concurrency. interleave is MIT-licensed; its ordered replay could power writeskew's deterministic replay in version 0.2.

## Milestones and timeline

*Superseded on 27 Oct by [ADR-0005](adr/0005-rebaseline-5-sprints.md) and [scrum/sprints.md](../scrum/sprints.md): 5 sprints from 1 Nov, same demo date. The original plan is kept below for the record.*

Seven build weeks run from 19 October to 5 December, and each week ends with a gate the team can check. The vertical slice comes first: one planted bug must be found end to end by the end of week 2.

| Week | Gate to pass before the next week |
|---|---|
| 1 | A hand-written burst reproduces the planted oversell in at least 8 of 10 bursts, with 4 server workers. `writeskew doctor` proves egress is blocked. |
| 2 | `writeskew scan` finds the oversell end to end, with no LLM and no config, and names the right lines. |
| 3 | Duplicate creation and lost update are found on RaceBench app 1, and the nondeterminism check works. Lighter week for Diwali (8 November). |
| 4 | Retry duplication is found through stub call counts; evidence levels and shrinking work. |
| 5 | Generated tests fail before a fix and pass after it; `verify` and the MCP server work from Claude Code. |
| 6 | RaceBench apps 2 and 3 and the held-out set are measured; 10 public FastAPI apps are scanned on local copies; private reports are sent. |
| 7 | README, demo recording, GitHub Action and the PyPI 0.1.0 package are ready for the 6 December demo. |

## Launch plan

Launch with proof: real bugs found in real projects, fixed with the maintainers' consent, and a public benchmark anyone can rerun. The public release can follow the demo if disclosures are still open.

1. **Claim the names now:** the writeskew GitHub account, the writeskew.dev domain, and PyPI and npm when a real first version exists. *GitHub org claimed 27 Oct.*
2. **Hunt real bugs:** scan local copies of 10 to 20 popular open-source FastAPI apps and templates. Report each bug privately, then wait for a fix or an agreed date before naming the project.
3. **Prepare the assets:** a README that opens with a 30-second recording (scan, "6 orders from 1 book", fix, Fix verified), the interactive problem-statement page, the RaceBench results, and a list of bugs found, published with permission.
4. **Lead with the AI angle:** ready-made MCP config for Claude Code and Cursor, and a short video of an agent finding and fixing its own race.
5. **Post where backend developers read:** Show HN, r/Python and r/FastAPI, the FastAPI and SQLAlchemy discussion boards, a dev.to article ("Your tests send one request at a time"), and IEEE and college developer communities in Bengaluru.
6. **After launch:** answer every issue within a day for the first 2 weeks, and let users vote on the second stack.

## Risks and mitigations

The biggest risk is timing: a burst that misses the race window finds nothing. The week 1 spike tests this before anything else is built.

| Risk | Effect | Mitigation |
|---|---|---|
| Bursts miss the race window | Real bugs are not found; tests are flaky | Pre-opened connections, last-byte synchronization, 10 bursts per route, at least 4 server workers; deterministic replay in version 0.2 |
| The sandbox server handles one request at a time | Races hide in the sandbox but appear in production | FR-8 warning; writeskew starts at least 4 workers itself |
| Wrong boundary state | The race exists, but the burst cannot trigger it | Read the checked columns from the SQL trace; config overrides; optional LLM assist |
| Nondeterministic routes (random values, clocks) | False findings | Two one-at-a-time baselines (FR-14); normalization; rules-only fallback |
| Generated tests depend on timing | Developers stop trusting them | Tests repeat the burst and print the rate; labelled as timing-based until version 0.2 |
| Other tools add discovery | Less room to stand out | Ship first, publish RaceBench, MCP-first for agents |
| Misuse against servers the user does not own | Harm to others and to our name | Sandbox only; refuses outside databases and hosts |
| Name or trademark conflict | Forced rename later | No tool named writeskew on GitHub, PyPI or npm (checked 18 Oct 2026); formal trademark check before any paid product |
| Scope creep (load testing, more stacks) | The demo slips | The non-goals list; module 2 starts after version 0.1 |
| Exams, festivals or a small team | Weeks slip | A lighter Diwali week; the vertical slice first; cut P1 before P0 |

## Open questions

These need a decision; the first three block week 1.

1. ~~Who owns each workstream, and how many people build version 0.1?~~ *Answered 27 Oct: 4 people, see scrum/team.yaml.*
2. ~~Default burst settings: start at N = 20 and 10 bursts, then tune on RaceBench?~~ *Decided 4 Nov: detect at N = 2 after a warm-up, then one N = 20 burst; ADR-0003 (Accepted).*
3. HTTP/1.1 last-byte synchronization only, or HTTP/2 single-packet sending too, in version 0.1? *HTTP/1.1 only for v0.1 (ADR-0005); revisit after S5 measurements.*
4. ~~License: Apache-2.0 or MIT?~~ *Apache-2.0, ADR-0001.*
5. Second stack after version 0.1: Django ORM (validation-heavy, like the Rails apps in the study) or Express with Prisma?
6. Default model for `--assist`, and must it be a local model?
7. Work with interleave's author on deterministic replay for version 0.2?
8. Public release date: right after the demo, or after the bug disclosures close?
9. Formal trademark check: before launch, or only before a paid offering?

## Glossary

| Term | Meaning |
|---|---|
| Write skew | Two transactions read overlapping data, make separate updates, and commit without seeing each other's update, so a rule breaks (Snapshot isolation). The product is named after it. |
| Lost update | Two writes start from the same old value, and one overwrites the other. |
| Limit overrun | More actions succeed than a limit allows, such as 2 orders for 1 copy. |
| Race window | The time between a request's read and its write. |
| Burst | N copies of a request released at the same moment. |
| Serial equivalence | A concurrent result that some one-at-a-time order could also produce. A result without one is a bug. |
| Boundary state | Seeded data that puts a checked value at its limit, such as stock 1. |
| Oracle | The rule that decides whether a result is wrong. |

## References

1. Bailis et al., *Feral Concurrency Control*, SIGMOD 2015 ([paper](https://amplab.cs.berkeley.edu/wp-content/uploads/2015/06/feral-sigmod2015.pdf), [summary](https://blog.acolyer.org/2015/09/04/feral-concurrency-control-an-empirical-investigation-of-modern-application-integrity/)).
2. Warszawski and Bailis, *ACIDRain*, SIGMOD 2017 ([summary](https://blog.acolyer.org/2017/08/07/acidrain-concurrency-related-attacks-on-database-backed-web-applications/)).
3. [Race condition](https://en.wikipedia.org/wiki/Race_condition) and [Snapshot isolation](https://en.wikipedia.org/wiki/Snapshot_isolation), Wikipedia.
4. Kettle, PortSwigger, [Smashing the state machine](https://portswigger.net/research/smashing-the-state-machine), Black Hat USA 2023.
5. OWASP, [Business Logic Security Cheat Sheet](https://github.com/OWASP/CheatSheetSeries/blob/master/cheatsheets/Business_Logic_Security_Cheat_Sheet.md).
6. [Problem statement](problem-statement.md), draft 2, 18 October 2026.
