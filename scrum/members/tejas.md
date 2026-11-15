# Tejas — @theo-73

Lanes: A Discovery. Roles: maintainer. Default reviewer: @Mustaqeem-Rafi.

Every day: open your AI agent in the repo and say **"I am Tejas. Do today's task."** (or run `make today WHO=tejas`).

| Dates | Task | Size | Depends on |
|---|---|---|---|
| Sun 01 Nov | [S0-A-01](https://github.com/writeskew/writeskew/issues/1) Run the week 1 spike on your machine and record the results | S | — |
| Mon 02 Nov | [S1-A-01](https://github.com/writeskew/writeskew/issues/5) Map OpenAPI routes and mark the ones that change data | S | — |
| Tue 03 Nov → Wed 04 Nov | [S1-A-02](https://github.com/writeskew/writeskew/issues/9) In-app SQL hook — every statement with its request ID and line of code | L | — |
| Thu 05 Nov | [S1-A-03](https://github.com/writeskew/writeskew/issues/15) Dry run — one valid request per data-changing route, traced | M | S1-A-01, S1-A-02 |
| Fri 06 Nov | [S1-A-04](https://github.com/writeskew/writeskew/issues/19) Find read-then-write targets (FR-4) and the Discovery class | M | S1-A-01 |
| Mon 09 Nov → Tue 10 Nov | [S2-A-01](https://github.com/writeskew/writeskew/issues/23) Read constraints from the database catalog (FR-2) | M | — |
| Wed 11 Nov | [S2-A-02](https://github.com/writeskew/writeskew/issues/27) Target rules for duplicate creation, lost update, and the protections | L | S2-A-01, S2-B-01 |
| Thu 12 Nov | [S2-A-03](https://github.com/writeskew/writeskew/issues/31) Seen values for boundaries, and route skip reasons | M | S1-A-03 |
| Fri 13 Nov | [S2-A-04](https://github.com/writeskew/writeskew/issues/35) Better dry-run inputs — examples, enums, formats, path params | M | S1-A-03 |
| Mon 16 Nov | [S3-A-01](https://github.com/writeskew/writeskew/issues/39) Async engines and async handlers in the hook | M | — |
| Tue 17 Nov | [S3-A-02](https://github.com/writeskew/writeskew/issues/43) Retry targets — idempotency keys and third-party calls | M | — |
| Wed 18 Nov → Thu 19 Nov | [S3-A-03](https://github.com/writeskew/writeskew/issues/45) Point the write at the line that changed the value, not at commit() | L | — |
| Fri 20 Nov | [S3-A-04](https://github.com/writeskew/writeskew/issues/49) Fewer false targets — Suspected quality pass | M | — |
| Sat 21 Nov | [S3-A-05](https://github.com/writeskew/writeskew/issues/142) DFD Level 0, 1 and 2 | M | — |
| Mon 23 Nov | [S4-A-01](https://github.com/writeskew/writeskew/issues/55) Discovery on real-world FastAPI apps (local copies) | M | — |
| Tue 24 Nov → Wed 25 Nov | [S4-A-02](https://github.com/writeskew/writeskew/issues/59) Attribution accuracy on all RaceBench apps (target ≥ 90%) | L | S3-A-03 |
| Thu 26 Nov | [S4-A-03](https://github.com/writeskew/writeskew/issues/63) Discovery speed budget | S | — |
| Fri 27 Nov | [S4-A-04](https://github.com/writeskew/writeskew/issues/67) Explain targets in plain words for the report | S | — |
| Sat 28 Nov | [S4-A-05](https://github.com/writeskew/writeskew/issues/146) Data dictionary | S | S3-A-05 |
| Mon 30 Nov → Tue 01 Dec | [S5-A-01](https://github.com/writeskew/writeskew/issues/74) Bug hunt — 2 public FastAPI apps, local copies only | L | — |
| Wed 02 Dec | [S5-A-02](https://github.com/writeskew/writeskew/issues/80) Fix the discovery problems found in the hunt | M | — |
| Thu 03 Dec | [S5-A-03](https://github.com/writeskew/writeskew/issues/83) Freeze day — release blockers only, and "what writeskew can't see yet" | S | — |
| Fri 04 Dec | [S5-A-04](https://github.com/writeskew/writeskew/issues/87) Rehearsal prep — run the full demo on your own machine | S | — |
| Sat 05 Dec | [S5-A-05](https://github.com/writeskew/writeskew/issues/150) Consistency review: requirements, DFDs and design agree | S | — |
| stretch | [S3-A-90](https://github.com/writeskew/writeskew/issues/53) Rank targets by risk (FR-5) | M | — |
| stretch | [S4-A-90](https://github.com/writeskew/writeskew/issues/71) --changed — only routes whose handlers changed (FR-6) | M | — |
