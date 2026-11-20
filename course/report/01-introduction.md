# 1. Introduction

## 1.1 Problem Statement

Web applications are routinely tested one request at a time. Developers click through endpoints locally, continuous integration (CI) suites run unit and integration tests sequentially, and AI coding agents verify the handlers they write by issuing single HTTP requests. Production traffic does not arrive sequentially: real users and automated retries hit the same endpoint at the same instant.

When concurrent requests execute unprotected "check, then write" application logic against a database (most commonly PostgreSQL under its default `READ COMMITTED` isolation level), two requests can read the same pre-condition state before either commits its update. As a result:

- the last item in stock is sold twice (**limit overrun**),
- a single-use coupon is redeemed multiple times (**limit overrun**),
- two concurrent accounts are created with the same email address (**duplicate creation**),
- two simultaneous balance deposits overwrite one another (**lost update**), or
- a client retry triggers duplicate charges or notifications (**retry duplication**).

Every sequential test passes, yet corrupted state reaches production and is difficult to reproduce afterwards. Empirical security and database research confirms that these defects are widespread:

- **Feral Concurrency Control** (Bailis et al., SIGMOD 2015) analysed 67 open-source Ruby on Rails applications and found that application-level validations were 13.6 times more common than database transactions; under concurrent load, a uniqueness validation alone let roughly 700 duplicate records through.
- **ACIDRain** (Warszawski and Bailis, SIGMOD 2017) uncovered 22 concurrency-related anomalies across 12 popular self-hosted e-commerce platforms that collectively power over 60% of the top 1 million e-commerce sites.

Existing tools leave a clear gap ([`docs/problem-statement.md`](../../docs/problem-statement.md)). Security race-testing tools (such as Turbo Intruder, `race-the-web`, and `h2spacex`) and small developer utilities (`raceproof`, `interleave`, `idempotency-tester`) require a human to already know which endpoint can race, specify the request payload, and define what constitutes a valid outcome. Static scanners emit unverified pattern warnings without proving exploitability against a live database, while academic log analysers such as ACIDRain's 2AD have no public developer CLI. Moreover, as AI coding agents increasingly author backend handlers, they repeat the single-request testing blind spot unless given a deterministic concurrency tool.

**writeskew** closes this gap: given an application repository (or running service with an OpenAPI schema) and its PostgreSQL database, it discovers check-then-write targets automatically, sends synchronized concurrent bursts inside a controlled Docker sandbox, proves race bugs via serial-equivalence violations, pinpoints the exact read and write lines, and generates failing pytest regression tests.

## 1.2 Objectives

The version 0.1 objectives and ordered engineering principles from [`docs/PRD.md`](../../docs/PRD.md) are:

### Product Goals (v0.1)

1. **Zero hand-written scenarios:** Discover data-changing endpoints and read-then-write race targets automatically without user-written tests or assertions.
2. **Database-backed proof:** Prove every reported vulnerability against a real PostgreSQL database by contrasting a sequential baseline with synchronized bursts, showing the concrete data difference.
3. **Precise code attribution:** Pinpoint the HTTP route, handler function, and exact source file and line numbers of both the read and the write queries (`FR-20`).
4. **Actionable regression tests:** Leave one generated `pytest` file per finding (`writeskew.testing`) that fails before a fix and passes once fixed (`FR-24`).
5. **CI and agent-loop speed:** Complete a first scan of the reference application in under 2 minutes after setup (`NFR`), enabling interactive use by developers, CI pipelines, and AI coding agents.
6. **Deterministic core without an LLM:** Perform route mapping, target selection, boundary seeding, burst execution, and oracle comparison deterministically without requiring any Large Language Model.

### Guiding Principles (Priority Order)

1. **Proof over suspicion** — A pattern match alone is marked *Suspected* and never fails a build; only violations reproduced in at least 2 bursts become *Reproduced* findings.
2. **Zero scenarios** — Configuration (`writeskew.toml`) exists solely for overrides.
3. **Safe by default** — Execution happens exclusively inside a writeskew-controlled Docker sandbox; external databases and unowned hosts are unconditionally refused.
4. **Deterministic core** — Detection and proof never depend on probabilistic model output.
5. **Seconds, not hours** — Bursts use small synchronized batches (~2 to 20 requests), not protracted load tests.
6. **Local and private** — No source code, data, or telemetry leaves the developer's machine.
7. **Explain like a teacher** — Every finding presents a plain-language timeline showing who read what, who wrote what, and why the race window broke the invariant.

## 1.3 Scope

### In Scope (v0.1)

- **Target stack:** Python 3.11+ applications built with FastAPI, SQLAlchemy 2.x (both synchronous `psycopg` and asynchronous `asyncpg` engines), PostgreSQL 14+, and Docker Compose v2.
- **Discovery (`src/writeskew/discovery/`, `src/writeskew/agent/`):** OpenAPI 3.x route mapping (`POST`, `PUT`, `PATCH`, `DELETE`), PostgreSQL `pg_catalog` schema/constraint inspection, dry-run tracing via an in-app SQLAlchemy/Starlette hook, and rule-based target identification with safe-pattern filtering.
- **Sandbox (`src/writeskew/sandbox/`):** Compose override on an internal network with no host ports, no outside network egress (`writeskew doctor`), database DSN refusal guard, snapshot/restore, automatic boundary seeding and user identity synthesis, and local HTTPS third-party stubs (Stripe, Razorpay, SendGrid, Twilio).
- **Execution & Oracle (`src/writeskew/execution/`, `src/writeskew/oracle/`):** Pre-opened TCP sockets with HTTP/1.1 last-byte synchronization, double one-at-a-time nondeterminism check, normalized database/status/stub comparison, evidence levels (*Reproduced*, *Fix verified*, *Suspected*), and real-trace timeline construction.
- **Outputs & Agent Integration (`src/writeskew/output/`, `src/writeskew/mcp/`):** Terminal summary with non-zero exit code on reproduced bugs, single-file offline HTML report, JSON report validated against [`docs/report.schema.json`](../../docs/report.schema.json), `writeskew show`, `writeskew verify` (50 bursts), generated `pytest` regression tests, and an MCP stdio server (`writeskew mcp`).
- **Benchmark (`racebench/`):** Three public benchmark apps (`bookshop`, `couponshop`, `ledger`) with planted and clean twins, plus a private held-out suite (`writeskew/racebench-heldout`) and measurement script (`racebench/measure.py`).

### Out of Scope (v0.1 Non-Goals)

- **Load and capacity testing:** Deferred to Module 2 after v0.1 ([`docs/ROADMAP.md`](../../docs/ROADMAP.md)).
- **Other frameworks or databases:** Django ORM, Express/Prisma, and non-PostgreSQL databases wait for v0.3+.
- **Asynchronous job queues and multi-database races:** Message brokers, background workers, and cross-database transactions are excluded in v0.1.
- **Browser and UI testing:** Only HTTP/JSON API routes are tested.
- **Unowned or production servers:** Running writeskew bursts against production or third-party servers is strictly prohibited ([`SECURITY.md`](../../SECURITY.md)).
- **Deterministic schedule replay:** Planned for v0.2; v0.1 generated tests use repeated synchronized bursts (`tests` carry a timing-based notice).
- **Automated source patching:** writeskew suggests fixes and exposes findings via MCP; a human developer or external agent applies and verifies the code change.

## 1.4 Assumptions

1. **Docker environment:** The user's workstation or CI runner has Docker Engine and Docker Compose v2 available, with at least ~8 GB RAM to run the app, PostgreSQL, stub, and driver containers side by side.
2. **Standard FastAPI & SQLAlchemy structure:** Target applications expose an OpenAPI schema at `/openapi.json`, boot via a `docker-compose.yml` file, and use SQLAlchemy 2.x engines or Starlette/FastAPI ASGI handlers that the in-app `sitecustomize` hook can observe.
3. **Seedable synthetic state:** Database tables can be initialized or reset safely inside the sandbox using synthetic data, and routes accept OpenAPI-derived, foreign-key-heuristic, or minimal `writeskew.toml` override inputs.
4. **Network isolation:** Because the sandbox forces an internal-only Docker network and redirects known payment/messaging hosts to local stubs, no real user data, API keys, or external services are touched during scanning.
5. **Fixed v0.1 schedule & workload:** The four-person team contributes roughly 2 hours per weekday (plus four scheduled course-doc days per [ADR-0009](../../docs/adr/0009-saturday-course-doc-days.md)) toward the fixed **6 December 2026** demonstration date, with P1 features placed in a stretch pool ([ADR-0005](../../docs/adr/0005-rebaseline-5-sprints.md)).

## 1.5 Stakeholders and Their Needs

Table 1.1 summarizes the primary stakeholders of **writeskew** and what each group needs from the v0.1 release and documentation.

| # | Stakeholder | Role / Context | Key Needs from writeskew |
|---|---|---|---|
| 1 | **Backend Developers (Indie & Startup)** | Build FastAPI/PostgreSQL endpoints handling stock, coupons, wallets, or payments | Run one command (`writeskew scan .`) with zero test setup; receive fast (< 2 min), noise-free proof of race bugs; see exact read/write file:line pointers and a failing `pytest` test to prevent regressions. |
| 2 | **AI Coding Agents (Claude Code, Cursor)** | Author and modify backend route handlers autonomously | Invoke deterministic concurrency checks via MCP (`writeskew_scan`, `writeskew_list_findings`, `writeskew_get_finding`, `writeskew_verify`); receive compact JSON timelines and fix suggestions; verify fixes to `Fix verified` (0/50 bursts) in seconds. |
| 3 | **Maintainers of Applications Under Test** | Maintain open-source or team FastAPI repositories evaluated during CI or the v0.1 bug hunt | Guarantee safety (no production targets, local copies only, strict DSN guard, private security disclosure before publication); keep CI checks fast (`--changed` / targeted routes) with zero false alarms on fixed code. |
| 4 | **Open-Source Community & CI Engineers** | Adopt, audit, extend, and run writeskew in GitHub Actions pipelines | Clear Apache-2.0 licensing, minimal pinned supply-chain dependencies (no LiteLLM), reproducible RaceBench benchmark numbers (`recall`, `attribution`, `stability`, `0 false alarms`), and documented JSON schema ([`docs/report.schema.json`](../../docs/report.schema.json)). |
| 5 | **Course Instructor & Academic Evaluators** | Evaluate the Software Engineering CCA deliverables and 6 Dec 2026 live demo | Complete traceability from requirements (`PRD.md`) to Scrum sprints, GitHub issues/PRs, Jira board (`SKEW`), architecture/design models (DFD, data dictionary, sequence, state, architecture), ethics checklist, and individual contribution evidence. |
| 6 | **Students & Junior Backend Developers** | Learn concurrency failure modes (`write skew`, `lost update`, `limit overrun`, `retry duplication`) | Plain-language explanations and an accessible, visual timeline in the single-file HTML report showing how overlapping reads and commits break invariants. |
