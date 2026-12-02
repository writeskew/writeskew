# 5. System Design Models

## 5.4 System Architecture and Deployment Model

### 5.4.1 Overview & Architectural Style

**writeskew** v0.1 is an open-source command-line and agent tool that detects, proves, and generates regression tests for concurrency race conditions (check-then-write anti-patterns) in web applications built with FastAPI, SQLAlchemy 2, and PostgreSQL inside an isolated Docker sandbox.

The system is architected around three foundational design principles established across the project's Architecture Decision Records:
1. **Contracts-First Layered Architecture ([ADR-0004](../../docs/adr/0004-contracts-first-lanes.md)):** Strict separation of concerns across five sprint lanes (`A` Discovery, `B` Sandbox & CI, `C` Execution & Oracle, `D` Output & MCP, and `E` Experience). Subsystems communicate solely across frozen Pydantic contracts defined in [`src/writeskew/core/models.py`](../../src/writeskew/core/models.py) and interfaces in [`interfaces.py`](../../src/writeskew/core/interfaces.py).
2. **Hermetic Containerized Sandbox Isolation ([`docs/architecture.md`](../../docs/architecture.md), [`docs/safety.md`](../../docs/safety.md)):** The application under test, its relational database, third-party mock stubs, and the burst driver run entirely inside an internal Docker network (`ws_sandbox`) with zero egress to the public internet and zero published host ports.
3. **In-Sandbox Synchronization ([ADR-0003](../../docs/adr/0003-burst-defaults.md)):** Bursts are dispatched by a dedicated driver container running adjacent to the target application inside the virtual bridge network, eliminating host port-forwarding latency and scheduling jitter.

---

### 5.4.2 System Architecture Diagram

Figure 5.4 illustrates the five architectural layers of writeskew, their constituent components, explicit technology labels, shared data stores, runtime container isolation, and external deployment topologies.

![Figure 5.4 — writeskew Architecture and Deployment Model (v0.1)](../diagrams/architecture.png)

*Figure 5.4 — writeskew Architecture and Deployment Model (v0.1), exported from [`architecture.drawio`](../diagrams/architecture.drawio).*

---

### 5.4.3 Layer Decomposition

The system is decomposed into five distinct layers:

#### Layer 1: Presentation & Agent Protocol Layer
The entry point for both human developers and autonomous AI coding agents:
- **writeskew CLI (`src/writeskew/cli.py` · Lane D):** Built with **Typer 0.12** and **Click 8.1**. Exposes human-oriented subcommands: `scan` (full race condition search), `doctor` (sandbox pre-flight diagnostics), `verify` (50-burst verification of proposed code fixes), and `show` (finding inspection). Emits deterministic binary exit codes (`0` for clean/fix verified, `1` for reproducible race, `2` for configuration/runtime error).
- **Model Context Protocol (MCP) Server (`src/writeskew/mcp/server.py` · Lane D):** Implemented using **FastMCP 1.30** over **stdio JSON-RPC 2.0**. Enables AI coding agents (Claude Code, Cursor, Copilot) to discover routes, run scans, inspect structured findings, and verify code fixes directly through standardized agent tool calls (`FR-26`).
- **Pytest Plugin & Testing SDK (`writeskew.testing`, `output/testgen.py` · Lanes D + E):** Integrates via **pytest 8.0+** (`pytest11` entry point in `pyproject.toml`). Synthesizes standalone, self-contained Python regression test scripts that reproduce detected race conditions without manual test authoring (`FR-24`).

#### Layer 2: Application & Analysis Pipeline Core
The central orchestration and domain logic layer coordinating analysis phases across frozen contracts:
- **Scan & Verify Pipeline Coordinator (`src/writeskew/pipeline.py`, `verify.py` · Lane D):** Driven by Python's native **asyncio** event loop. Manages sequential pipeline progression: Discovery → Sandbox Setup → Boundary Seeding → Burst Execution → Oracle Evaluation → Reporting.
- **Discovery Subsystem (`src/writeskew/discovery/` · Lane A):** Extracts data-modifying routes from **OpenAPI 3.0/3.1** schemas (`openapi.py`), inspects relational schemas and constraints via the **SQLAlchemy 2** catalog inspector (`catalog.py`), executes harmless dry-run HTTP probes (`dryrun.py`), applies 10 sound safe-by-construction protection rules (`targets.py`), and attributes database queries to application source lines via the in-app hook (`agent/hook.py`).
- **Sandbox & Seeding Subsystem (`src/writeskew/sandbox/` · Lane B):** Controls container lifecycle through the **Docker Compose v2 API** (`compose.py`), validates database addresses with strict DSN guards (`guard.py`), seeds vulnerable boundary values (`seed.py`), generates multi-user identity headers (`identity.py`), and executes pre-flight environment checks (`doctor.py`).
- **Execution Engine (`src/writeskew/execution/` · Lane C):** Dispatches sequential control runs (`serial.py`) and simultaneous bursts (`burst.py`) using **TCP socket pairs** with last-byte release synchronization, achieving sub-100µs packet arrival spreads. Filters nondeterministic routes (`FR-14`).
- **Oracle & Reporting Subsystem (`src/writeskew/oracle/`, `output/` · Lanes C, D, E):** Computes invariant state checksums (`normalize.py`), diffs post-run database states (`compare.py`), shrinks findings to smallest $N$ (`evidence.py`), reconstructs interleaved SQL operation timelines (`timeline.py`), and renders offline interactive HTML reports using **Jinja2 3.1** and **Overprint** design tokens (`html_report.py`).

#### Layer 3: Data & Contract Storage Layer
Decouples analysis subsystems through append-only files, serialized JSON models, and zero-copy database tables:
- **Configuration Store (D4):** Reads `writeskew.toml` via **PyYAML 6.0** and TOML parsers, holding user options, worker overrides, and route filter rules.
- **In-App SQL Trace Store (D1):** Mounted volume at `/writeskew/trace/*.jsonl`. Streams intercepted `SqlEvent` records capturing statement text, bound parameters, execution timestamps, and source call sites.
- **Findings & Verify Artifact Store (D3):** Persists serialized JSON payloads adhering to `docs/report.schema.json` at `.writeskew/writeskew-findings.json` and `.writeskew/writeskew-verify.json`.
- **Database Snapshot Store (D2):** Uses PostgreSQL fast table clones (`ws_snap_<table_name>`) created via `CREATE TABLE ... AS TABLE ... WITH DATA`. Restores pristine state between test trials in under 5 milliseconds without restarting containers.

#### Layer 4: Isolated Sandbox Deployment (Docker Compose)
A hermetic virtual network environment running four dedicated containers:
- **`api` Container:** Target application server running Python 3.11+ with Uvicorn/Gunicorn configured for at least 4 concurrent workers (`WEB_CONCURRENCY=4`). Mounts the in-app trace hook read-only at `/writeskew/agent/sitecustomize.py`. Listens on internal port 8000 with zero published host ports. Hardened with `cap_drop: [ALL]` and `no-new-privileges: true`.
- **`db` Container:** Dedicated **PostgreSQL 16 Alpine** container on internal bridge port 5432. Configured for testing throughput (`fsync=off`, `synchronous_commit=off`). Serves schema catalogs, application data, and snapshot clone tables. Protected by `guard.py` which rejects any DSN resolving outside `ws_sandbox`.
- **`driver` Container:** Dedicated **Python 3.12-slim** burst runner residing directly on the internal network alongside `api`. Releases synchronized socket bursts locally to eliminate host-to-container port-forwarding jitter. Mounts `/writeskew/out` for handoff communication.
- **`stubs` Container:** Dedicated **Python 3.12** HTTP mock service mocking third-party payment, SMS, and email APIs (`api.stripe.com`, `api.razorpay.com`, `api.sendgrid.com`, `api.twilio.com`). Emits dynamic SSL certificates via a shared CA volume (`ws_stub_ca`) and records idempotent call signatures to detect duplicate payment charging or email replays (`FR-15`).

#### Layer 5: Deployment Topology & Distribution
- **Developer Workstation:** Local execution on macOS, Linux, or Windows 11 WSL2 with Docker Desktop or Docker Engine. Installs in under 5 minutes via `pipx install writeskew` or `uv tool install` without cloud dependencies.
- **Continuous Integration (CI):** Automated GitHub Actions workflow (`.github/workflows/ci.yml`) on `ubuntu-latest`. Executes test suites across Python 3.11 and 3.13, builds MkDocs documentation under `--strict`, runs the clean-machine install check within 300 seconds, and gates pull requests with the Docker spike gate.
- **Distribution & Package Registry:** Release workflow (`.github/workflows/release.yml`) publishing signed pure-Python wheels (`.whl`) and source distributions (`.tar.gz`) to TestPyPI and PyPI using OpenID Connect (OIDC) Trusted Publishing (`id-token: write`) and Sigstore cryptographic build provenance attestations (`PEP 740`).

---

### 5.4.4 Component & Technology Justification

Every technology chosen for writeskew fulfills a specific functional or architectural requirement. Table 5.1 provides a one-line justification for each component:

| Technology | Layer | Justification (Why It Fits) |
|---|---|---|
| **Python 3.11+** | Core / All | Provides modern structural type annotations, native `asyncio` networking, and seamless compatibility with target FastAPI and SQLAlchemy applications. |
| **Typer 0.12 & Click 8.1** | Presentation (L1) | Delivers type-hinted command-line parsing, automatic shell completions, and modular subcommand registration (`scan`, `doctor`, `verify`). |
| **FastMCP 1.30** | Presentation (L1) | Implements the official Model Context Protocol over stdio JSON-RPC, exposing structured tool calls to autonomous AI coding agents without network overhead. |
| **Pydantic 2.7** | Core / Contracts (L2) | Enforces frozen, runtime-validated contract schemas (`Target`, `SqlEvent`, `Finding`, `ScanReport`) with millisecond-grade serialization. |
| **Docker Compose v2** | Sandbox (L4) | Provisions multi-container environments declaratively while guaranteeing network isolation, custom DNS aliasing, and zero host network pollution. |
| **PostgreSQL 16 Alpine** | Database (L4) | Targets the primary production relational database of modern web backends and provides rich system catalogs (`pg_catalog`) and fast table cloning. |
| **FastAPI & SQLAlchemy 2** | Sandbox (L4) | Represents the primary web framework and ORM target for concurrency analysis, where check-then-write race conditions are most prevalent. |
| **psycopg 3 (Binary)** | Sandbox / Driver (L4) | Offers native async/sync PostgreSQL connectivity with binary COPY protocols and pipeline mode for sub-millisecond snapshot introspection. |
| **TCP Socket Pairs** | Execution (L2) | Enables microsecond-level burst release by holding request payloads in socket buffers and synchronizing release on the final terminating byte. |
| **Jinja2 3.1** | Output (L2) | Compiles self-contained, offline single-file HTML reports embedding Overprint CSS tokens, SVG timelines, and interactive tabs with zero CDN dependencies. |
| **pytest 8.0+** | Testing SDK (L1) | Provides the standard Python testing harness, extended via `pytest11` entry points to execute generated regression proofs against the sandbox. |
| **GitHub Actions & OIDC** | CI / Release (L5) | Automates multi-version testing and enables secretless PyPI publishing via cryptographic OpenID Connect identity tokens (`PEP 740`). |

*Table 5.1 — Technology attribution and architectural justification for writeskew components.*

---

### 5.4.5 Scalability Characteristics (What Scales)

writeskew is engineered for high test efficiency, minimizing the wall-clock duration required to detect or rule out race conditions:

1. **Parallel Execution Across Disjoint Targets:**
   - Independent API endpoints and database tables are analyzed concurrently. Because target routes operate on distinct table partitions or relational boundaries, discovery and execution phases can evaluate multiple endpoints in parallel without cross-test data pollution.
2. **Early-Stopping Proof Heuristics:**
   - The execution engine does not waste time executing exhaustive burst iterations on vulnerable routes. Once two consecutive burst trials reproduce the same invariant violation (`EvidenceLevel.REPRODUCED`), the engine terminates testing for that target immediately (`FR-18`). This reduces execution time by 75–85% on buggy code.
3. **Sub-5ms Zero-Copy Snapshot Cloning:**
   - Instead of restarting database containers or restoring multi-megabyte `pg_dump` SQL files between test trials, writeskew clones state using `CREATE TABLE ws_snap_x AS TABLE x WITH DATA`. Restores execute via `TRUNCATE` and `INSERT INTO ... SELECT * FROM ws_snap_x` in under 5 milliseconds, enabling hundreds of test trials per minute.
4. **In-Sandbox Socket Burst Release:**
   - Running the burst driver container directly inside the Docker bridge network eliminates host port-forwarding latency. The driver buffers $N$ full HTTP requests and flushes their final bytes across simultaneous sockets, achieving release spreads under 100 microseconds.

---

### 5.4.6 Architectural Bottlenecks and Limitations

Understanding the operational boundaries of writeskew is vital for proper deployment in CI and development environments. Table 5.2 outlines five major architectural limits and their concrete engineering effects:

| # | Bottleneck / Limitation | Root Cause | Engineering Effect & Impact | Mitigation / Recommendation |
|---|---|---|---|---|
| **1** | **Host CPU Cores Cap Concurrency** | Physical and virtual CPU cores bound true simultaneous OS thread/process execution. | On machines with &lt; 4 CPU cores (e.g. low-tier CI runners), the target application server cannot execute 4 worker threads simultaneously. Thread preemption and scheduling jitter widen request release spreads beyond 100µs, decreasing race reproduction probability unless worker counts are scaled. | Run tests on machines with &ge; 4 physical cores. Pre-flight `doctor` detects low core counts and issues actionable warnings. |
| **2** | **Docker Startup & Container Provisioning Overhead** | Spinning up four Docker Compose services (`api`, `db`, `driver`, `stubs`), creating virtual networks, and mounting volumes incurs container initialization latency. | A cold sandbox startup requires 3–5 seconds before the first probe request can execute. This creates a fixed latency floor regardless of application size, preventing sub-second scan runs. | Reuse running sandbox containers across repeat test runs (`writeskew verify` reuses active sandbox state); run `doctor` once during initialization. |
| **3** | **Snapshot Restore Serialization & Table Locks** | Restoring database state via `TRUNCATE` and `INSERT INTO ... SELECT * FROM ws_snap_*` requires exclusive table locks (`ACCESS EXCLUSIVE`) in PostgreSQL. | Snapshot resets cannot be interleaved concurrently across multiple workers targeting the same tables. Burst iterations on an individual target route must remain strictly serialized between snapshot restorations to avoid deadlock. | Pipeline coordinator serializes burst trials per target while fanning out independent target routes across isolated database schemas. |
| **4** | **Single-Host Shared-Memory Execution Boundary** | All containers (`api`, `db`, `driver`, `stubs`) share a single local Docker daemon and host filesystem for trace volume mounts (`/writeskew/trace/*.jsonl`). | Distributed multi-node execution across multiple physical servers or Kubernetes clusters is unsupported in v0.1. Total analysis throughput is bounded by the memory and disk I/O of a single host workstation. | Sufficient for v0.1 scope (single-app testing); roadmap tasks plan remote driver agents communicating over gRPC/WebSocket for cluster scanning. |
| **5** | **Target Framework & RDBMS Specialization** | The in-app SQL hook, metadata introspection, and snapshot syntax are deeply coupled to SQLAlchemy 2, asyncpg/psycopg, and PostgreSQL's `pg_catalog`. | Non-relational databases (MongoDB, DynamoDB, Redis) and alternative SQL dialects (MySQL, SQLite, SQL Server) cannot be analyzed under production scan without custom driver hooks and syntax adapters. | v0.1 explicitly targets FastAPI + SQLAlchemy 2 + PostgreSQL; roadmap plans modular RDBMS adapters for MySQL and SQLite in v0.2. |

*Table 5.2 — Architectural bottlenecks, limitations, root causes, and engineering effects.*

---

### 5.4.7 Traceability to Architecture Decision Records (ADRs)

The architecture and deployment design directly implements the decisions documented in [`docs/architecture.md`](../../docs/architecture.md), [`docs/safety.md`](../../docs/safety.md), and the project's ADR repository ([`docs/adr/`](../../docs/adr/)):
- **[ADR-0001 (Apache-2.0 License)](../../docs/adr/0001-license-apache-2.md):** Establishes permissive open-source licensing for the CLI, benchmarks, and CI distribution.
- **[ADR-0003 (Burst Defaults and In-Sandbox Synchronization)](../../docs/adr/0003-burst-defaults.md):** Defines warm-up bursts, `N = 2` detection trials, early stopping after 2 violations, and running the burst driver inside the sandbox network.
- **[ADR-0004 (Contracts-First Parallel Lanes)](../../docs/adr/0004-contracts-first-lanes.md):** Formalizes the separation between Presentation (L1), Pipeline (L2), Storage (L3), and Sandbox (L4) via frozen Pydantic models.
- **[ADR-0006 (Fast Table Snapshot Restores)](../../docs/adr/0006-snapshot-method.md):** Replaces container restarts with zero-copy `ws_snap_*` table cloning for sub-5ms state resets.
- **[ADR-0007 (Synthesized Test Identities)](../../docs/adr/0007-identities.md):** Standardizes single-user and multi-user authentication modes across sandbox runs.
- **Hermetic Sandbox & OIDC Release Topology ([`docs/safety.md`](../../docs/safety.md), [`scrum/release.md`](../../scrum/release.md)):** Enforces internal Docker networking with blocked egress, DSN refusal guards, and secretless PyPI Trusted Publishing via OIDC.
