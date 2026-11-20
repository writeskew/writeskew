# Requirements Index

The canonical Software Requirements Specification (SRS) and background documents live in `docs/`:

- **Product Requirements Document (PRD v0.1):** [`docs/PRD.md`](../../docs/PRD.md) — defines functional requirements `FR-1` through `FR-29`, non-functional requirements, bug classes, evidence levels, safety constraints, and success metrics.
- **Problem Statement:** [`docs/problem-statement.md`](../../docs/problem-statement.md) — empirical background (*Feral Concurrency Control*, *ACIDRain*) and competitive gap.
- **Scope Rebaseline (P0 vs. P1 stretch):** [`docs/adr/0005-rebaseline-5-sprints.md`](../../docs/adr/0005-rebaseline-5-sprints.md) — freezes 21 P0 functional requirements for v0.1 and places P1 items in the stretch pool.
- **Burst Defaults Revision:** [`docs/adr/0003-burst-defaults.md`](../../docs/adr/0003-burst-defaults.md) — updates `FR-13` defaults to warm-up + `N = 2` detection (up to 10 bursts, early stop at 2 violations) + `N = 20` impact run.

For numbered requirements tables with priority and task-ID traceability, see [`course/report/02-requirements.md`](../report/02-requirements.md).
