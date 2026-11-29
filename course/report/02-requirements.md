# 2. Requirements and Traceability

The canonical Software Requirements Specification is [`docs/PRD.md`](../../docs/PRD.md). Per [ADR-0005](../../docs/adr/0005-rebaseline-5-sprints.md) (27 October 2026), all **21 P0 functional requirements** ship in v0.1, while **P1 requirements** (`FR-5`, `FR-6`, `FR-15`, `FR-17`, `FR-19`, `FR-27`, `FR-29`) are tracked as stretch goals or partially covered through v0.1 mechanisms (`ADR-0005` note on `FR-15`), and **P2** (`FR-28`) waits for v0.2. [ADR-0003](../../docs/adr/0003-burst-defaults.md) updates `FR-13` defaults from `N = 20, 10 bursts` to warm-up + `N = 2` detection (up to 10 bursts, stop at 2 violations) + one `N = 20` impact burst.

## 2.1 Functional Requirements (`FR-1` to `FR-29`)

| No. | ID | Area | Requirement | Priority | Delivering Task IDs |
|---:|---|---|---|---|---|
| 1 | `FR-1` | Discovery | Read the app's OpenAPI schema (FastAPI generates it) and list routes that change data (`POST`, `PUT`, `PATCH`, `DELETE`). | P0 | `S1-A-01` |
| 2 | `FR-2` | Discovery | Read database/SQLAlchemy schema metadata: tables, unique and check constraints, foreign keys, and numeric columns. | P0 | `S2-A-01` |
| 3 | `FR-3` | Discovery | Run each data-changing route once in the sandbox with valid inputs (OpenAPI examples, schema synthesis, or overrides) and record every SQL statement per request with its call site. | P0 | `S1-A-02`, `S1-A-03`, `S1-B-03`, `S2-A-03`, `S2-A-04`, `S3-A-01` |
| 4 | `FR-4` | Discovery | Mark a route as a target when a request reads a table and later writes the same table without a row lock (`SELECT ... FOR UPDATE`), conditional atomic update, or covering unique constraint. | P0 | `S1-A-04`, `S2-A-02`, `S3-A-02`, `S3-A-04` |
| 5 | `FR-5` | Discovery | Rank targets by risk: money, stock and quota columns, uniqueness checks, and counters first. | P1 *(stretch)* | `S3-A-90` |
| 6 | `FR-6` | Discovery | `--changed` limits the scan to routes whose handlers changed in the current git diff. | P1 *(stretch)* | `S4-A-90` |
| 7 | `FR-7` | Sandbox | Start the app with Docker Compose under writeskew's own override: internal network, third-party stubs, resource limits, and at least 4 concurrent workers. | P0 | `S0-B-01`, `S1-B-01`, `S1-B-03`, `S1-B-05`, `S3-B-01` |
| 8 | `FR-8` | Sandbox | Warn when the app server handles one request at a time, hiding races that production would show (measured via real request overlap). | P0 | `S0-B-01`, `S1-B-05`, `S3-B-03` |
| 9 | `FR-9` | Sandbox | Snapshot the database and restore it before every run. | P0 | `S1-B-02` |
| 10 | `FR-10` | Sandbox | Seed boundary state for each target: put checked values at their limit (stock 1, coupon unused, balance equal to one withdrawal), overridable in config. | P0 | `S1-B-04`, `S2-A-03`, `S2-B-03` |
| 11 | `FR-11` | Sandbox | Support two identity modes: one user sends every copy (`same-user`), or each copy comes from a different seeded user (`many-users`). | P0 | `S1-B-04`, `S2-B-02`, `S2-C-02` |
| 12 | `FR-12` | Execution | One-at-a-time run: from the snapshot, send `N` copies of the request in sequence and record the result. | P0 | `S1-C-02` |
| 13 | `FR-13` | Execution | Burst run: restore the snapshot and send the same `N` copies simultaneously with pre-opened connections and last-byte synchronization (updated defaults in ADR-0003: warm-up, `N = 2` up to 10 bursts, `N = 20` impact). | P0 | `S0-A-01`, `S0-B-01`, `S1-C-01`, `S3-C-02`, `S5-C-01` |
| 14 | `FR-14` | Execution | Run the one-at-a-time baseline twice; if the two results differ, mark the route nondeterministic and do not report burst differences as races. | P0 | `S2-C-01` |
| 15 | `FR-15` | Execution | Retry mode: resend a request with the same idempotency key (delivered in v0.1 via identical `Idempotency-Key` burst copies per ADR-0005; separate in-flight resend stays stretch). | P1 *(ADR-0005)* | `S3-A-02`, `S3-C-01` |
| 16 | `FR-16` | Oracle | Serial-equivalence check: compare burst vs. one-at-a-time results after normalization (row counts, numeric sums, duplicate column counts, response status sets, and third-party stub call counts). | P0 | `S1-C-02`, `S1-C-03`, `S2-C-01`, `S3-B-01`, `S3-C-01` |
| 17 | `FR-17` | Oracle | Rules check: propose/check schema-derived invariants (unique email/code, non-negative bounds) with one-time approval (deferred to v0.2 per ADR-0005; catalog inspection & nondeterminism guard lay groundwork). | P1 *(deferred)* | `S2-A-01`, `S2-C-01` |
| 18 | `FR-18` | Evidence | Repeat each violation across bursts and report the rate (e.g., `2 of 2 bursts` or `7 of 10 bursts`). | P0 | `S1-C-03`, `S2-C-02`, `S3-C-02`, `S5-C-01` |
| 19 | `FR-19` | Evidence | Shrink each violation to the smallest `N` that still reproduces it (often `2`). | P1 *(stretch)* | `S3-C-90` |
| 20 | `FR-20` | Evidence | Show the route, handler, and source file and line of the read and the write from the SQL call-site hook. | P0 | `S1-A-02`, `S1-A-04`, `S3-A-03`, `S4-A-02` |
| 21 | `FR-21` | Evidence | Explain each finding as a plain-language timeline: who read what, who wrote what, and what data resulted. | P0 | `S1-E-03`, `S2-C-03`, `S2-D-01`, `S4-A-04` |
| 22 | `FR-22` | Output | Print a terminal summary and exit with a non-zero code when any finding is `Reproduced`. | P0 | `S1-D-01`, `S1-D-02` |
| 23 | `FR-23` | Output | Write a single-file, offline HTML report and a schema-validated JSON report file. | P0 | `S1-D-02`, `S2-D-01`, `S3-D-02` |
| 24 | `FR-24` | Output | Generate one `pytest` regression test per finding that runs the burst and checks serial equivalence (fails before fix, passes after). | P0 | `S3-D-01`, `S4-D-03` |
| 25 | `FR-25` | Output | `writeskew verify WS-001` reruns the burst 50 times after a fix; 0 violations marks the finding `Fix verified`. | P0 | `S4-C-01` |
| 26 | `FR-26` | Output | Provide an MCP server (`writeskew mcp`) with tools to scan, list findings, get a finding, and verify a fix. | P0 | `S4-D-01` |
| 27 | `FR-27` | Output | Provide a GitHub Action that runs `writeskew scan --changed` on pull requests. | P1 *(stretch)* | `S4-B-90` |
| 28 | `FR-28` | Output | SARIF output for GitHub code-scanning alerts (deferred to v0.2 per `docs/ROADMAP.md`; structured JSON schema delivered in `S3-D-02`). | P2 *(deferred)* | `S3-D-02` |
| 29 | `FR-29` | Assist | Optional `--assist` LLM proposals for inputs/rules/fixes (deferred to v0.2 per ADR-0005; deterministic input synthesis and MCP agent loop cover v0.1). | P1 *(deferred)* | `S2-A-04`, `S4-D-01` |

## 2.2 Non-Functional Requirements (`NFR-1` to `NFR-9`)

Non-functional targets are drawn from [`docs/PRD.md`](../../docs/PRD.md) ("Non-functional requirements" and "Success metrics") and verified on RaceBench before the 6 December 2026 release.

| No. | ID | Area | Requirement | Target / Bar | Delivering Task IDs |
|---:|---|---|---|---|---|
| 1 | `NFR-1` | Speed | First full scan of the reference application after setup completes. | Under 2 minutes | `S3-C-02`, `S4-A-03`, `S4-B-02` |
| 2 | `NFR-2` | Speed | Single-route scan with default burst settings. | Under 15 seconds | `S1-C-03`, `S3-C-02` |
| 3 | `NFR-3` | Accuracy | Zero false alarms (`Reproduced` findings) on clean RaceBench twin apps; recall per class ≥ 80% on held-out set; attribution accuracy ≥ 90%. | 0 false alarms; ≥ 80% recall; ≥ 90% attribution | `S2-A-02`, `S2-C-01`, `S3-A-04`, `S4-A-02`, `S4-B-02`, `S5-B-01` |
| 4 | `NFR-4` | Stability | Identical `Reproduced` findings across 3 repeat scans of the same benchmark apps. | At least 95% | `S3-C-02`, `S4-B-02`, `S5-B-01`, `S5-C-01` |
| 5 | `NFR-5` | Compatibility | Supported language, framework, ORM, database, and container runtime versions. | Python 3.11+, FastAPI, SQLAlchemy 2.x (sync & async), PostgreSQL 14+, Docker Compose v2 | `S1-B-01`, `S3-A-01`, `S3-B-02`, `S4-A-01` |
| 6 | `NFR-6` | Installability | Clean-machine installation via `pipx` or `uv tool` with Docker as the only system prerequisite. | Under 5 minutes | `S4-B-04`, `S5-B-03`, `S5-B-04` |
| 7 | `NFR-7` | Resource Budget | Runs app containers, PostgreSQL, stubs, and burst driver concurrently on a standard developer laptop. | 8 GB RAM host | `S1-B-01`, `S1-B-02`, `S3-C-02` |
| 8 | `NFR-8` | Privacy & Safety | Zero telemetry, zero external network egress from the app sandbox, strict refusal of non-sandbox database DSNs, and no data leaving the machine. | Default (unconditionally enforced) | `S1-B-03`, `S1-B-05`, `S3-B-01` |
| 9 | `NFR-9` | Licensing & Supply Chain | Open-source project license, offline/OFL report typography, pinned dependencies, and explicit exclusion of LiteLLM. | Apache-2.0 license; SIL OFL 1.1 fonts; pinned hashes | `S0-C-01`, `S1-E-01`, `S5-D-03` |
