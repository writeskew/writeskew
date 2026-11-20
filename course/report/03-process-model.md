# 3. Process Model

## 3.1 Overview

**writeskew** v0.1 is built using an adapted **Scrum** process model spanning a one-week pre-sprint feasibility spike (`19–25 October 2026`), a Sprint 0 kickoff (`1 November 2026`), and five one-week sprints (`2 November – 5 December 2026`) leading to a fixed public demonstration on **Sunday 6 December 2026**. To accommodate a four-person student team working approximately two hours per weekday alongside academic deliverables, the process combines three structural rules documented in our Architecture Decision Records:

1. **Contracts-First Parallel Lanes ([ADR-0004](../../docs/adr/0004-contracts-first-lanes.md)):** Every sprint touches all five architectural lanes (`A–E`) in parallel against frozen Pydantic models (`src/writeskew/core/`), protocol interfaces, and bookshop fixtures (`tests/fixtures/`).
2. **Weekly Binary Gates & P1 Stretch Pool ([ADR-0005](../../docs/adr/0005-rebaseline-5-sprints.md)):** Every sprint closes with an executable end-to-end gate on `racebench/`. P0 requirements sit on the sprint calendar; P1 features reside in a stretch pool so the 6 December demo date never slips.
3. **Dedicated Course-Doc Days ([ADR-0009](../../docs/adr/0009-saturday-course-doc-days.md)):** Four non-weekday sessions (`21 Nov`, `28 Nov`, `29 Nov`, `5 Dec`) are reserved exclusively for the 12 Software Engineering CCA documentation tasks in `course/`, keeping weekday engineering focused on product code.

![Figure 3.1 — writeskew Scrum Process Model (v0.1): Sprints 0–5, Five Parallel Lanes, Ceremonies, and Single-Source-of-Truth Workflow](../diagrams/process-model.png)

*Figure 3.1 — writeskew Scrum Process Model (v0.1), exported from [`process-model.drawio`](../diagrams/process-model.drawio).*

## 3.2 Sprints 0–5 and Weekly Binary Gates

Table 3.1 details the sprint schedule, Scrum Master rotation ([`scrum/team.yaml`](../../scrum/team.yaml)), goals, and binary gate checks from [`scrum/sprints/`](../../scrum/sprints/).

| Sprint | Dates | Scrum Master | Sprint Goal | Binary Gate (Checked at Sunday Review) |
|---|---|---|---|---|
| **Spike** | 19–25 Oct | Rafi | Prove synchronized burst timing and sandbox feasibility before writing production code. | Hand-written `spike/gate.py` reproduces bookshop oversell ≥ 8/10 bursts (`50/50` at `N=2`, `0/50` on clean twin). |
| **Sprint 0** | Sun 1 Nov | Rafi | Everyone runs the spike locally and accepts contracts v0.1 (`S0-C-01`). | All 4 members merge a PR; spike results from ≥ 3 machines in `spike/results/`; Docker `spike/ws doctor` passes; ADR-0004 Accepted. |
| **Sprint 1** | 2–6 Nov | Tejas | Vertical slice: one planted bug found end to end by the real tool. | `writeskew scan racebench/apps/bookshop/planted` reports `WS-001 POST /checkout` (`limit_overrun`, ≥ 8/10, lines `:23` / `:37`), exits `1`; clean twin reports `0` and exits `0`; `doctor` passes. |
| **Sprint 2** | 9–13 Nov *(Diwali)* | Pawan | Find duplicate creation and lost update; suppress nondeterministic routes; first HTML report. | Bookshop planted reports `/checkout`, `/signup`, `/wallet/deposit` as `Reproduced`; `/lottery` marked `nondeterministic`; clean twin `0`; `writeskew report` + `show WS-001` work. |
| **Sprint 3** | 16–21 Nov | Javeria | Retry duplication via third-party stub calls, async SQLAlchemy apps, pytest test generator, report v1, landing page, and CCA §§1–3. | `couponshop/planted` (async) reports coupon overrun & payment retry duplication (`stub.payments.calls` diff) as `Reproduced`; clean twin `0`; generated pytest fails on bookshop `WS-001`; site runs locally. |
| **Sprint 4** | 23–28 Nov | Rafi | Prove fixes with `writeskew verify`, serve AI agents via MCP, add `ledger`, and run `racebench/measure.py`. | Generated tests fail on planted and pass on clean for bookshop & couponshop; `writeskew verify WS-001` reaches `Fix verified` (`0/50`); Claude Code completes MCP scan → fix → verify loop; `measure.py` outputs public metrics. |
| **Sprint 5** | 29 Nov – 5 Dec | Tejas | Measure frozen code on held-out RaceBench, hunt real bugs on ≥ 6 public FastAPI apps, release `0.1.0`, rehearse demo. | Held-out metrics published (recall ≥ 80%, `0` false alarms or honest note); ≥ 6 public apps scanned privately; `0.1.0` live on PyPI (`pipx install writeskew`); code freeze 3 Dec 18:00 IST; dress rehearsal 5 Dec 10:00. |
| **Demo** | Sun 6 Dec | All | Live 5-minute product demonstration and course oral examination (viva). | Live demo + backup clips ready; CCA report PDF (`writeskew-cca-report.pdf`) and presentation delivered. |

**Gate failure policy ([`scrum/README.md`](../../scrum/README.md)):** Gates are strictly binary (`PASS` or `FAIL`). If any gate fails at the Sunday review, the incoming sprint begins by finishing the missed gate criterion while the Product Owner moves the sprint's lowest-priority item into the stretch pool.

## 3.3 Parallel Lanes and Contracts-First Architecture

To eliminate hand-off bottlenecks across the five-week build, each team member owns one or two vertical lanes for the entire project ([`scrum/team.yaml`](../../scrum/team.yaml)), reviewed by a buddy outside that lane:

| Lane | Scope & Modules | Owner | Primary Reviewer | Seam Contracts Produced / Consumed |
|---|---|---|---|---|
| **A — Discovery** | `src/writeskew/discovery/`, `src/writeskew/agent/` | Tejas (`@theo-73`) | Rafi (`@Mustaqeem-Rafi`) | Produces `Route`, `SqlEvent`, `RequestTrace`, `Target`; reads `pg_catalog` via guarded connection. |
| **B — Sandbox, CI & RaceBench** | `src/writeskew/sandbox/`, `racebench/`, `.github/workflows/` | Pawan (`@Pawanrudupa`) | Tejas (`@theo-73`) | Provides `DockerSandbox`, `SeedPlan`, `HttpRequest`, HTTPS stubs, `doctor`, CI workflows, public & private held-out RaceBench suites. |
| **C — Execution & Oracle** | `src/writeskew/execution/`, `src/writeskew/oracle/` | Rafi (`@Mustaqeem-Rafi`) | Tejas (`@theo-73`) | Consumes `HttpRequest` & `DockerSandbox`; produces `Run`, `NormalizedState`, `Difference`, `EvidenceLevel`, `TimelineEvent`. |
| **D — Output & Agents** | `src/writeskew/output/`, `src/writeskew/mcp/`, `cli.py`, `testing.py` | Rafi (`@Mustaqeem-Rafi`) | Pawan (`@Pawanrudupa`) | Wires `pipeline.py`; produces `ScanReport`, `docs/report.schema.json`, terminal/HTML/JSON reports, `pytest` generator, `verify`, and MCP tools. |
| **E — Experience** | `design/`, `site/`, `output/report/templates/`, `output/explain/` | Javeria (`@Javeria-taj`) | Pawan (code) · Rafi (product/brand) | Consumes `ScanReport` & `Finding` fixtures; delivers `design/tokens.css`, accessible Jinja2 HTML report, plain-language templates, landing site, docs site, and demo deck. |

Contract modifications to `src/writeskew/core/` or `tests/fixtures/` require a dedicated `"contract change"` PR approved by every affected lane owner, with all fixture files regenerated in the same commit.

## 3.4 Ceremonies and Single-Source-of-Truth Tooling

- **Monday Planning Check (20:00 IST, 20 min):** Confirms weekly lane tasks, dependencies, and fixture availability.
- **Daily Execution, Cross-Lane Review & Async Standup (by 21:00 IST):** Developers review open peer PRs before starting new tasks so nobody is blocked. Every PR links `Closes #<issue>` and Jira key `SKEW-<n>`, passes `make check` (`ruff check`, `ruff format --check`, unit `pytest`, and `scripts/scrum.py check`), and merges via squash commit.
- **Thursday Integration (20:00 IST, 60 min):** Whole-team live session running `writeskew` end-to-end against Dockerized RaceBench apps to resolve seam mismatches before the weekend.
- **Course-Doc Days ([ADR-0009](../../docs/adr/0009-saturday-course-doc-days.md)):** `21 Nov`, `28 Nov`, `29 Nov`, and `5 Dec` (following the 10:00 IST dress rehearsal) produce all 12 `course/` deliverables.
- **Sunday Review, Retro & Next Sprint Planning (18:00 IST, 45 min):** Runs the sprint gate commands live, checks metrics, runs a sprint retrospective in Notion, and rotates the Scrum Master.

Task specifications live in `scrum/sprints/*.yaml` and are synchronized automatically by [`scripts/scrum.py`](../../scripts/scrum.py) to GitHub Issues, milestones, [`scrum/CALENDAR.md`](../../scrum/CALENDAR.md), and member schedules (`scrum/members/`), while Jira (`SKEW`) provides the Scrum board, Timeline (Gantt), and sprint burndown charts ([ADR-0008](../../docs/adr/0008-jira-replaces-linear.md)).

## 3.5 Justification: Why Scrum Over Waterfall and Incremental Models

We adopted a weekly Scrum process with contracts-first parallel lanes and binary sprint gates instead of Waterfall or a traditional Incremental model because **writeskew** began with high technical uncertainty and a fixed demonstration deadline on 6 December 2026. A sequential Waterfall plan could not have discovered early enough that 20-request bursts degrade on 2-vCPU CI runners whereas `N = 2` reproduces races in ≥ 8 of 10 bursts, that uvicorn worker counts fail to measure real concurrency in sync thread pools, or that ORM flushes obscure write call sites at `commit()`—all unknowns resolved by our Week 1 spike ([`spike/README.md`](../../spike/README.md), [ADR-0003](../../docs/adr/0003-burst-defaults.md)) before committing the team to five production sprints. Unlike a phased Incremental build that implements discovery first, then the sandbox, and finally the oracle—leaving specialists idle or blocked on upstream components—our contracts-first Scrum freezes Pydantic seam models (`src/writeskew/core/models.py`) and JSON/JSONL fixtures (`tests/fixtures/`) at Sprint 0 so all five lanes ship code in parallel every day ([ADR-0004](../../docs/adr/0004-contracts-first-lanes.md)). Each sprint culminates in a Thursday live RaceBench integration and a Sunday binary gate (`PASS` or `FAIL`), surfacing real-database integration bugs and regressions weekly rather than deferring end-to-end verification until the final integration phase as Waterfall does. Because the 6 December 2026 demo date cannot slip and the team works roughly two hours per weekday, Scrum's time-boxing lets us freeze the 21 P0 requirements on the sprint path while moving P1 enhancements (`FR-5`, `FR-6`, `FR-15`, `FR-19`, `FR-27`) into a stretch pool that absorbs schedule pressure cleanly ([ADR-0005](../../docs/adr/0005-rebaseline-5-sprints.md)). Rotating the Scrum Master role across all four members and dedicating four weekend course-doc days ([ADR-0009](../../docs/adr/0009-saturday-course-doc-days.md)) preserves sprint velocity on product code while keeping documentation and academic deliverables continuously in sync.

Table 3.2 summarizes the trade-offs across the three candidate process models.

| Evaluation Dimension | Waterfall | Plan-Driven Incremental (Phase-by-Module) | Scrum with Parallel Lanes & Binary Gates (Chosen) |
|---|---|---|---|
| **Empirical unknowns** *(burst size `N`, worker concurrency, ORM flush sites)* | Locked into upfront spec; spike discoveries force costly late redesign. | Mitigated slightly between increments, but core assumptions stay coupled to late modules. | **Settled upfront in Week 1 Spike** and refined weekly against live Docker apps ([ADR-0003](../../docs/adr/0003-burst-defaults.md)). |
| **Four-developer parallelism** | Lanes sit idle waiting on sequential requirements/design handoffs. | Later modules (Oracle, Output, UI) block waiting for Discovery & Sandbox completion. | **Full 5-lane concurrency from Day 1** via frozen `core/` contracts and `tests/fixtures/` ([ADR-0004](../../docs/adr/0004-contracts-first-lanes.md)). |
| **Integration & regression risk** | "Big-bang" integration before demo risks catastrophic failure. | Module-level integration helps, but full CLI/Docker seams wait until late increments. | **Weekly Thursday live integration + Sunday binary gate** on RaceBench every 7 days. |
| **Fixed 6 Dec 2026 demo date** | Scope changes break the timeline; schedule slips are discovered too late. | Fixed increments struggle to shed non-critical work cleanly mid-module. | **Time-boxed 1-week sprints + P1 Stretch Pool** guarantee a shippable v0.1 on 6 Dec ([ADR-0005](../../docs/adr/0005-rebaseline-5-sprints.md)). |
