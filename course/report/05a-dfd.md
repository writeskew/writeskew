# 5. System Design Models

## 5.1 Data Flow Diagrams (DFD Level 0, 1, and 2)

### 5.1.1 Overview & Modeling Methodology

**writeskew** v0.1 is an automated race-condition detection and verification CLI targeting web applications built with FastAPI, SQLAlchemy 2, and PostgreSQL inside an isolated Docker sandbox. To model the movement, transformation, and storage of information throughout the system without coupling the specification to ephemeral execution threads, we employ structured **Data Flow Diagrams (DFDs)** following the classic Yourdon / DeMarco notation.

Data flow modeling serves three critical engineering objectives in writeskew:
1. **Explicit System Boundaries:** Clarifying exactly what data enters from human developers, AI agents, and GitHub CI runners, and establishing strict sandboxing boundaries where the application under test and its PostgreSQL database interact with the analysis engine ([ADR-0004](../../docs/adr/0004-contracts-first-lanes.md)).
2. **Contracts-First Lane Seams:** Mapping the inputs and outputs of each sprint lane (`A` Discovery, `B` Sandbox, `C` Execution & Oracle, `D` Output, and `E` Experience) directly to frozen Pydantic models defined in [`src/writeskew/core/models.py`](../../src/writeskew/core/models.py), ensuring zero handoff ambiguity during parallel implementation.
3. **Rigorous Conservation of Data (Balancing):** Enforcing mathematical balancing between abstraction levels so that no data flow magically appears, mutates, or disappears when zooming into subsystems.

Every process, data flow, and data store across Levels 0, 1, and 2 maps directly to production code modules and functional requirements (`FR-1` through `FR-27`) documented in the Software Requirements Specification ([`docs/PRD.md`](../../docs/PRD.md)).

---

### 5.1.2 Level 0: System Context Diagram

The Level 0 context diagram models writeskew as a single, central process (`Process 0: writeskew System`) surrounded by five external entities that produce inputs or consume outputs across the system boundary.

![Figure 5.1 — writeskew DFD Level 0: System Context Diagram (v0.1)](../diagrams/dfd-level-0.png)

*Figure 5.1 — writeskew DFD Level 0: System Context Diagram (v0.1), exported from [`dfd-level-0.drawio`](../diagrams/dfd-level-0.drawio).*

#### External Entities
- **Developer / QA Engineer:** The primary human user who initiates scans via the CLI (`writeskew scan [options]`), provides project configuration (`writeskew.toml`), inspects terminal and interactive HTML reports, reviews generated reproduction tests, and applies code fixes verified with `writeskew verify`.
- **AI Coding Agent (MCP Client):** Autonomous developer agents (such as Claude Code, Cursor, or Copilot) communicating over Model Context Protocol (MCP) JSON-RPC stdio. The agent invokes tools (`scan`, `verify`, `doctor`, `report`, `explain`), consumes structured JSON findings, and synthesizes surgical bug fixes autonomously.
- **Application Under Test (Sandbox API Container):** The target FastAPI service running inside an isolated Docker network with at least four concurrent worker threads. It mounts writeskew's in-app SQLAlchemy listener hook (`/writeskew/hook.py`) read-only, exposes an OpenAPI 3.0/3.1 schema at `/openapi.json`, executes probe requests and synchronized bursts, and emits real-time SQL execution traces.
- **Sandbox Database (PostgreSQL 16 Container):** The target application's relational database running in a dedicated container on the sandbox bridge network. It provides catalog metadata (`pg_catalog`), holds seeded test state, persists fast table copy snapshots (`ws_snap_*`), and blocks host network access via strict DSN guards.
- **GitHub Actions CI Runner:** Automated continuous integration pipeline triggering on pull requests and commits to `main`. It executes end-to-end regression runs and evaluates writeskew's binary process exit code (`0` for clean, `1` for reproducible concurrency bug).

#### Boundary Data Flows
1. `CLI Command & Options`: Invocation arguments, flags (`--workers`, `--concurrency`, `--output`), and target URLs dispatched from the developer to Process 0.
2. `Terminal Summary, Exit Code, HTML & Pytest`: Processed human-readable test summaries, terminal output tables, self-contained interactive HTML reports, generated failing pytest scripts, and exit codes returned to the developer.
3. `MCP Tool Invocation`: Structured JSON-RPC requests from AI coding agents invoking discovery, verification, and explanation capabilities.
4. `Tool Results & Structured Findings JSON`: Machine-readable JSON payloads conforming to `docs/report.schema.json` returned to AI coding agents.
5. `Dry-Run Probes & Synchronized Bursts`: HTTP requests dispatched from the engine into the sandboxed FastAPI app to trace execution or trigger concurrent collisions.
6. `HTTP Responses & In-App SQL Traces`: Synchronous HTTP status/body responses and intercepted `SqlEvent` logs emitted by the application under test.
7. `Catalog Queries, Seeding SQL & Snapshot/Restore`: Administrative SQL commands dispatched to PostgreSQL to introspect schemas, seed boundary records, and manage fast table snapshots.
8. `Catalog Metadata & State Sums`: Relational metadata (primary keys, foreign keys, unique constraints, check constraints) and normalized database checksums returned by PostgreSQL.
9. `Workflow Trigger & PR Event`: CI runner invocation event starting the automated test pipeline.
10. `Binary Gate Pass/Fail Result`: Final exit status (`0` clean, `1` race detected) consumed by the CI gate to pass or block the build.

---

### 5.1.3 Level 1: Scan Pipeline Architecture Diagram

The Level 1 diagram decomposes `Process 0` into the five sequential and cooperative pipeline subsystems that comprise `writeskew scan`, corresponding to the project's contracts-first parallel lanes (`A–E`) described in [ADR-0004](../../docs/adr/0004-contracts-first-lanes.md). It also introduces four central data stores used to decouple pipeline stages.

![Figure 5.2 — writeskew DFD Level 1: Scan Pipeline Architecture (v0.1)](../diagrams/dfd-level-1.png)

*Figure 5.2 — writeskew DFD Level 1: Scan Pipeline Architecture (v0.1), exported from [`dfd-level-1.drawio`](../diagrams/dfd-level-1.drawio).*

#### Subsystem Processes
- **Process 1.0 — Discover Race Targets (Lane A: Tejas · `FR-1` to `FR-5`):**
  Parses OpenAPI definitions, introspects the live PostgreSQL schema catalog, executes harmless dry-run HTTP probes through the in-app trace hook, and applies 10 sound safe-by-construction protection rules. Emits a filtered list of vulnerable `Target` models and boundary seeding plans.
- **Process 2.0 — Sandbox & Boundary Seeding (Lane B: Pawan · `FR-7` to `FR-11`):**
  Spins up the Docker Compose sandbox, verifies the guarded connection, inspects current database state, generates and executes target-specific `SeedPlan` fixtures to prime balances/stocks at vulnerable boundaries, captures baseline table snapshots (`ws_snap_*`), and synthesizes $N$ synchronized HTTP request copies.
- **Process 3.0 — Execute Concurrency Tests (Lane C: Rafi · `FR-12` to `FR-15`):**
  Executes serial control runs ($N$ sequential requests) to establish a baseline and verify determinism, restores database snapshots, and fires synchronized bursts ($N$ simultaneous requests released via last-byte socket synchronization) from an in-sandbox Python driver container.
- **Process 4.0 — Oracle Evaluation & Evidence (Lane C: Rafi · `FR-16` to `FR-21`):**
  Inspects post-burst database tables and external HTTP/payment stub state, computes invariant checksums (`NormalizedState`), diffs serial versus burst outcomes, proves race reproduction (stopping at two confirmed violations), and reconstructs the interleaved SQL operation timeline.
- **Process 5.0 — Output, Report & Test Generation (Lanes D & E: Rafi & Javeria · `FR-22` to `FR-26`):**
  Assembles the comprehensive `ScanReport`, renders the self-contained offline HTML report styled with Overprint design tokens, prints the terminal summary, emits an executable reproduction `pytest` test script, and serves tool invocations for MCP agents.

#### Data Stores
- **D1 — SQL Trace Store (`/writeskew/trace/*.jsonl`):**
  File-based append store mounted into the sandbox container. The in-app SQLAlchemy listener logs structured JSONL events (`SqlEvent`) capturing statement text, bound parameters, execution duration, and caller source code lines (`call_site`).
- **D2 — Database Snapshot Store (`PostgreSQL ws_snap_<table>`):**
  Fast, zero-copy database table clones maintained within PostgreSQL (`CREATE TABLE ws_snap_x AS TABLE x WITH DATA`). Used to snapshot pre-burst state and instantaneously restore state between test trials without restarting database containers.
- **D3 — Findings & Report Store (`.writeskew/writeskew-findings.json`, `.writeskew/writeskew-verify.json`):**
  Persistent storage for verified `ScanReport` and `Finding` payloads, containing serialized finding models, verify states, reproduction statistics, interleaved timelines, and route skip logs conforming to `docs/report.schema.json`.
- **D4 — Configuration Store (`writeskew.toml` / CLI Options):**
  In-memory and file-based configuration store capturing user-defined worker counts, burst concurrency sizes ($N$), network timeouts, and target route inclusions/exclusions.

---

### 5.1.4 Level 2: Discovery Subsystem Decomposition Diagram

The Level 2 diagram decomposes **Process 1.0 (Discover Race Targets)** into four internal sub-processes, modeling the exact sequence by which raw API routes and database schemas are refined into verified race targets without producing false alarms.

![Figure 5.3 — writeskew DFD Level 2: Decomposition of Process 1.0 (Discover Race Targets)](../diagrams/dfd-level-2.png)

*Figure 5.3 — writeskew DFD Level 2: Decomposition of Process 1.0 (Discover Race Targets), exported from [`dfd-level-2.drawio`](../diagrams/dfd-level-2.drawio).*

#### Sub-Processes
- **Process 1.1 — Extract Routes & Schemas (`src/writeskew/discovery/openapi.py` · `FR-1`):**
  Fetches the target app's OpenAPI 3.0/3.1 document from `/openapi.json`. Filters out safe, idempotent read-only methods (`GET`, `HEAD`, `OPTIONS`), retaining data-modifying HTTP verbs (`POST`, `PUT`, `PATCH`, `DELETE`). Uses [`inputs.py`](../../src/writeskew/discovery/inputs.py) to synthesize valid request bodies and query parameters matching schema constraints, and flags routes demanding `Idempotency-Key` headers (`FR-15`). Stores discovered endpoints in buffer store `D1.1`.
- **Process 1.2 — Introspect Database Catalog (`src/writeskew/discovery/catalog.py` · `FR-2`):**
  Establishes a guarded read-only connection to the PostgreSQL database. Queries `pg_catalog` and `information_schema` to extract table column definitions, numeric data types, primary keys, foreign key relations (`TableCatalog.foreign_keys`), unique indexes, and table check constraints (such as `balance >= 0`). Stores schema structure in buffer store `D1.2`.
- **Process 1.3 — Execute Dry Run Probes (`src/writeskew/discovery/dryrun.py` & `hook.py` · `FR-3`):**
  Sends a single HTTP probe with synthetic valid data into the sandbox API. The in-app hook intercepts database statements executed by SQLAlchemy and streams structured `SqlEvent` records to store `D1`. It also calls `extract_before_values` to capture pre-request column values from the target tables. If the endpoint responds with an unresolvable 4xx/5xx status (e.g. missing credentials or invalid input format), it flags the route as skipped with a documented `skip_reason`.
- **Process 1.4 — Identify Race Targets & Check Protections (`src/writeskew/discovery/targets.py` · `FR-4`, `FR-5`):**
  Correlates SQL read operations (`SELECT`) with subsequent write operations (`UPDATE` or `INSERT`) occurring within the same request trace. For every detected check-then-write sequence, it evaluates the code against **10 Sound Safe-by-Construction Protection Rules** before declaring a target:
  1. *Row Lock on Read:* The initial `SELECT` query acquires an explicit row lock (`FOR UPDATE`, `FOR NO KEY UPDATE`, or `FOR SHARE`).
  2. *Atomic Update:* The write query executes an in-database atomic arithmetic update (`UPDATE ... SET count = count - 1`).
  3. *Conditional Update:* The write query guards mutation with a row check condition (`UPDATE ... WHERE balance >= :amount`).
  4. *Insert Conflict Guard:* Insert operations utilize PostgreSQL's `INSERT ... ON CONFLICT DO UPDATE / NOTHING` clause.
  5. *Unique Constraint Coverage:* Target columns are protected by a unique index or primary key covering the query's WHERE clause keys.
  6. *Serializable Isolation:* The transaction executes at the `SERIALIZABLE` isolation level, delegating concurrency protection to PostgreSQL SSI conflict detection.
  7. *Advisory Locking:* An advisory lock (`pg_advisory_xact_lock`) is acquired prior to reading shared resources.
  8. *Queue Claiming Guard:* Write queries use `FOR UPDATE SKIP LOCKED` for worker-queue task claiming.
  9. *Parent Lock Propagation:* An earlier exclusive lock is held on a parent record linked via relational foreign keys (`TableCatalog.foreign_keys`).
  10. *Disjoint Row Separation:* Queries operate on provably disjoint records via distinct equality filter values (`_are_disjoint_rows`).

If none of the 10 protections are present, Process 1.4 classifies the vulnerability into one of writeskew's four core bug classes (`limit_overrun`, `duplicate_creation`, `lost_update`, or `retry_duplication`), determines the checked columns, and emits a structured `Target` along with a concrete `boundary_plan` for Process 2.0.

---

### 5.1.5 DFD Balancing & Seam Verification

In structured systems analysis, **DFD Balancing** (the principle of conservation of data flows) mandates that all incoming and outgoing data flows attached to a parent process bubble must be completely accounted for in its child decomposition diagram. Conversely, child processes must not introduce spurious boundary flows that do not connect to external entities or stores in the parent diagram.

Table 5.1 provides a complete traceability matrix verifying the 1-to-1 balancing between Level 0 and Level 1, and between Level 1 (Process 1.0) and Level 2 (Processes 1.1–1.4).

#### Table 5.1 — DFD Balancing Traceability Matrix

| Parent Level & Process | Parent Flow Name | Child Level & Process | Child Flow Name | Balance Status | Seam Contract Model in Code |
|---|---|---|---|---|---|
| **Level 0 (P0)** | `CLI Command & Options` | **Level 1 (P1.0, P5.0)** | `writeskew scan [opts]` (via D4) | **Balanced** | `writeskew.core.config.Config` |
| **Level 0 (P0)** | `Terminal Summary, Exit Code, HTML & Pytest` | **Level 1 (P5.0)** | `Report HTML, Terminal, Pytest` | **Balanced** | `ScanReport`, `pytest_test: str` |
| **Level 0 (P0)** | `MCP Tool Invocation` | **Level 1 (P5.0)** | `JSON-RPC Tool Call (scan/verify)` | **Balanced** | `writeskew.mcp.server` protocol |
| **Level 0 (P0)** | `Tool Results & Findings JSON` | **Level 1 (P5.0)** | `JSON-RPC Tool Results` (via D3) | **Balanced** | `docs/report.schema.json` |
| **Level 0 (P0)** | `Dry-Run Probes & Bursts` | **Level 1 (P1.0, P3.0)** | `Dry-run probe` & `Burst copies` | **Balanced** | `writeskew.core.models.HttpRequest` |
| **Level 0 (P0)** | `HTTP Responses & SQL Traces` | **Level 1 (P1.0, P3.0)** | `Trace records` (to D1) & HTTP resp | **Balanced** | `writeskew.core.models.SqlEvent` |
| **Level 0 (P0)** | `Catalog Queries, Seeding & Snap` | **Level 1 (P1.0, P2.0)** | `Catalog queries` & `ws_snap_*` | **Balanced** | `TableCatalog`, `SeedPlan` |
| **Level 0 (P0)** | `Catalog Metadata & State Sums` | **Level 1 (P1.0, P4.0)** | `pg_catalog metadata` & state diffs | **Balanced** | `NormalizedState`, `Difference` |
| **Level 0 (P0)** | `Workflow Trigger & PR Event` | **Level 1 (P1.0–P5.0)** | Pipeline execution run | **Balanced** | GitHub Actions Workflow Event |
| **Level 0 (P0)** | `Binary Gate Result (0/1)` | **Level 1 (P5.0)** | `Exit Code 0/1` | **Balanced** | `sys.exit(0)` / `sys.exit(1)` |
| **Level 1 (P1.0)** | `OpenAPI schema (/openapi.json)` | **Level 2 (P1.1)** | `Fetch OpenAPI 3.0/3.1 JSON` | **Balanced** | `openapi: dict[str, Any]` |
| **Level 1 (P1.0)** | `pg_catalog queries & metadata` | **Level 2 (P1.2)** | `Introspect columns, PKs, FKs, constraints` | **Balanced** | `writeskew.discovery.catalog.Catalog` |
| **Level 1 (P1.0)** | `Dry-run probe request` | **Level 2 (P1.3)** | `Single HTTP probe with valid payload` | **Balanced** | `HttpRequest` generated by `inputs.py` |
| **Level 1 (P1.0)** | `SqlEvent stream (to D1)` | **Level 2 (P1.3)** | `SqlEvent stream written to D1` | **Balanced** | `writeskew.core.models.SqlEvent` |
| **Level 1 (P1.0)** | `list[Target] & boundary_plan` | **Level 2 (P1.4)** | `Target stream with 10 protections checked` | **Balanced** | `writeskew.core.models.Target` |
| **Level 1 (P1.0)** | *Internal Route Buffer* | **Level 2 (D1.1)** | `OpenAPI Route Spec Buffer (list[Route])` | **Encapsulated** | `writeskew.core.models.Route` |
| **Level 1 (P1.0)** | *Internal Catalog Buffer* | **Level 2 (D1.2)** | `Database Catalog Store (Catalog)` | **Encapsulated** | `writeskew.discovery.catalog.Catalog` |

All data stores and inter-process streams are strictly encapsulated within their respective architectural boundaries. The data dictionary in Section 5.2 ([`05b-data-dictionary.md`](05b-data-dictionary.md), Task `S4-A-05`) defines every individual field, composite type, and serialization format for these flows.
