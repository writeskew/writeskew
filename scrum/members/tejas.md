# Tejas — @tejas38206

Lanes: A Discovery. Roles: maintainer. Default reviewer: @Mustaqeem-Rafi.

Every day: open your AI agent in the repo and say **"I am Tejas. Do today's task."** (or run `make today WHO=tejas`).

| Dates | Task | Size | Depends on |
|---|---|---|---|
| Sun 01 Nov | `S0-A-01` Run the week 1 spike on your machine and record the results | S | — |
| Mon 02 Nov | `S1-A-01` Map OpenAPI routes and mark the ones that change data | S | — |
| Tue 03 Nov → Wed 04 Nov | `S1-A-02` In-app SQL hook — every statement with its request ID and line of code | L | — |
| Thu 05 Nov | `S1-A-03` Dry run — one valid request per data-changing route, traced | M | S1-A-01, S1-A-02 |
| Fri 06 Nov | `S1-A-04` Find read-then-write targets (FR-4) and the Discovery class | M | S1-A-01 |
| Mon 09 Nov → Tue 10 Nov | `S2-A-01` Read constraints from the database catalog (FR-2) | M | — |
| Wed 11 Nov | `S2-A-02` Target rules for duplicate creation, lost update, and the protections | L | S2-A-01, S2-B-01 |
| Thu 12 Nov | `S2-A-03` Seen values for boundaries, and route skip reasons | M | S1-A-03 |
| Fri 13 Nov | `S2-A-04` Better dry-run inputs — examples, enums, formats, path params | M | S1-A-03 |
| Mon 16 Nov | `S3-A-01` Async engines and async handlers in the hook | M | — |
| Tue 17 Nov | `S3-A-02` Retry targets — idempotency keys and third-party calls | M | — |
| Wed 18 Nov → Thu 19 Nov | `S3-A-03` Point the write at the line that changed the value, not at commit() | L | — |
| Fri 20 Nov | `S3-A-04` Fewer false targets — Suspected quality pass | M | — |
| Mon 23 Nov | `S4-A-01` Discovery on real-world FastAPI apps (local copies) | M | — |
| Tue 24 Nov → Wed 25 Nov | `S4-A-02` Attribution accuracy on all RaceBench apps (target ≥ 90%) | L | S3-A-03 |
| Thu 26 Nov | `S4-A-03` Discovery speed budget | S | — |
| Fri 27 Nov | `S4-A-04` Explain targets in plain words for the report | S | — |
| Mon 30 Nov → Tue 01 Dec | `S5-A-01` Bug hunt — 2 public FastAPI apps, local copies only | L | — |
| Wed 02 Dec | `S5-A-02` Fix the discovery problems found in the hunt | M | — |
| Thu 03 Dec | `S5-A-03` Freeze day — release blockers only, and "what writeskew can't see yet" | S | — |
| Fri 04 Dec | `S5-A-04` Rehearsal prep — run the full demo on your own machine | S | — |
| stretch | `S3-A-90` Rank targets by risk (FR-5) | M | — |
| stretch | `S4-A-90` --changed — only routes whose handlers changed (FR-6) | M | — |
