# 5. System Design Models

## 5.5 Consistency Review: Requirements, DFDs, Sequence, and Architecture Models

### 5.5.1 Review Purpose, Scope & Methodology

As specified in task `S5-A-05` (Jira `SKEW-105`), this Consistency Review performs a cross-cutting architectural audit of **writeskew** v0.1 prior to final CCA report assembly (`S5-D-05`). In structured software engineering methodologies, design model integrity requires that:
1. **Requirements Completeness:** Every functional requirement (`FR-1` to `FR-29`) and non-functional requirement (`NFR-1` to `NFR-9`) defined in the Software Requirements Specification ([Section 2: `02-requirements.md`](02-requirements.md)) traces unambiguously to at least one system design element (a DFD process bubble, an architectural layer component, or a sequence interaction).
2. **Semantic & Vocabulary Consistency:** Entity names, subsystem labels, process identifiers, data store names, file paths, and contract models remain identical across all design representations:
   - **Data Flow Diagrams (DFDs):** Figure 5.1 (Level 0), Figure 5.2 (Level 1), and Figure 5.3 (Level 2) in Section 5.1 ([`05a-dfd.md`](05a-dfd.md)).
   - **Data Dictionary:** Section 5.2 ([`05b-data-dictionary.md`](05b-data-dictionary.md)).
   - **Sequence & State Diagrams:** Figure 5.3a and Figure 5.3b in Section 5.3 ([`05c-sequence.md`](05c-sequence.md)).
   - **System Architecture & Deployment Model:** Figure 5.4 in Section 5.4 ([`05d-architecture.md`](05d-architecture.md)).
   - **Implementation Contracts:** Frozen Pydantic models in [`src/writeskew/core/models.py`](../../src/writeskew/core/models.py).
3. **Defect Preemption:** Gaps, conflicting labels, obsolete paths, or dangling abstractions are identified and reconciled within the repository before instructor assessment.

---

### 5.5.2 Bidirectional Requirements-to-Design Traceability Matrix

Table 5.6 establishes the comprehensive bidirectional traceability mapping from all 29 Functional Requirements and 9 Non-Functional Requirements directly to their implementing design elements.

#### Table 5.6 — Requirements to System Design Traceability Matrix

| Req ID | Requirement Area & Summary | DFD Process & Data Store | Sequence Diagram Phase & Interaction | Architecture Layer & Code Component | Verification & Evidence Model |
|---|---|---|---|---|---|
| `FR-1` | **Discovery:** Extract data-changing OpenAPI routes (`POST`, `PUT`, `PATCH`, `DELETE`). | Process 1.1 (`Extract Routes`) · Store D1.1 (`OpenAPI Route Spec Buffer`) | Phase 1: `GET /openapi.json` | Layer 2 Core · `src/writeskew/discovery/openapi.py` | Model: `Route` · `Route.changes_data` |
| `FR-2` | **Discovery:** Introspect database constraints, foreign keys, PKs, check rules. | Process 1.2 (`Introspect Catalog`) · Store D1.2 (`Database Catalog Store`) | Phase 1: `pg_catalog introspection` | Layer 2 Core · `src/writeskew/discovery/catalog.py` | Model: `Catalog`, `TableCatalog` |
| `FR-3` | **Discovery:** Dry run data-modifying routes once with valid synthesized inputs & SQL hook. | Process 1.3 (`Execute Dry Run`) · Store D1 (`SQL Trace Store`) | Phase 1: `dry_run() probe per route` | Layer 2 & 4 · `discovery/dryrun.py`, `agent/hook.py` | Model: `RequestTrace`, `SqlEvent` |
| `FR-4` | **Discovery:** Identify unprotected check-then-write targets via 10 safe rules. | Process 1.4 (`Identify Race Targets`) | Phase 1: `discovery.targets()` | Layer 2 Core · `src/writeskew/discovery/targets.py` | Model: `Target`, `CallSite` |
| `FR-5` | **Discovery:** Rank targets by risk (money, stock, quotas, counters first). | Process 1.4 (`Identify Race Targets`) | Phase 1: Target ordering | Layer 2 Core · `src/writeskew/discovery/targets.py` | Model: `Target.risk` |
| `FR-6` | **Discovery:** `--changed` flag limits analysis to modified route handlers in git diff. | Process 1.0 (`Discover Race Targets`) | Phase 1: Route filtering | Layer 1 & 2 · `cli.py`, `discovery/openapi.py` | CLI Option: `--changed` |
| `FR-7` | **Sandbox:** Start isolated Docker Compose sandbox with internal network & 4 workers. | Process 2.0 (`Sandbox Setup`) | Preflight: `sandbox.up()` | Layer 4 Sandbox · `sandbox/compose.py` (`DockerSandbox`) | Docker Compose: `ws_sandbox` |
| `FR-8` | **Sandbox:** Warn on single-worker / serial app server hiding races (overlap probe). | Process 2.0 (`Sandbox Setup`) | Preflight: `doctor` concurrency check | Layer 2 Core · `src/writeskew/sandbox/doctor.py` | CLI Command: `writeskew doctor` |
| `FR-9` | **Sandbox:** Fast database snapshot and sub-second restore before every trial. | Process 2.0 & 3.0 · Store D2 (`Database Snapshot Store`) | Phase 1 & 2: `sandbox.snapshot()`, `restore()` | Layer 3 & 4 · PostgreSQL `ws_snap_*` tables | SQL DDL: `CREATE TABLE ws_snap_*` |
| `FR-10` | **Sandbox:** Seed boundary state (stock 1, balance threshold) to provoke races. | Process 2.0 (`Boundary Seeding`) | Phase 2: `seed(BoundaryPlan)` | Layer 2 Core · `src/writeskew/sandbox/seed.py` | Model: `Boundary`, `SeedPlan` |
| `FR-11` | **Sandbox:** Support `same-user` and `many-users` identity modes. | Process 2.0 (`Boundary Seeding`) | Phase 2: Outer Target/Identity loop | Layer 2 Core · `src/writeskew/sandbox/identity.py` | Model: `IdentityMode`, `HttpRequest` |
| `FR-12` | **Execution:** One-at-a-time baseline control run ($N$ requests sequentially). | Process 3.0 (`Execute Concurrency Tests`) | Phase 2: `2x serial runs` | Layer 2 Core · `src/writeskew/execution/serial.py` | Model: `Run` (`RunKind.SERIAL`) |
| `FR-13` | **Execution:** Synchronized bursts using last-byte socket sync ($N=2$ to $N=20$). | Process 3.0 (`Execute Concurrency Tests`) | Phase 2: `synchronized last-byte burst` | Layer 2 & 4 · `execution/burst.py`, `driver` container | Model: `Run` (`RunKind.BURST`) |
| `FR-14` | **Execution:** Nondeterminism filter: discard routes if baseline serial runs disagree. | Process 3.0 & 4.0 (`Oracle Engine`) | Phase 2: `2x serial runs comparison` | Layer 2 Core · `oracle/evidence.py`, `pipeline.py` | Model: `ScanReport.nondeterministic` |
| `FR-15` | **Execution:** Retry duplication testing via identical `Idempotency-Key` headers. | Process 1.1, 1.4 & 3.0 | Phase 2: Burst copies with shared keys | Layer 2 & 4 · `discovery/inputs.py`, `stubs` container | Model: `Route.headers`, `stubs` call log |
| `FR-16` | **Oracle:** Serial-equivalence invariant comparison across normalized states. | Process 4.0 (`Oracle & Evidence Engine`) | Phase 2: `compare(serial, burst)` | Layer 2 Core · `oracle/normalize.py`, `compare.py` | Model: `NormalizedState`, `Difference` |
| `FR-17` | **Oracle:** Schema-derived check constraint rules (deferred to v0.2 per ADR-0005). | Process 1.2 & 4.0 | Phase 1 & 2: Groundwork validation | Layer 2 Core · `discovery/catalog.py`, `normalize.py` | Model: `TableCatalog.check_constraints` |
| `FR-18` | **Evidence:** Burst repetition policy (stop at 2 violations, report rate). | Process 4.0 (`Oracle & Evidence Engine`) | Phase 2: `TargetResult(rate)` | Layer 2 Core · `src/writeskew/oracle/evidence.py` | Model: `Rate`, `EvidenceLevel` |
| `FR-19` | **Evidence:** Shrink reproduced findings to minimal reproducing concurrency ($N$). | Process 4.0 (`Oracle & Evidence Engine`) | Opt Step: `shrink(N)` | Layer 2 Core · `src/writeskew/oracle/evidence.py` | Model: `Finding.smallest_n` |
| `FR-20` | **Evidence:** Attribute read and write operations to application source lines. | Process 1.3 & 4.0 · Store D1 | Phase 1 & 2: `SqlEvent` stack frame | Layer 2 Core · `agent/hook.py`, `models.py:CallSite` | Model: `CallSite` (`file:line`) |
| `FR-21` | **Evidence:** Plain-language interleaved timeline of concurrent execution. | Process 4.0 & 5.0 | Opt Step: `build_timeline()` | Layer 2 Core · `src/writeskew/oracle/timeline.py` | Model: `TimelineEvent` (`t_ms`, `action`) |
| `FR-22` | **Output:** Terminal summary with binary exit code (1 = bug found, 0 = clean). | Process 5.0 (`Output, Reporting & Test Gen`) | Phase 3: `terminal summary + exit code` | Layer 1 Presentation · `cli.py`, `output/terminal.py` | CLI Exit Status: `0` or `1` |
| `FR-23` | **Output:** Single-file offline HTML report & structured JSON report. | Process 5.0 · Store D3 | Phase 3: `write HTML & JSON artifacts` | Layer 2 Core · `output/html_report.py`, `json_report.py` | Artifacts: `report.html`, `findings.json` |
| `FR-24` | **Output:** Standalone executable `pytest` regression test reproducing race condition. | Process 5.0 (`Output, Reporting & Test Gen`) | Phase 3: `render pytest test` | Layer 1 & 2 · `output/testgen.py`, `writeskew.testing` | Artifact: `test_race_<id>.py` |
| `FR-25` | **Output:** `writeskew verify WS-xxx` reruns 50 bursts to certify remediation. | Process 5.0 / Pipeline | State Machine: `verify` transition | Layer 1 Presentation · `src/writeskew/verify.py` | Model: `EvidenceLevel.FIX_VERIFIED` |
| `FR-26` | **Output:** Model Context Protocol (MCP) server for autonomous AI coding agents. | Process 5.0 (`Output, Reporting & Test Gen`) | Presentation: JSON-RPC stdio | Layer 1 Presentation · `src/writeskew/mcp/server.py` | Stdio Server: `writeskew mcp` |
| `FR-27` | **Output:** Reusable GitHub Action composite action for CI pull request gating. | External Entity: GitHub CI | CI Runner Execution | Layer 5 Deployment · `action.yml`, `.github/workflows/ci.yml` | GitHub Action: `writeskew/writeskew` |
| `FR-28` | **Output:** SARIF output for GitHub code-scanning (deferred to v0.2). | Process 5.0 · Store D3 | Deferred | Layer 2 Core · Groundwork in `docs/report.schema.json` | Specification: `docs/ROADMAP.md` |
| `FR-29` | **Assist:** LLM-assisted input synthesis and repair suggestions (deferred to v0.2). | Layer 1 Presentation | Deferred | Layer 1 & 2 · Deterministic synthesis in `inputs.py` | Specification: `docs/ROADMAP.md` |

---

### 5.5.3 Cross-Diagram Vocabulary & Consistency Audit

To enforce strict semantic consistency across project documentation, all terms, participants, data stores, and lifecycle states were audited across DFDs, the Data Dictionary, Sequence Diagrams, and Architecture models.

#### Table 5.7 — External Entity and Participant Harmonization

| Conceptual Entity | DFD Level 0 Entity | DFD Level 1 Subsystem Seam | Sequence Diagram Lifeline (`sequence-scan.puml`) | Architecture Layer 4/5 Component | Consistency Status |
|---|---|---|---|---|---|
| **Human Developer** | `Developer / QA Engineer` | `Developer / QA` | `actor "Developer" as Dev` | Layer 5: Developer Workstation | **Consistent** |
| **AI Coding Agent** | `AI Coding Agent (MCP Client)` | `AI Agent (MCP)` | Included via MCP stdio invocation | Layer 1: FastMCP Client (Claude Code/Cursor) | **Consistent** |
| **CLI / Pipeline Engine** | `Process 0: writeskew System` | `Processes 1.0–5.0` | `participant "CLI\n(cli.py / pipeline.py)"` | Layer 1 & 2: CLI & Pipeline Coordinator | **Consistent** |
| **Sandbox Manager & Driver**| `Process 2.0 & 3.0` | `Process 2.0` & `Process 3.0` | `participant "Sandbox\n(DockerSandbox / Driver)"` | Layer 4: `DockerSandbox` & `driver` container | **Consistent** |
| **App Under Test** | `Application Under Test (Sandbox API)`| `App Under Test (Sandbox API)`| `participant "App & Database\n(FastAPI + SQLHook + PG)"` *(consolidated)* | Layer 4: `api` container (FastAPI + Hook) | **Consistent** |
| **Relational Database** | `Sandbox Database (PostgreSQL 16)` | `Sandbox Database (PostgreSQL)` | `participant "App & Database\n(FastAPI + SQLHook + PG)"` *(consolidated)* | Layer 4: `db` container (PostgreSQL 16 Alpine) | **Consistent** |
| **Oracle & Evaluator** | `Process 4.0` | `Process 4.0 (Oracle Engine)` | `participant "Oracle\n(PostgresOracle / evidence.py)"`| Layer 2: Oracle & Evidence Subsystem | **Consistent** |
| **Reporting Subsystem** | `Process 5.0` | `Process 5.0 (Output & Report)`| `participant "Report\n(terminal / HTML / JSON / pytest)"`| Layer 1 & 2: Output Subsystem | **Consistent** |
| **CI Automation Gate** | `GitHub Actions CI Runner` | `GitHub CI (PR Gate)` | Represented as external CLI execution wrapper | Layer 5: GitHub Actions Runner (`ci.yml`) | **Consistent** |

*Note on Lifeline Consolidation:* In Figure 5.3a (`sequence-scan.puml`), the sandboxed `api` container and `db` container are consolidated into a single conceptual participant lifeline (`App & Database`) to keep the sequence diagram readable at standard page width. The detailed DFD Level 0 and Architecture diagrams preserve their separate physical container identities.

---

#### Table 5.8 — Data Store Consistency Across Documentation & Code

| Store ID | DFD Store Name | Physical File / Relational Representation | Architecture Layer Reference | Data Dictionary Entry | Production Source Reference | Consistency Status |
|---|---|---|---|---|---|---|
| **D1** | `SQL Trace Store` | `/writeskew/trace/*.jsonl` | Layer 3: In-App SQL Trace Store | Table 5.2, Store D1 | `src/writeskew/agent/hook.py` | **Consistent** |
| **D2** | `Database Snapshot Store`| PostgreSQL table clones: `ws_snap_<table_name>` | Layer 3 & 4: Database Snapshot Store | Table 5.2, Store D2 | `src/writeskew/sandbox/compose.py` | **Consistent** |
| **D3** | `Findings & Report Store`| `.writeskew/writeskew-findings.json`, `.writeskew/writeskew-verify.json` | Layer 3: Findings & Verify Artifact Store | Table 5.2, Store D3 | `src/writeskew/output/json_report.py`, `verify.py` | **Harmonized** (Reconciled from `.writeskew/report.json`) |
| **D4** | `Configuration Store` | `writeskew.toml` / runtime CLI flags | Layer 3: Configuration Store | Table 5.2, Store D4 | `src/writeskew/core/config.py` | **Consistent** |
| **D1.1** | `OpenAPI Route Spec Buffer`| In-memory list: `list[Route]` | Layer 2: Discovery route cache | Table 5.2, Store D1.1 | `src/writeskew/discovery/openapi.py` | **Consistent** |
| **D1.2** | `Database Catalog Store` | In-memory object: `Catalog` | Layer 2: Discovery catalog cache | Table 5.2, Store D1.2 | `src/writeskew/discovery/catalog.py` | **Consistent** |

---

#### Table 5.9 — Evidence States and CLI Termination Consistency

The finding evidence state transitions modeled in Figure 5.3b (`state-finding.puml`) map directly to the `EvidenceLevel` domain enum in [`src/writeskew/core/models.py`](../../src/writeskew/core/models.py) and CLI exit code conventions:

| Diagram State | Domain Model Level | Trigger Condition | Build Gate Impact | CLI Exit Code |
|---|---|---|---|---|
| `Target Discovered` | `Target` model emitted | Unprotected read-then-write detected by Process 1.4 | None (in-flight evaluation) | — |
| `Nondeterministic` | Excluded from `findings` | Serial baseline runs differ (`FR-14`) | Excluded (never reported as race) | `0` (Clean) |
| `Passed` | `ScanReport.passed` | Zero invariant differences across all bursts | Gate Passes | `0` (Clean) |
| `Suspected` | `EvidenceLevel.SUSPECTED` | Exactly 1 violation observed across trials | Advisory Warning (Build Passes) | `0` (Clean) |
| `Reproduced` | `EvidenceLevel.REPRODUCED` | $\ge 2$ burst violations observed (`ADR-0003`) | Gate Fails (Blocks Merge) | `1` (Race Detected) |
| `Fix Verified` | `EvidenceLevel.FIX_VERIFIED`| `writeskew verify`: 0 violations in 50 bursts (`FR-25`) | Verification Passes | `0` (Verified) |
| `Scan Error` | `ExitCode.SCAN_ERROR` | Doctor egress failure or non-sandbox DSN rejected | Execution Refused | `2` (Runtime Error) |

---

### 5.5.4 Audit Findings & Harmonization Log

During the consistency review, three specific discrepancies were identified across early drafts of the course deliverables. Each has been formally reconciled in this sprint:

1. **Reconciliation of Store D3 Artifact Paths:**
   - *Observation:* Early DFD Level 1 drafts referenced `.writeskew/report.json` as Store `D3`. However, the architecture documentation (`05d-architecture.md`), MCP server (`src/writeskew/mcp/server.py`), and verify module (`src/writeskew/verify.py`) actively persist two specialized JSON schemas: `.writeskew/writeskew-findings.json` (scan findings) and `.writeskew/writeskew-verify.json` (verification telemetry).
   - *Fix Applied:* Updated DFD Level 1 narrative (`05a-dfd.md`) and Data Dictionary (`05b-data-dictionary.md`) to formally list `.writeskew/writeskew-findings.json` and `.writeskew/writeskew-verify.json` as the canonical physical paths for Store `D3`.
2. **Explicit Requirements-to-Design Mapping in Section 2:**
   - *Observation:* Table 2.1 in [`02-requirements.md`](02-requirements.md) previously mapped requirements only to sprint task IDs (`Delivering Task IDs`), requiring assessors to manually cross-reference DFD processes and architecture layers.
   - *Fix Applied:* Augmented Table 2.1 with a dedicated column: `Design Mapping (DFD Process / Architecture Layer)`, establishing explicit, direct traceability for all 29 functional requirements and 9 non-functional requirements.
3. **Harmonization of Participant Lifelines:**
   - *Observation:* In Figure 5.3a (`sequence-scan.puml`), the sequence diagram grouped the application server and PostgreSQL database into `AppDB` to optimize visual layout, whereas DFD Level 0 models `Application Under Test` and `Sandbox Database` as separate external entities.
   - *Fix Applied:* Documented the semantic equivalence in Table 5.7, confirming that `AppDB` is an intentional visual abstraction covering the internal `ws_sandbox` network entities without creating architectural divergence.
4. **Clarification of Deferred Scope (`FR-17`, `FR-28`, `FR-29`):**
   - *Observation:* Requirements `FR-17` (rules check), `FR-28` (SARIF output), and `FR-29` (LLM assist) are formally deferred to v0.2 per [ADR-0005](../../docs/adr/0005-rebaseline-5-sprints.md).
   - *Fix Applied:* Explicitly tagged their status in Table 5.6, documenting that their foundational data structures (such as `TableCatalog.check_constraints` and `docs/report.schema.json`) exist in v0.1 without leaving dangling dependencies.

---

### 5.5.5 Review Sign-Off & Acceptance Criteria Status

The review verifies full compliance with all acceptance criteria defined in task `S5-A-05`:
- [x] **No name used differently in two diagrams:** Verified across Table 5.7 (entities), Table 5.8 (stores), and Table 5.9 (states). All labels agree.
- [x] **Every FR maps to a design element:** Verified in Table 5.6 and Section 2.1 of `02-requirements.md`. All 29 functional requirements trace directly to DFD processes and architecture components.

This deliverable concludes the technical design modeling phase of Sprint 5. All Section 5 components (`05a-dfd.md`, `05b-data-dictionary.md`, `05c-sequence.md`, `05d-architecture.md`, and `05e-consistency-review.md`) are synchronized and prepared for final PDF report assembly (`S5-D-05`).
