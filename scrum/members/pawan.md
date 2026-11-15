# Pawan — @Pawanrudupa

Lanes: B Sandbox, CI and RaceBench. Roles: maintainer, heldout-author. Default reviewer: @theo-73.

Every day: open your AI agent in the repo and say **"I am Pawan. Do today's task."** (or run `make today WHO=pawan`).

| Dates | Task | Size | Depends on |
|---|---|---|---|
| Sun 01 Nov | [S0-B-01](https://github.com/writeskew/writeskew/issues/2) Prove the sandbox in Docker — the egress block, 4 workers, and the burst gate | M | — |
| Mon 02 Nov | [S1-B-01](https://github.com/writeskew/writeskew/issues/6) DockerSandbox — start the app under writeskew's own Compose override | M | — |
| Tue 03 Nov | [S1-B-02](https://github.com/writeskew/writeskew/issues/10) Snapshot and restore the database before every run (FR-9) | M | S1-B-01 |
| Wed 04 Nov | [S1-B-03](https://github.com/writeskew/writeskew/issues/13) Mount the SQL hook, share the trace folder, and refuse outside databases | M | S1-B-01 |
| Thu 05 Nov | [S1-B-04](https://github.com/writeskew/writeskew/issues/16) Boundary seeding and identities (FR-10, FR-11) | M | S1-B-01 |
| Fri 06 Nov | [S1-B-05](https://github.com/writeskew/writeskew/issues/20) writeskew doctor — Docker, egress block with a control, and workers | M | S1-B-01 |
| Mon 09 Nov → Tue 10 Nov | [S2-B-01](https://github.com/writeskew/writeskew/issues/24) Bookshop: plant duplicate creation, lost update and a nondeterministic route | M | — |
| Wed 11 Nov | [S2-B-02](https://github.com/writeskew/writeskew/issues/28) Identities without config — detect common FastAPI auth | M | S1-B-04 |
| Thu 12 Nov | [S2-B-03](https://github.com/writeskew/writeskew/issues/32) Seeding for duplicate creation and lost update | M | S2-B-01, S1-B-04 |
| Fri 13 Nov | [S2-B-04](https://github.com/writeskew/writeskew/issues/36) Held-out set, batch 1 (private) and e2e CI for the bookshop | M | — |
| Mon 16 Nov → Tue 17 Nov | [S3-B-01](https://github.com/writeskew/writeskew/issues/40) Third-party stubs that record every call | L | — |
| Wed 18 Nov → Thu 19 Nov | [S3-B-02](https://github.com/writeskew/writeskew/issues/46) RaceBench app 2: couponshop (async) | L | S3-B-01 |
| Fri 20 Nov | [S3-B-03](https://github.com/writeskew/writeskew/issues/50) Measure real concurrency instead of counting workers (FR-8) | M | S1-B-05 |
| Sat 21 Nov | [S3-B-04](https://github.com/writeskew/writeskew/issues/143) Risk register and responsibility matrix | S | — |
| Mon 23 Nov → Tue 24 Nov | [S4-B-01](https://github.com/writeskew/writeskew/issues/56) RaceBench app 3: ledger (sync, service layer, raw SQL) | L | — |
| Wed 25 Nov | [S4-B-02](https://github.com/writeskew/writeskew/issues/60) racebench/measure.py — the PRD's success metrics | M | — |
| Thu 26 Nov | [S4-B-03](https://github.com/writeskew/writeskew/issues/64) Held-out set, batch 2 (private) | M | S2-B-04 |
| Fri 27 Nov | [S4-B-04](https://github.com/writeskew/writeskew/issues/68) Clean-machine install check and the release workflow (dry run) | M | — |
| Sat 28 Nov | [S4-B-05](https://github.com/writeskew/writeskew/issues/147) Architecture and deployment diagram, with scalability notes | M | — |
| Mon 30 Nov | [S5-B-01](https://github.com/writeskew/writeskew/issues/75) Measure on the held-out set and publish the numbers | M | — |
| Tue 01 Dec → Wed 02 Dec | [S5-B-02](https://github.com/writeskew/writeskew/issues/78) Bug hunt — 2 public FastAPI apps, local copies only | L | — |
| Thu 03 Dec | [S5-B-03](https://github.com/writeskew/writeskew/issues/84) Release pipeline to PyPI, signed and attested | M | S4-B-04 |
| Fri 04 Dec | [S5-B-04](https://github.com/writeskew/writeskew/issues/88) Release day — publish 0.1.0 and set up the demo machine | M | S5-B-03 |
| Sat 05 Dec | [S5-B-05](https://github.com/writeskew/writeskew/issues/151) Access check and viva prep: Jira, repo and diagrams | S | — |
| stretch | [S4-B-90](https://github.com/writeskew/writeskew/issues/72) GitHub Action (FR-27) | M | — |
