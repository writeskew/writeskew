# 8. Conclusion, Limitations, and References

## 8.1 Summary of Achievements (v0.1)

**writeskew** v0.1 delivers an open-source, deterministic command-line tool, regression test generator, and Model Context Protocol (MCP) server that detects and proves check-then-write race conditions in FastAPI + SQLAlchemy 2 + PostgreSQL web applications without requiring user-written scenarios.

Across five Scrum sprints from 1 November to 5 December 2026 (`102` planned tasks including `5` stretch items across five contracts-first lanes), the team implemented and integrated:

1. **Automated target discovery and source attribution (`src/writeskew/discovery/`, `src/writeskew/agent/`):** OpenAPI 3.x route mapping (`POST`, `PUT`, `PATCH`, `DELETE`), PostgreSQL `pg_catalog` constraint inspection, dry-run tracing via an in-app SQLAlchemy 2 sync/async hook, risk-ranked target selection (`FR-5`), `--changed` diff scoping (`FR-6`), and safe-pattern filtering across ten rules.
2. **Hermetic Docker sandbox and synthetic state management (`src/writeskew/sandbox/`):** An internal-only Docker Compose network (`ws_sandbox`) with no published host ports, blocked outbound internet egress verified by `writeskew doctor`, an unconditional database DSN guard (`assert_inside_sandbox()`), sub-5ms `ws_snap_*` table cloning, boundary seeding, multi-user identity synthesis, and local HTTPS stubs for Stripe, Razorpay, SendGrid, and Twilio.
3. **Last-byte synchronized burst execution and serial-equivalence oracle (`src/writeskew/execution/`, `src/writeskew/oracle/`):** Pre-opened TCP socket bursts with last-byte release synchronization, double sequential baseline checks to isolate nondeterministic handlers (`FR-14`), normalized database/response/stub comparison, `N` shrinking (`FR-19`), interleaved SQL timelines (`FR-21`), and 50-burst fix verification (`writeskew verify`, `FR-25`).
4. **Developer, CI, and AI-agent outputs (`src/writeskew/output/`, `src/writeskew/mcp/`, `skills/`):** Terminal summaries with binary exit codes, an offline single-file HTML report using Overprint design tokens (WCAG 2.1 Level AA audited with `axe-core`), a schema-validated JSON report ([`docs/report.schema.json`](../../docs/report.schema.json)), standalone `pytest` regression tests (`writeskew.testing`), a composite GitHub Action (`action.yml`), and a stdio MCP server (`writeskew mcp`) paired with [`skills/writeskew/SKILL.md`](../../skills/writeskew/SKILL.md).

### Measured Benchmark & Agent Outcomes

On the frozen detection commit [`ef3eb79`](https://github.com/writeskew/writeskew/commit/ef3eb7912b2d58660b7b81418ab7a9f25526ee0a), evaluated once against the private 4-app held-out benchmark (`16` scans: `3` planted + `1` clean per app, `530.9s` total) in [`racebench/results/2026-11-30-heldout.md`](../../racebench/results/2026-11-30-heldout.md):

| Metric | PRD Target | Measured (Held-Out) | Outcome |
|---|---|---|---|
| **Recall per class** | ≥ 80% per class | **75.0% overall (6/8)**: `lost_update` **100.0%** (2/2), `retry_duplication` **100.0%** (2/2), `limit_overrun` **50.0%** (1/2), `duplicate_creation` **50.0%** (1/2) | `lost_update` & `retry_duplication` met; `limit_overrun` & `duplicate_creation` missed |
| **Clean false alarms** | 0 | **0** across 4 held-out clean twins (and 0 across 3 public clean twins) | Met |
| **Code attribution** | ≥ 90% | **100.0% (6/6)** reproduced findings (exact read and write lines) | Met |
| **Repeat-run stability** | ≥ 95% | **100.0% (8/8)** across 3 repeat scans per app | Met |
| **Scan runtime** | < 2 min (120s) | **33.2s** mean (**33.2s** median) | Met |

In the recorded 24 November 2026 autonomous agent session ([`docs/agents.md`](../../docs/agents.md)), Claude Code connected over `writeskew mcp` reproduced all `3` planted bugs in `racebench/apps/bookshop/planted`, patched each handler, and reached `fix_verified` (`0 of 50 bursts`) in **104.27s** with **0** human interventions.

In accordance with the project's no-tuning rule (`S5-B-01`), no fixes were tuned against the held-out suite after measurement; improvements for the two missed held-out targets are deferred to `v0.2` and will be evaluated on a fresh held-out batch. `writeskew 0.1.0` is published on [PyPI](https://pypi.org/project/writeskew/) and [GitHub Releases (`v0.1.0`)](https://github.com/writeskew/writeskew/releases/tag/v0.1.0) via OIDC Trusted Publishing with Sigstore build provenance attestations, and all `102` Sprint 0–5 planned task issues are closed. Release records and Sprint 5 outcomes are tracked in [`scrum/release.md`](../../scrum/release.md) and [`scrum/reports/sprint-5.md`](../../scrum/reports/sprint-5.md).

---

## 8.2 Known Limitations and Future Work

Explicitly documenting what **writeskew** v0.1 cannot observe ensures developers and CI pipelines understand what a clean scan guarantees. The complete user-facing specification lives in [`docs/limitations.md`](../../docs/limitations.md), and planned follow-up work is tracked in [`docs/ROADMAP.md`](../../docs/ROADMAP.md).

### Summary of v0.1 Limits ([`docs/limitations.md`](../../docs/limitations.md))

1. **Message queues and background jobs:** HTTP handlers return before asynchronous workers (Celery, RQ, Dramatiq, or FastAPI `BackgroundTasks`) execute, so v0.1 observes only the HTTP transaction window.
2. **Multiple databases and read replicas:** Snapshot cloning, catalog inspection, and serial-equivalence checks target a single guarded PostgreSQL DSN inside `ws_sandbox`.
3. **Raw driver calls without SQLAlchemy:** The in-app SQL hook instruments SQLAlchemy `Engine` and `Session` events; direct `asyncpg` or `psycopg` calls outside SQLAlchemy emit zero `SqlEvent` records.
4. **Stored procedures and database triggers:** PL/pgSQL procedures and triggers run inside PostgreSQL, so the hook observes only the outer `CALL` or DML statement rather than inner read/write lines.
5. **`SERIALIZABLE` isolation applications:** Transactions running under PostgreSQL `SERIALIZABLE` isolation are treated as protected by construction (Protection 6) unless retry/error-handling code leaks duplicate external effects.
6. **Timing-based races and burst-based generated tests:** v0.1 triggers races using synchronized last-byte HTTP bursts rather than `cron` schedules or TTL expirations, and generated `pytest` tests (`FR-24`) replay synchronized bursts rather than deterministic thread/SQL schedules.

### Roadmap Beyond v0.1 ([`docs/ROADMAP.md`](../../docs/ROADMAP.md))

- **v0.2 (Reliability and Coverage):** Deterministic interleaving replay so generated tests fail 10/10 times; closing the two held-out misses (`limit_overrun` and `duplicate_creation`); raw DBAPI driver hooks; background-worker tracing; and SARIF output (`FR-28`).
- **v0.3 (Second Stack):** Expanding discovery and hooks beyond FastAPI + SQLAlchemy 2 to a second web stack (Django ORM or Express + Prisma).
- **Module 2 (Capacity Sizing & Correctness Under Load):** Local CPU/memory-constrained throughput curve measurement, Universal Scalability Law fitting calibrated on `CapacityBench`, combined correctness-under-load oracle checks, and `k6` traffic model export.

---

## 8.3 References

### Academic and Research Literature

1. Bailis, P., Fekete, A., Franklin, M. J., Ghodsi, A., Hellerstein, J. M., & Stoica, I. (2015). *Feral Concurrency Control: An Empirical Investigation of Modern Application Integrity*. Proceedings of the 2015 ACM SIGMOD International Conference on Management of Data (SIGMOD '15), pp. 1327–1342.
2. Warszawski, T., & Bailis, P. (2017). *ACIDRain: Concurrency-Related Attacks on Database-Backed Web Applications*. Proceedings of the 2017 ACM SIGMOD International Conference on Management of Data (SIGMOD '17), pp. 5–20.
3. Berenson, H., Bernstein, P., Gray, J., Melton, J., O'Neil, E., & O'Neil, P. (1995). *A Critique of ANSI SQL Isolation Levels*. Proceedings of the 1995 ACM SIGMOD International Conference on Management of Data (SIGMOD '95), pp. 1–10.

### Runtime Libraries, Frameworks, and Protocols

4. **Python Software Foundation** — Python 3.11+ (`asyncio`, `socket`, `ast`, `sqlite3`, `unittest`), [python.org](https://www.python.org/).
5. **FastAPI** — Web framework and OpenAPI 3.0/3.1 schema generation (`tiangolo/fastapi`), [fastapi.tiangolo.com](https://fastapi.tiangolo.com/).
6. **SQLAlchemy 2** — Sync/async ORM, `Engine`, `Session`, and catalog inspection (`sqlalchemy.org`), [sqlalchemy.org](https://www.sqlalchemy.org/).
7. **PostgreSQL 14–16** — Relational database engine, `READ COMMITTED` / `SERIALIZABLE` MVCC semantics, and `pg_catalog` metadata, [postgresql.org](https://www.postgresql.org/).
8. **Pydantic 2** — Runtime-validated frozen contract models (`src/writeskew/core/models.py`), [docs.pydantic.dev](https://docs.pydantic.dev/).
9. **Typer & Click** — CLI framework (`src/writeskew/cli.py`), [typer.tiangolo.com](https://typer.tiangolo.com/).
10. **psycopg 3 (`psycopg[binary]`)** — PostgreSQL adapter for snapshot/restore and state normalization, [psycopg.org](https://www.psycopg.org/psycopg3/).
11. **Jinja2** — Offline single-file HTML report template rendering (`src/writeskew/output/report/templates/report.html.j2`), [jinja.palletsprojects.com](https://jinja.palletsprojects.com/).
12. **PyYAML** — Configuration and Scrum/RaceBench YAML parsing, [pyyaml.org](https://pyyaml.org/).
13. **Model Context Protocol Python SDK (`mcp` / FastMCP)** — Stdio JSON-RPC 2.0 server (`src/writeskew/mcp/server.py`), [modelcontextprotocol.io](https://modelcontextprotocol.io/).
14. **pytest** — Unit, Docker integration, and `pytest11` plugin regression test runner, [docs.pytest.org](https://docs.pytest.org/).
15. **Docker Engine & Docker Compose v2** — Isolated internal network sandbox (`ws_sandbox`), [docs.docker.com](https://docs.docker.com/).

### Development, Design, Accessibility, and Project Tooling

16. **uv** (`Astral`) & **Hatchling** — Python environment management, lockfiles, and PEP 517 wheel/sdist packaging.
17. **Ruff** (`Astral`) — Static linting and code formatting (`line-length = 100`).
18. **MkDocs & Material for MkDocs** — Documentation site build (`mkdocs build --strict`).
19. **GitHub Actions & PyPI Trusted Publishing (OIDC / PEP 740)** — Automated CI matrix, clean-machine install verification, and Sigstore build provenance attestations ([`.github/workflows/ci.yml`](../../.github/workflows/ci.yml), [`.github/workflows/release.yml`](../../.github/workflows/release.yml)).
20. **Atlassian Jira** (`SKEW` board), **GitHub**, and **Notion** — Sprint planning, issue/PR state tracking, and team notes.
21. **diagrams.net (draw.io)** and **PlantUML** — Process, DFD, architecture, WBS, Gantt, sequence, and state diagrams in [`course/diagrams/`](../diagrams/) and [`course/planning/`](../planning/).
22. **Atkinson Hyperlegible Next & Mono** — Braille Institute typefaces licensed under SIL Open Font License 1.1 (`site/fonts/OFL.txt`).
23. **WCAG 2.1 Level AA & `axe-core`** — Accessibility standard and automated contrast/DOM audit applied to the HTML report and site (`design/contrast.py`).
24. **Keep a Changelog 1.1.0** & **Semantic Versioning 2.0.0** — Release notes and versioning conventions ([`CHANGELOG.md`](../../CHANGELOG.md)).

### Internal Project Specifications and Records

25. **Product Requirements & Problem Statement:** [`docs/PRD.md`](../../docs/PRD.md), [`docs/problem-statement.md`](../../docs/problem-statement.md).
26. **Architecture, Compatibility, Safety & Agent Guides:** [`docs/architecture.md`](../../docs/architecture.md), [`docs/compatibility.md`](../../docs/compatibility.md), [`docs/safety.md`](../../docs/safety.md), [`docs/limitations.md`](../../docs/limitations.md), [`docs/agents.md`](../../docs/agents.md), [`docs/getting-started.md`](../../docs/getting-started.md), [`docs/reading-a-finding.md`](../../docs/reading-a-finding.md), [`docs/ROADMAP.md`](../../docs/ROADMAP.md).
27. **Architecture Decision Records (`ADR-0001`–`ADR-0009`):** [`docs/adr/`](../../docs/adr/).
28. **Benchmark Results & Governance:** [`racebench/results/2026-11-30-heldout.md`](../../racebench/results/2026-11-30-heldout.md), [`scrum/README.md`](../../scrum/README.md), [`scrum/release.md`](../../scrum/release.md), [`SECURITY.md`](../../SECURITY.md), [`AGENTS.md`](../../AGENTS.md).
