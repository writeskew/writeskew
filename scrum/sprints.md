# Sprints at a glance

The full plan is in [`sprints/`](sprints/) and the day-by-day grid in [`CALENDAR.md`](CALENDAR.md). Why this shape: [ADR-0005](../docs/adr/0005-rebaseline-5-sprints.md).

| Sprint | Dates | Gate (checked at the review) | Scrum Master |
|---|---|---|---|
| 0 Kickoff | Sun 1 Nov | Everyone runs the spike; Docker doctor passes (PRD week 1 gate); contracts accepted | Rafi |
| 1 Vertical slice | 2–6 Nov | `writeskew scan` finds the bookshop oversell end to end, right lines; clean twin 0 | Tejas |
| 2 Two more classes | 9–13 Nov (Diwali) | Duplicate creation + lost update found; nondeterministic route not a finding; HTML report v0 | Pawan |
| 3 Retries, async, tests | 16–20 Nov | Retry duplication via stub calls; async app works; generated test fails on planted | Javeria |
| 4 Prove the fix, serve agents | 23–27 Nov | Tests fail before / pass after; `verify` → Fix verified; MCP from Claude Code; RaceBench measured | Rafi |
| 5 Measure, hunt, release | 30 Nov–4 Dec | Held-out numbers; ≥ 6 public apps scanned privately; 0.1.0 on PyPI; site live | Tejas |
| — | Sat 5 Dec | Dress rehearsal | |
| — | **Sun 6 Dec** | **Demo** | |

## What each person builds, by sprint

| | Tejas (A) | Pawan (B) | Rafi (C + D) | Javeria (E) |
|---|---|---|---|---|
| 1 | OpenAPI routes, SQL hook, dry run, targets | Docker sandbox, snapshot, hook mount + guard, seeding + identities, doctor | Burst engine, serial + normalize, compare + evidence, `scan`, terminal/JSON | Tokens, report mock, explanation copy, README diagram |
| 2 | Catalog, duplicate + lost-update rules, boundary inputs, better inputs | Bookshop new bugs, auth detection, class seeding, held-out batch 1 + e2e CI | Nondeterminism + dupes, evidence + identity modes, timeline, HTML report + `show` | Report visuals, timeline, template, landing wireframe |
| 3 | Async hook, retry targets, write-line attribution, fewer false targets | Third-party stubs, couponshop (async), real concurrency check | Stub calls in oracle, detection policy, `writeskew.testing` + pytest generator, report v1 | Landing page, simulation port, mark + social cards |
| 4 | Real-world readiness, attribution ≥ 90%, speed, target reasons | Ledger app, `measure.py`, held-out batch 2, install + release dry run | `verify`, MCP server, Claude Code skill + agent loop, tests pass after fix | Docs site, two key docs pages, report a11y, demo storyboard |
| 5 | Bug hunt ×2, fixes, limitations, rehearsal on 2nd machine | Held-out measurement, bug hunt ×2, release pipeline, release day | Tune defaults, README, bug hunt ×2 + disclosures, freeze + go/no-go, report | Recording, site deploy, launch visuals, demo slides |

Stretch pool (P1, only if time allows): risk ranking (FR-5), shrinking (FR-19), `--changed` (FR-6), GitHub Action (FR-27), `writeskew init`.
