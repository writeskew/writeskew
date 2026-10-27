# ADR-0005: Five sprints from 1 November; demo stays 6 December; P1 becomes stretch

- **Status:** Accepted
- **Date:** 2026-10-27
- **Deciders:** Rafi, with the team

## Context
The PRD planned 7 build weeks from 19 October. Only the week 1 spike was done by 27 October. The team works 5 weekdays at about 2 hours a day. Diwali is on Sunday 8 November.

## Decision
We will start the build on **Sunday 1 November** (kickoff) and run **5 one-week sprints** (Monday to Friday), keeping the **6 December** demo:

| Sprint | Dates | Gate (from the PRD weeks) |
|---|---|---|
| 0 | Sun 1 Nov | Kickoff: everyone runs the spike; contracts accepted |
| 1 | 2–6 Nov | `writeskew scan` finds the oversell end to end, right lines, 0 on the clean twin (PRD week 2, plus week 1's doctor) |
| 2 | 9–13 Nov (Diwali week, lighter Mon–Tue) | Duplicate creation and lost update found; nondeterminism check; HTML report v0 (PRD week 3) |
| 3 | 16–20 Nov | Retry duplication via stub calls; evidence levels; async engine; pytest generator v0 (PRD week 4) |
| 4 | 23–27 Nov | Tests fail before a fix, pass after; `verify` and MCP from Claude Code; RaceBench apps 2–3 (PRD weeks 5 + 6, part) |
| 5 | 30 Nov–4 Dec | Held-out measured; public apps scanned; README, demo, 0.1.0 release (PRD weeks 6 + 7) |
| — | Sat 5 Dec | Dress rehearsal |
| — | Sun 6 Dec | Demo |

**P1 requirements (FR-5, 6, 15, 17, 19, 27, 29) are stretch.** They have tasks, marked `stretch: true`, scheduled after the P0 work of the same lane. When time runs short, a stretch task moves to v0.2 and nothing else slips.

HTTP/1.1 last-byte synchronization only in v0.1 (PRD open question 3).

The real-bug hunt shrinks from 10 public apps to **at least 6** (2 per developer) in S5. The goal of 3 real bugs stays, but it is not a gate.

## Consequences
- Every week's gate is still checked at the review. A failed gate means the next sprint starts by finishing it, and the lowest-priority task of that sprint moves to stretch.
- The retry class depends on FR-15 behaviour. Identical copies with the same idempotency key give that in v0.1, so FR-15 as a separate "resend while running" mode stays stretch.
