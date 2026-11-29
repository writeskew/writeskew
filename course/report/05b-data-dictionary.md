# 5. System Design Models

## 5.2 Data Dictionary

### 5.2.1 Purpose & Data Modeling Standards

The **writeskew** Data Dictionary provides a definitive, centralized catalog of all data stores, composite data flows, and constituent data elements utilized across the system. It forms the formal specification accompanying the Data Flow Diagrams (DFD Level 0, Level 1, and Level 2) presented in Section 5.1 ([`05a-dfd.md`](05a-dfd.md)) and fulfills task `S4-A-05` (Jira `SKEW-101`).

In accordance with structured systems analysis standards (Yourdon / DeMarco notation) and modern typed software engineering practices, the data dictionary enforces three core principles:
1. **Exact Vocabulary Alignment:** Every data flow and data store name in this dictionary matches the labels on the DFD diagrams (`dfd-level-0.drawio`, `dfd-level-1.drawio`, and `dfd-level-2.drawio`) verbatim.
2. **Contracts-First Traceability:** High-level pipeline flows map directly to immutable Pydantic v2 schemas defined in [`src/writeskew/core/models.py`](../../src/writeskew/core/models.py), ensuring that architecture models and runtime contracts remain synchronized.
3. **Completeness & Self-Containment:** Every record specifies constituent data fields, exact primitive or composite types, semantic interpretations, non-empty validation constraints, and concrete production examples drawn from the reference RaceBench benchmark suite.

---

### 5.2.2 Data Store Dictionary

The writeskew architecture utilizes six primary data stores to decouple pipeline phases, isolate state across concurrent runs, and preserve audit trails. Stores `D1` through `D4` operate at the system pipeline level (Level 1), while stores `D1.1` and `D1.2` act as internal buffers within the Discovery subsystem (Level 2).

#### Table 5.2 — Data Store Specifications

| Store ID | Store Name | Physical Medium & Location | Description & Purpose | Made Of (Internal Schema / Fields) | Inflowing Sources | Outflowing Destinations | Retention & Concurrency Policy |
|---|---|---|---|---|---|---|---|
| **D1** | **SQL Trace Store** | Append-only JSONL files on shared container volume (`/writeskew/trace/*.jsonl`) | Captures raw, in-app SQLAlchemy execution statements, parameters, call-sites, and monotonic timestamps intercepted during dry runs and burst executions. | Serialized `SqlEvent` records: `ts_ns`, `pid`, `request_id`, `connection_id`, `txn_seq`, `kind`, `statement`, `parameters`, `tables`, `for_update`, `call_site`. | Process 1.3 (Dry Run Probes), App Under Test (In-app hook during bursts) | Process 1.4 (Identify Race Targets), Process 4.0 (Oracle Timeline Reconstruction) | Persists for the duration of the scan; rotated or purged upon session teardown. Append-only across worker processes. |
| **D2** | **Database Snapshot Store** | In-database relational table clones (`CREATE TABLE ws_snap_<tbl> AS TABLE <tbl> WITH DATA`) | Zero-copy baseline database state snapshots captured prior to test execution, enabling sub-second state rollback between serial and burst runs without container reboots. | Exact duplicate of application tables matching target schema; includes all seeded rows, balances, inventory counters, and relational foreign keys. | Process 2.0 (Sandbox & Boundary Seeding via `snapshot()`) | Process 3.0 (Execute Concurrency Tests via `restore()`) | Managed inside PostgreSQL 16 container. Dropped at scan completion; isolated by DSN guard. |
| **D3** | **Findings & Report Store** | Local filesystem JSON document (`.writeskew/report.json` / `scan.json`) | Persistent store for validated scan results, containing structured findings, execution statistics, skipped routes, and reproduction evidence conforming to `docs/report.schema.json`. | Serialized `ScanReport`: `contract_version`, `tool_version`, `app`, `started_at`, `duration_s`, `routes_total`, `routes_changing_data`, `targets`, `findings`, `passed`, `nondeterministic`, `skipped`. | Process 5.0 (Output, Reporting & Test Generation) | Developer / QA (CLI inspection), AI Agent (MCP query tools), CI Gate | Persists in workspace `.writeskew/` directory; overwritten upon subsequent full scans. |
| **D4** | **Configuration Store** | File-based TOML document (`writeskew.toml`) merged with runtime CLI flags | In-memory and persisted configuration parameters specifying worker counts, burst concurrency size ($N$), network timeouts, and route inclusion/exclusion filters. | Typed `Config` object: `app.target`, `app.compose_file`, `app.service`, `scan.concurrency`, `scan.bursts`, `scan.workers`, `scan.timeout_s`, `scan.include_routes`, `scan.exclude_routes`. | Developer / QA Engineer (`writeskew.toml` / CLI options) | Process 1.0 (Target Discovery), Process 2.0 (Seeding), Process 3.0 (Burst Engine), Process 5.0 (Report Output) | Read-only during scan execution; immutable once parsed. |
| **D1.1** | **OpenAPI Route Spec Buffer** | In-memory structured list (`list[Route]`) | Ephemeral internal buffer within Process 1.0 storing parsed HTTP endpoints, method verbs, parameter formats, and generated sample payloads extracted from OpenAPI documentation. | Collection of `Route` models: `method`, `path`, `operation_id`, `changes_data`, `request_schema`, `example_body`, `path_params`, `headers`, `needs_auth`, `skip_reason`. | Process 1.1 (Extract Routes & Schemas) | Process 1.3 (Execute Dry Run Probes), Process 1.4 (Identify Race Targets) | Ephemeral process memory in Lane A; discarded after Target list emission. |
| **D1.2** | **Database Catalog Store** | In-memory relational metadata dictionary (`Catalog`) | Cached relational catalog structure extracted from PostgreSQL `pg_catalog`, mapping all application tables, primary keys, foreign keys, unique indices, and check constraints. | `Catalog` object containing `tables: dict[str, TableCatalog]`, where each entry defines `columns`, `primary_key`, `foreign_keys`, `unique_indexes`, and `check_constraints`. | Process 1.2 (Introspect Database Catalog) | Process 1.4 (Identify Race Targets & Check Protections) | Cached for the duration of discovery; thread-safe and read-only. |

---

### 5.2.3 Data Flow Dictionary

Every boundary and internal data flow represented across DFD Level 0, Level 1, and Level 2 is defined below. Names match diagram flow labels exactly.

#### Table 5.3 — DFD Level 0 Boundary Data Flows

| Flow Name | Source Entity / Process | Destination Entity / Process | Description & Purpose | Made Of (Constituent Data Elements / Fields) |
|---|---|---|---|---|
| `CLI Command & Options` | Developer / QA Engineer | Process 0 (writeskew System) | Invocation command, target path, execution mode, and tuning options dispatched via terminal. | Target path (`str`), `--workers` (`int`), `--concurrency` (`int`), `--output` (`str`), `--route` (`str`), `--bursts` (`int`), `--verbose` (`bool`). |
| `Terminal Summary, Exit Code (0/1), HTML Report, Generated Pytest File` | Process 0 (writeskew System) | Developer / QA Engineer | Comprehensive human-readable deliverables including terminal verdict table, exit code, offline HTML dashboard, and reproducible pytest script. | ANSI terminal table, process exit status (`0` clean, `1` bug found), standalone `report.html` (embedded assets), executable `test_race_*.py` script. |
| `MCP Tool Invocation` | AI Coding Agent (MCP Client) | Process 0 (writeskew System) | JSON-RPC 2.0 tool invocation from AI agents (Claude Code, Cursor, Copilot) requesting analysis or verification. | Tool name (`writeskew_scan`, `writeskew_verify`, `writeskew_get_finding`), arguments dictionary (`target_path`, `finding_id`, `concurrency`), JSON-RPC `id`. |
| `Tool Results & Structured Findings JSON` | Process 0 (writeskew System) | AI Coding Agent (MCP Client) | Structured, machine-readable JSON results returned over stdio to guide autonomous agent remediation loops. | JSON-RPC response object containing serialized `Finding` list, timeline steps, affected source code lines, reproduction rates, and recommended fix guidance. |
| `Dry-Run Probes & Last-Byte Synchronized Bursts (HTTP)` | Process 0 (writeskew System) | Application Under Test (Sandbox API Container) | Inbound HTTP network requests dispatched to execute initial dry-run tracing or synchronized concurrent bursts. | HTTP/1.1 byte streams: Method, Request-URI, Headers (`Host`, `Content-Type`, `Idempotency-Key`, `X-Writeskew-Request`), JSON body payload. |
| `HTTP Responses & In-App SQL Traces` | Application Under Test (Sandbox API Container) | Process 0 (writeskew System) | HTTP response status/bodies from the application, alongside intercepted SQL execution events streamed from in-app hook. | HTTP response status (`200`, `201`, `422`), response JSON, raw `SqlEvent` lines (`statement`, `parameters`, `call_site`, `ts_ns`). |
| `Catalog Queries, Boundary Seeding SQL, Snapshot / Restore Commands (ws_snap_*)` | Process 0 (writeskew System) | Sandbox Database (PostgreSQL 16 Container) | Administrative and transactional SQL queries dispatched to introspect system catalog, seed boundary test data, and manage fast table snapshots. | DDL statements (`CREATE TABLE ws_snap_*`), DML statements (`INSERT INTO ...`, `UPDATE ...`), DCL/administrative queries against `pg_catalog`. |
| `Catalog Metadata (PK, FK, unique indexes), Normalized Row Counts & Numeric Sums` | Sandbox Database (PostgreSQL 16 Container) | Process 0 (writeskew System) | Structural schema constraints returned by database engine, and post-run table state metrics used for oracle invariant comparison. | `pg_attribute`, `pg_constraint`, `pg_index` records; tabular aggregates: `COUNT(*)`, `SUM(<col>)`, duplicate count metrics (`<col>.dupes`). |
| `Pull Request Trigger & Workflow Job Invocation` | GitHub Actions CI Runner | Process 0 (writeskew System) | CI workflow invocation event triggering automated regression execution on proposed code changes. | Git commit SHA, branch ref (`refs/pull/*`), event type (`pull_request`, `push`), runner environment variables (`CI=true`). |
| `Binary Gate Pass/Fail Result & Exit Code (0/1)` | Process 0 (writeskew System) | GitHub Actions CI Runner | Binary process termination code determining build pass/fail status in automated CI gating. | Integer return code: `0` (Success: no race conditions reproduced), `1` (Failure: one or more `reproduced` race conditions confirmed). |

---

#### Table 5.4 — DFD Level 1 Pipeline Data Flows

| Flow Name | Source Process / Store | Destination Process / Store | Description & Purpose | Made Of (Constituent Data Elements / Fields) | Seam Contract Model in Code |
|---|---|---|---|---|---|
| `list[Target] & boundary_plan` | Process 1.0 (Discover Race Targets) | Process 2.0 (Sandbox & Boundary Seeding) | Refined collection of unprotected check-then-write endpoints coupled with target-specific boundary data plans. | List of `Target` instances: `route: Route`, `table: str`, `likely_class: BugClass`, `read_sql: str`, `write_sql: str`, `read_site: CallSite`, `write_site: CallSite`, `checked_columns: list[str]`, `risk: int`. | `writeskew.core.models.Target` |
| `list[HttpRequest] (serial & burst)` | Process 2.0 (Sandbox & Boundary Seeding) | Process 3.0 (Execute Concurrency Tests) | Batch of $N$ synthesized HTTP requests configured with appropriate identity tokens, parameters, and bodies ready for execution. | List of `HttpRequest` models: `method: str`, `path: str`, `headers: dict[str, str]`, `json_body: dict \| list \| None`. | `writeskew.core.models.HttpRequest` |
| `Run pair (serial & burst)` | Process 3.0 (Execute Concurrency Tests) | Process 4.0 (Oracle & Evidence Engine) | Paired execution records containing baseline serial results ($N$ requests sequentially) and synchronized burst results ($N$ requests at once). | Two `Run` models: `kind: RunKind` (`serial` vs `burst`), `n: int`, `statuses: list[int]`, `state: NormalizedState`, `release_spread_us: float`, `started_at: datetime`. | `writeskew.core.models.Run` |
| `list[Finding] (WS-001..)` | Process 4.0 (Oracle & Evidence Engine) | Process 5.0 (Output, Reporting & Test Gen) | Formal findings representing verified concurrency bugs that exhibited invariant violations across serial and burst runs. | List of `Finding` models: `id: str`, `route: str`, `bug_class: BugClass`, `level: EvidenceLevel`, `rate: Rate`, `serial: NormalizedState`, `worst_burst: NormalizedState`, `differences: list[Difference]`, `timeline: list[TimelineEvent]`. | `writeskew.core.models.Finding` |
| `ScanReport / findings` | Process 5.0 (Output, Reporting & Test Gen) | Store D3 (Findings & Report Store) | Serialized full scan report written to local JSON storage for persistence and tool integration. | Complete `ScanReport` document containing tool metadata, application profile, runtime durations, finding array, passed routes, and skip logs. | `writeskew.core.models.ScanReport` |
| `SqlEvents via hook` | External App Under Test | Store D1 (SQL Trace Store) | Real-time SQL statement interception stream generated by SQLAlchemy event listener mounted inside app container. | Appended JSON lines representing `SqlEvent` models with timestamp, connection ID, transaction sequence, statement text, parameters, and stack call-site. | `writeskew.core.models.SqlEvent` |
| `RequestTrace` | Store D1 (SQL Trace Store) | Process 1.0 (Discover Race Targets) | Consolidated trace records representing all SQL operations executed during a single dry-run probe request. | `RequestTrace` model: `request_id: str`, `route: str`, `status_code: int`, `events: list[SqlEvent]`, `skip_reason: str \| None`, `stub_calls: int`. | `writeskew.core.models.RequestTrace` |
| `worst-burst SqlEvents` | Store D1 (SQL Trace Store) | Process 4.0 (Oracle & Evidence Engine) | Selected trace logs from the burst run exhibiting the most severe invariant divergence, used for timeline reconstruction. | Filtered list of `SqlEvent` records tagged with request copy IDs (`b<burst>-c<copy>`), transaction sequences, and statement timestamps. | `list[writeskew.core.models.SqlEvent]` |
| `snapshot()` | Process 2.0 (Sandbox & Boundary Seeding) | Store D2 (Database Snapshot Store) | Transactional command instructing PostgreSQL to capture baseline table state into `ws_snap_*` clone tables. | SQL DDL: `CREATE TABLE ws_snap_<table> AS TABLE <table> WITH DATA` for every table touched by the target route. | PostgreSQL DDL Command |
| `restore()` | Process 3.0 (Execute Concurrency Tests) | Store D2 (Database Snapshot Store) | Rollback command restoring application tables from clone tables to establish identical initial state before each burst trial. | SQL DML: `TRUNCATE <table>; INSERT INTO <table> SELECT * FROM ws_snap_<table>;` executed within guarded connection. | PostgreSQL DML Command |
| `targets/routes` | Store D4 (Configuration Store) | Process 1.0 (Discover Race Targets) | User-defined route inclusion and exclusion rules filtering OpenAPI discovery scope. | Route glob patterns, specific route keys (`POST /orders`), or HTTP verb filters from `writeskew.toml` (`[scan] include_routes`). | `writeskew.core.config.Config` |
| `identity modes` | Store D4 (Configuration Store) | Process 2.0 (Sandbox & Boundary Seeding) | Configuration parameters specifying whether requests simulate a single user or multiple concurrent distinct users. | `IdentityMode` enum value (`same-user` vs `many-users`) and pool sizing parameters ($N=20$). | `writeskew.core.models.IdentityMode` |
| `report options` | Store D4 (Configuration Store) | Process 5.0 (Output, Reporting & Test Gen) | Output configuration specifying report destinations, formats, and generated test output paths. | Flags: `--output <path>`, `--test-out <path>`, `--no-html`, `--verbose`, template overrides. | `writeskew.core.config.Config` |
| `Report HTML, Terminal, Pytest` | Process 5.0 (Output, Reporting & Test Gen) | External Developer / QA | Generated human deliverables presented via CLI stdout and written to disk. | Formatted terminal text, single-file `report.html`, and standalone executable `test_race_<id>.py`. | Rendered artifacts |
| `JSON-RPC Tool Results` | Process 5.0 (Output, Reporting & Test Gen) | External AI Agent (MCP) | JSON-RPC response payloads containing findings and status codes dispatched over stdio. | Standard JSON-RPC 2.0 response objects wrapping `Finding` or `ScanReport` dictionaries. | MCP Protocol Spec |
| `Exit Code 0/1 & Gate Status` | Process 5.0 (Output, Reporting & Test Gen) | External GitHub CI (PR Gate) | Process exit code signaling build health to continuous integration runner. | Integer: `0` (clean) or `1` (reproduced race condition detected). | OS Process Exit Code |
| `pg_catalog queries` | Process 1.0 (Discover Race Targets) | External Sandbox Database | Introspection queries dispatched to read database schema metadata. | SQL SELECT queries targeting `pg_catalog.pg_attribute`, `pg_catalog.pg_constraint`, and `information_schema.columns`. | PostgreSQL System Queries |
| `burst HTTP requests` | Process 3.0 (Execute Concurrency Tests) | External App Under Test | Batched concurrent HTTP requests fired simultaneously with last-byte socket synchronization. | Stream of $N$ synchronized TCP payloads released concurrently across pre-connected socket buffers. | Raw HTTP/1.1 socket bytes |

---

#### Table 5.5 — DFD Level 2 Discovery Subsystem Data Flows

| Flow Name | Source Process / Store | Destination Process / Store | Description & Purpose | Made Of (Constituent Data Elements / Fields) | Seam Contract Model in Code |
|---|---|---|---|---|---|
| `GET /openapi.json schema` | External App Under Test | Process 1.1 (Extract Routes & Schemas) | Ingested raw OpenAPI specification file exposing application routes and payload schemas. | Standard OpenAPI 3.0/3.1 JSON or YAML dictionary including `paths`, `components.schemas`, `securitySchemes`. | `dict[str, Any]` |
| `list[Route]` | Process 1.1 (Extract Routes & Schemas) | Store D1.1 (OpenAPI Route Spec Buffer) | Normalized collection of all extracted application route operations tagged with data modification properties. | List of `Route` models: `method`, `path`, `operation_id`, `changes_data`, `request_schema`, `example_body`, `headers`. | `list[writeskew.core.models.Route]` |
| `data-changing Route records` | Store D1.1 (OpenAPI Route Spec Buffer) | Process 1.3 (Execute Dry Run Probes) | Filtered subset of routes that perform mutations (`POST`, `PUT`, `PATCH`, `DELETE`), excluding read-only operations. | Routes where `changes_data == True`, equipped with valid synthesized `example_body` payloads. | `list[writeskew.core.models.Route]` |
| `Route metadata (Idempotency-Key headers)` | Store D1.1 (OpenAPI Route Spec Buffer) | Process 1.4 (Identify Race Targets & Protections) | Declared endpoint headers and parameter specifications indicating idempotency protection mechanisms. | Header mappings and security schema metadata extracted from OpenAPI path definition (`headers: {"Idempotency-Key": "..."}`). | `dict[str, str]` |
| `pg_catalog schema & constraint records` | External Sandbox Database | Process 1.2 (Introspect Database Catalog) | Raw relational schema metadata read from PostgreSQL system catalogs. | Result sets from `pg_attribute`, `pg_class`, `pg_constraint`, `pg_index` detailing column nullability, defaults, PKs, FKs, and check rules. | PostgreSQL Catalog Tables |
| `Catalog` | Process 1.2 (Introspect Database Catalog) | Store D1.2 (Database Catalog Store) | Structured, in-memory representation of application database tables and constraint rules. | `Catalog` object with `tables: dict[str, TableCatalog]`, storing parsed primary keys, foreign keys, unique indices, and check conditions. | `writeskew.discovery.catalog.Catalog` |
| `Catalog (foreign_keys, unique_indexes)` | Store D1.2 (Database Catalog Store) | Process 1.4 (Identify Race Targets & Protections) | Table catalog constraints utilized by target analyzer to verify whether queries are covered by database-level protections. | Foreign key mappings (`TableCatalog.foreign_keys`) and unique index definitions used in 10 safe-by-construction rules. | `writeskew.discovery.catalog.Catalog` |
| `Dry-run probe HTTP request` | Process 1.3 (Execute Dry Run Probes) | External App Under Test | Single HTTP request dispatched into sandbox application with valid synthetic input to trace execution behavior. | Valid HTTP/1.1 request generated from route schema by `inputs.py`, carrying unique `X-Writeskew-Request` header. | `writeskew.core.models.HttpRequest` |
| `stream SqlEvent JSON lines` | External App Under Test | Store D1 (SQL Trace Store) | Intercepted database statements streamed from the in-app SQLAlchemy hook during probe processing. | Formatted JSONL strings containing individual `SqlEvent` payloads written to `/writeskew/trace/*.jsonl`. | `writeskew.core.models.SqlEvent` |
| `list[RequestTrace] (events, call_site, skip_reason)` | Process 1.3 (Execute Dry Run Probes) | Process 1.4 (Identify Race Targets & Protections) | Consolidated execution traces correlating HTTP response status with chronological SQL statements and caller stack frames. | List of `RequestTrace` objects grouping intercepted `SqlEvent` items, HTTP status codes (`200`, `422`), and skip reasons. | `list[writeskew.core.models.RequestTrace]` |
| `list[Target] & boundary_plan (checked_columns, call_site, bug_class)` | Process 1.4 (Identify Race Targets & Protections) | Process 2.0 (Boundary Seeding in Level 1) | Output stream of verified race targets that lack all 10 safe-by-construction protections, coupled with suggested boundary seeds. | List of `Target` models containing `Route`, `table`, `likely_class`, `read_sql`, `write_sql`, `read_site`, `write_site`, `checked_columns`, and `boundary_plan`. | `list[writeskew.core.models.Target]` |

---

### 5.2.4 Data Elements Dictionary (Core Models in Code)

Every domain model from [`src/writeskew/core/models.py`](../../src/writeskew/core/models.py) and key discovery catalog types referenced in the DFDs are defined in detail below.

#### 1. Route (`writeskew.core.models.Route`)
Represents a single HTTP endpoint operation parsed from the application's OpenAPI specification (`FR-1`).

| Field Name | Data Type | Meaning, Purpose & Validation Constraints | Concrete Production Example |
|---|---|---|---|
| `method` | `str` | HTTP method verb. Must be uppercase: `POST`, `PUT`, `PATCH`, `DELETE`, `GET`. | `"POST"` |
| `path` | `str` | OpenAPI path template with parameter placeholders. | `"/books/{book_id}/orders"` |
| `operation_id` | `str \| None` | Optional unique operation identifier from OpenAPI spec. Defaults to `None`. | `"create_book_order"` |
| `changes_data` | `bool` | Flag indicating whether the HTTP method modifies state (`True` for `POST`, `PUT`, `PATCH`, `DELETE`). | `True` |
| `request_schema` | `dict[str, Any] \| None` | JSON Schema definition for the request payload. | `{"type": "object", "properties": {"qty": {"type": "integer"}}}` |
| `example_body` | `dict[str, Any] \| None` | Valid synthetic JSON body generated by `inputs.py` for dry-run probes (`FR-3`). | `{"quantity": 1, "buyer_id": "usr_99"}` |
| `path_params` | `dict[str, Any]` | Concrete parameters used to hydrate path placeholders during probe execution. | `{"book_id": 1}` |
| `headers` | `dict[str, str]` | Additional HTTP headers required by the endpoint, such as `Idempotency-Key` (`FR-15`). | `{"Idempotency-Key": "ws-test-key-01"}` |
| `needs_auth` | `bool` | Indicates whether the endpoint mandates authentication tokens. Defaults to `False`. | `False` |
| `skip_reason` | `str \| None` | Internal diagnostic note if dry run failed to elicit valid trace (e.g. unresolvable 422). | `None` (or `"401 Unauthorized: missing bearer token"`) |
| `key` *(property)* | `str` | Computed unique endpoint identifier: `f"{method} {path}"`. | `"POST /books/{book_id}/orders"` |

---

#### 2. CallSite (`writeskew.core.models.CallSite`)
Pinpoints the nearest application source code frame responsible for issuing a SQL query (`FR-20`).

| Field Name | Data Type | Meaning, Purpose & Validation Constraints | Concrete Production Example |
|---|---|---|---|
| `file` | `str` | File path relative to target application root. Never points into framework or ORM internals. | `"app/routers/orders.py"` |
| `line` | `int` | Exact 1-based source line number where query or ORM attribute flush originated. | `42` |
| `function` | `str` | Name of enclosing Python function or method. | `"place_order"` |

---

#### 3. SqlEvent (`writeskew.core.models.SqlEvent`)
Represents an individual SQL query intercepted by the in-app SQLAlchemy listener hook (`FR-3`).

| Field Name | Data Type | Meaning, Purpose & Validation Constraints | Concrete Production Example |
|---|---|---|---|
| `ts_ns` | `int` | Monotonic timestamp in nanoseconds (`time.monotonic_ns()`) captured in app process. | `1732789123456789` |
| `pid` | `int` | Operating system process identifier of the application worker executing the query. | `1402` |
| `request_id` | `str \| None` | Correlating value of `X-Writeskew-Request` header if present; links query to burst copy. | `"b0-c0"` |
| `connection_id` | `int` | Identity handle (`id()`) of the underlying DBAPI connection executing the statement. | `1404981290312` |
| `txn_seq` | `int` | 1-based transaction sequence number incremented upon every commit or rollback on this connection. | `1` |
| `kind` | `SqlKind` (Enum) | Classified SQL operation category: `select`, `insert`, `update`, `delete`, or `other`. | `SqlKind.SELECT` |
| `statement` | `str` | Normalized SQL statement text dispatched to database driver. | `"SELECT stock FROM books WHERE id = %s"` |
| `parameters` | `dict \| list \| None` | Bound query parameters accompanying the statement. | `{"id": 1}` (or `[1]`) |
| `tables` | `list[str]` | List of application table names referenced by the SQL statement. | `["books"]` |
| `for_update` | `bool` | Flag indicating whether the statement acquired an explicit row lock (`FOR UPDATE`). | `False` |
| `call_site` | `CallSite \| None` | Nearest user-code stack frame initiating this SQL execution. | `CallSite(file="app/orders.py", line=42, function="buy")` |

---

#### 4. RequestTrace (`writeskew.core.models.RequestTrace`)
Consolidates all SQL queries and runtime metadata generated during a single dry-run probe (`FR-3`).

| Field Name | Data Type | Meaning, Purpose & Validation Constraints | Concrete Production Example |
|---|---|---|---|
| `request_id` | `str` | Unique tracking identifier assigned to the probe request. | `"probe-post-books-1"` |
| `route` | `str` | Route key corresponding to target operation (`f"{method} {path}"`). | `"POST /books/{book_id}/orders"` |
| `status_code` | `int` | HTTP status code returned by the application in response to the probe. | `200` |
| `events` | `list[SqlEvent]` | Chronological sequence of all SQL events intercepted during request execution. | `[SqlEvent(kind="select", ...), SqlEvent(kind="update", ...)]` |
| `skip_reason` | `str \| None` | Diagnostic explanation if the route was skipped during discovery analysis. | `None` |
| `stub_calls` | `int` | Total count of outbound third-party HTTPS API calls recorded by sandbox stubs (`FR-16`). | `0` (or `1` for Stripe payment) |

---

#### 5. Target (`writeskew.core.models.Target`)
Represents a candidate route exhibiting a check-then-write sequence unprotected by any of the 10 safety rules (`FR-4`).

| Field Name | Data Type | Meaning, Purpose & Validation Constraints | Concrete Production Example |
|---|---|---|---|
| `route` | `Route` | Discovered HTTP route definition. | `Route(method="POST", path="/checkout", ...)` |
| `table` | `str` | Primary database table experiencing unprotected read-then-write operations. | `"books"` |
| `likely_class` | `BugClass` (Enum) | Predicted vulnerability category: `limit_overrun`, `duplicate_creation`, `lost_update`, `retry_duplication`. | `BugClass.LIMIT_OVERRUN` |
| `read_sql` | `str` | Raw SQL statement text of the initial check/read query. | `"SELECT stock FROM books WHERE id = %s"` |
| `write_sql` | `str` | Raw SQL statement text of the subsequent mutating write query. | `"UPDATE books SET stock = %s WHERE id = %s"` |
| `read_site` | `CallSite \| None` | Source code location where the read query was invoked. | `CallSite(file="app/checkout.py", line=23, function="checkout")` |
| `write_site` | `CallSite \| None` | Source code location where the write query or attribute assignment was invoked. | `CallSite(file="app/checkout.py", line=29, function="checkout")` |
| `checked_columns`| `list[str]` | List of specific table columns read and subsequently mutated (`table.column`). | `["books.stock"]` |
| `risk` | `int` | Priority score (0–100) based on checked constraints and mutation impact (`FR-5`). | `80` |

---

#### 6. Boundary (`writeskew.core.models.Boundary`)
Specifies target-specific initial database values required to prime limits prior to execution (`FR-10`).

| Field Name | Data Type | Meaning, Purpose & Validation Constraints | Concrete Production Example |
|---|---|---|---|
| `table` | `str` | Database table name to be primed. | `"books"` |
| `where` | `dict[str, Any]` | Key-value criteria identifying target boundary rows (e.g. primary key). | `{"id": 1}` |
| `set` | `dict[str, Any]` | Column values to apply before burst execution to position data at threshold limit. | `{"stock": 1}` |
| `reason` | `str` | Human-readable explanation of why this boundary value primes race conditions. | `"sets available inventory to 1 to provoke oversell"` |

---

#### 7. SeedPlan (`writeskew.core.models.SeedPlan`)
Encapsulates all boundary conditions and identity configurations required by Lane B sandbox seeding (`FR-10`).

| Field Name | Data Type | Meaning, Purpose & Validation Constraints | Concrete Production Example |
|---|---|---|---|
| `boundaries` | `list[Boundary]` | List of individual table boundary setups to be applied in order. | `[Boundary(table="books", where={"id": 1}, set={"stock": 1})]` |
| `identity` | `IdentityMode` | Simulation identity mode: `same-user` (shared token) or `many-users` (distinct accounts). | `IdentityMode.MANY_USERS` |
| `users` | `int` | Total number of distinct simulated user accounts to seed in the database. | `20` |

---

#### 8. HttpRequest (`writeskew.core.models.HttpRequest`)
Represents a concrete HTTP request synthesized for serial and burst execution (`FR-11`).

| Field Name | Data Type | Meaning, Purpose & Validation Constraints | Concrete Production Example |
|---|---|---|---|
| `method` | `str` | HTTP verb for the request. | `"POST"` |
| `path` | `str` | Concrete path with all template variables hydrated. | `"/books/1/orders"` |
| `headers` | `dict[str, str]` | HTTP request headers including authentication, content-type, and burst tags. | `{"Content-Type": "application/json", "Authorization": "Bearer ws_tok_01"}` |
| `json_body` | `dict \| list \| None` | JSON payload payload to be transmitted in request body. | `{"quantity": 1}` |

---

#### 9. NormalizedState (`writeskew.core.models.NormalizedState`)
The canonical post-run state representation used by the oracle to compare execution invariant outcomes (`FR-16`).

| Field Name | Data Type | Meaning, Purpose & Validation Constraints | Concrete Production Example |
|---|---|---|---|
| `metrics` | `dict[str, int \| float \| list[int]]` | Flat key-value dictionary of normalized database and HTTP invariants. Excludes volatile timestamps, auto-increment IDs, and order-dependent artifacts. | `{"orders.count": 14, "books.stock.sum": -13, "response.codes": [200, 200, 422], "stub.stripe.calls": 14}` |

*Supported metric naming conventions:*
- `<table>.count`: Total row count in table after run.
- `<table>.<col>.sum`: Numerical summation of column values across all rows.
- `<table>.<col>.dupes`: Number of duplicate non-unique entries in column.
- `response.codes`: Sorted list of received HTTP response status integers.
- `stub.<service>.calls`: Total outbound calls made to third-party stub services.

---

#### 10. Run (`writeskew.core.models.Run`)
Captures the complete telemetry and normalized state of a single execution pass (`FR-12`, `FR-13`).

| Field Name | Data Type | Meaning, Purpose & Validation Constraints | Concrete Production Example |
|---|---|---|---|
| `kind` | `RunKind` (Enum) | Execution type: `RunKind.SERIAL` (sequential baseline) or `RunKind.BURST` (synchronized concurrent). | `RunKind.BURST` |
| `n` | `int` | Total number of request copies dispatched during the run. | `20` |
| `statuses` | `list[int]` | Chronological array of received HTTP status codes. | `[200, 200, 200, 422, 422, ...]` |
| `state` | `NormalizedState` | Normalized database and environment metrics captured following run completion. | `NormalizedState(metrics={"orders.count": 14})` |
| `release_spread_us`| `float \| None` | Time in microseconds between first and last released byte (burst mode only). | `142.5` |
| `started_at` | `datetime` | UTC timestamp indicating when the run commenced. | `datetime(2026, 11, 28, 12, 0, 0, tzinfo=timezone.utc)` |

---

#### 11. Difference (`writeskew.core.models.Difference`)
Encapsulates a single metric discrepancy observed between serial baseline and burst runs (`FR-16`).

| Field Name | Data Type | Meaning, Purpose & Validation Constraints | Concrete Production Example |
|---|---|---|---|
| `metric` | `str` | Metric key that exhibited invariant divergence. | `"orders.count"` |
| `serial` | `int \| float \| list[int]` | Observed value during one-at-a-time serial baseline execution. | `1` |
| `burst` | `int \| float \| list[int]` | Observed value during synchronized concurrent burst execution. | `14` |

---

#### 12. Rate (`writeskew.core.models.Rate`)
Quantifies empirical reproduction reliability across multiple burst iterations (`FR-17`).

| Field Name | Data Type | Meaning, Purpose & Validation Constraints | Concrete Production Example |
|---|---|---|---|
| `violations` | `int` | Number of executed bursts that produced invariant differences ($\ge 1$). | `12` |
| `bursts` | `int` | Total number of burst iterations attempted during evaluation. | `20` |

---

#### 13. TimelineEvent (`writeskew.core.models.TimelineEvent`)
Represents an individual step in the reconstructed human-readable race execution timeline (`FR-21`).

| Field Name | Data Type | Meaning, Purpose & Validation Constraints | Concrete Production Example |
|---|---|---|---|
| `t_ms` | `float` | Elapsed milliseconds relative to the first event of the burst. | `1.45` |
| `request` | `int` | 0-based index of concurrent request copy (displayed as Buyer A, B, etc. in UI). | `0` |
| `action` | `str` | Operation category: `read`, `write`, `commit`, or `response`. | `"read"` |
| `detail` | `str` | Human-readable explanation of operation state and values. | `"reads stock = 1"` |
| `call_site` | `CallSite \| None` | Source code frame where the event was initiated. | `CallSite(file="app/checkout.py", line=23, function="checkout")` |

---

#### 14. Finding (`writeskew.core.models.Finding`)
Represents a fully evidenced and classified race condition bug discovered by writeskew (`FR-18`).

| Field Name | Data Type | Meaning, Purpose & Validation Constraints | Concrete Production Example |
|---|---|---|---|
| `id` | `str` | Unique finding identifier matching regex `^WS-\d{3,}$`. | `"WS-001"` |
| `route` | `str` | Endpoint key where vulnerability manifests (`f"{method} {path}"`). | `"POST /checkout"` |
| `bug_class` | `BugClass` (Enum) | Formal bug classification: `limit_overrun`, `duplicate_creation`, `lost_update`, or `retry_duplication`. | `BugClass.LIMIT_OVERRUN` |
| `level` | `EvidenceLevel` (Enum) | Proof strength: `reproduced` ($\ge 2$ bursts differed), `fix_verified` ($0$ of $50$ bursts after fix), or `suspected` (SQL pattern only). | `EvidenceLevel.REPRODUCED` |
| `rate` | `Rate` | Empirical reproduction success rate across burst trials. | `Rate(violations=15, bursts=20)` |
| `n` | `int` | Number of concurrent request copies used in burst. | `20` |
| `smallest_n` | `int \| None` | Minimal concurrency count required to trigger race condition (`FR-19`). | `2` |
| `identity` | `IdentityMode` | Identity configuration under which vulnerability was proven. | `IdentityMode.MANY_USERS` |
| `boundary` | `list[Boundary]` | Boundary preconditions applied to prime the defect. | `[Boundary(table="books", where={"id": 1}, set={"stock": 1})]` |
| `serial` | `NormalizedState` | Expected normalized database state produced by serial run. | `NormalizedState(metrics={"books.stock.sum": 0, "orders.count": 1})` |
| `worst_burst` | `NormalizedState` | Actual corrupted state produced during worst concurrent burst. | `NormalizedState(metrics={"books.stock.sum": -13, "orders.count": 14})` |
| `differences` | `list[Difference]` | Specific metrics proving invariant violation. | `[Difference(metric="orders.count", serial=1, burst=14)]` |
| `read_sql` | `str \| None` | SQL query used to read checked condition. | `"SELECT stock FROM books WHERE id = %s"` |
| `write_sql` | `str \| None` | SQL query performing unprotected state mutation. | `"UPDATE books SET stock = %s WHERE id = %s"` |
| `read_site` | `CallSite \| None` | Source file and line initiating the read. | `CallSite(file="app/checkout.py", line=23, function="checkout")` |
| `write_site` | `CallSite \| None` | Source file and line initiating the write. | `CallSite(file="app/checkout.py", line=29, function="checkout")` |
| `timeline` | `list[TimelineEvent]` | Reconstructed step-by-step interleaving of concurrent requests. | `[TimelineEvent(t_ms=0.2, request=0, action="read", ...), ...]` |
| `headline` | `str` | Concise single-sentence summary of defect impact. | `"1 copy in stock, 20 buyers at once resulted in 14 orders."` |
| `explanation` | `str` | Plain-language narrative generated from Lane E templates detailing cause and remediation. | `"The endpoint reads stock at line 23 without a row lock..."` |
| `test_path` | `str \| None` | Relative path to auto-generated pytest script reproducing the bug (`FR-24`). | `"tests/generated/test_race_ws_001.py"` |

---

#### 15. ScanReport (`writeskew.core.models.ScanReport`)
The top-level summary deliverable representing the entire execution session (`FR-22`, `FR-23`).

| Field Name | Data Type | Meaning, Purpose & Validation Constraints | Concrete Production Example |
|---|---|---|---|
| `contract_version`| `str` | Version of the core data contracts schema. | `"0.1"` |
| `tool_version` | `str` | Release version of the writeskew CLI. | `"0.1.0"` |
| `app` | `AppInfo` | Metadata regarding the target application name and technology stack. | `AppInfo(name="bookshop", stack="FastAPI, SQLAlchemy 2, PostgreSQL 16")` |
| `started_at` | `datetime` | UTC timestamp recording scan commencement. | `datetime(2026, 11, 28, 12, 0, 0, tzinfo=timezone.utc)` |
| `duration_s` | `float` | Total elapsed scan duration in seconds. Must satisfy 2-minute scan budget (`FR-25`). | `42.6` |
| `routes_total` | `int` | Total count of HTTP endpoints discovered in OpenAPI documentation. | `12` |
| `routes_changing_data`| `int` | Count of discovered endpoints performing data mutations. | `5` |
| `targets` | `int` | Total count of unprotected check-then-write targets identified. | `3` |
| `findings` | `list[Finding]` | List of all evidenced `Finding` objects identified during the scan. | `[Finding(id="WS-001", ...), Finding(id="WS-002", ...)]` |
| `passed` | `list[str]` | List of route keys verified clean with no concurrency anomalies detected. | `["POST /reviews", "PUT /profile"]` |
| `nondeterministic`| `list[str]` | Routes excluded due to erratic baseline behavior violating determinism (`FR-14`). | `["POST /lottery"]` |
| `skipped` | `dict[str, str]` | Mapping of route keys to diagnostic skip reasons (e.g. unresolvable 422 errors). | `{"POST /admin/reset": "requires superadmin JWT"}` |
| `exit_code` *(property)* | `int` | Exit code: `1` if any finding has `level == EvidenceLevel.REPRODUCED`, else `0`. | `1` |

---

#### 16. Catalog & TableCatalog (`writeskew.discovery.catalog.Catalog`)
Represents the introspected PostgreSQL database schema used by Lane A discovery (`FR-2`).

| Field / Property | Data Type | Meaning, Purpose & Validation Constraints | Concrete Production Example |
|---|---|---|---|
| `Catalog.tables` | `dict[str, TableCatalog]` | Dictionary mapping table names to their detailed relational schemas. | `{"books": TableCatalog(...), "orders": TableCatalog(...)}` |
| `TableCatalog.name` | `str` | Name of the database table. | `"books"` |
| `TableCatalog.columns` | `dict[str, str]` | Mapping of column names to PostgreSQL data types. | `{"id": "integer", "stock": "integer", "title": "varchar"}` |
| `TableCatalog.primary_key`| `list[str]` | Ordered list of column names comprising the primary key. | `["id"]` |
| `TableCatalog.foreign_keys`| `list[dict[str, Any]]` | Outbound foreign key constraints linking to parent tables. | `[{"constrained_columns": ["book_id"], "referred_table": "books", "referred_columns": ["id"]}]` |
| `TableCatalog.unique_indexes`| `list[list[str]]` | Unique indices and constraints protecting against duplicate values. | `[["email"], ["sku"]]` |
| `TableCatalog.check_constraints`| `list[dict[str, Any]]` | In-database check constraint expressions protecting values. | `[{"name": "books_stock_check", "sqltext": "stock >= 0"}]` |

---

### 5.2.5 Data Dictionary Verification & DFD Balancing Checklist

To satisfy the task verification criteria for `S4-A-05`, five data flows were randomly sampled from the Level 1 DFD (Figure 5.2 in [`05a-dfd.md`](05a-dfd.md)) and cross-referenced against the dictionary entries above:

1. **Flow 1: `list[Target] & boundary_plan`**
   - *Presence in Dictionary:* Documented in Table 5.4, Row 1.
   - *Source:* Process 1.0 (Discover Race Targets).
   - *Destination:* Process 2.0 (Sandbox & Boundary Seeding).
   - *Contract Model:* Defined in Section 5.2.4 (Model 5: `Target` and Model 6: `Boundary`).
   - *Verification Status:* **Verified Complete.**
2. **Flow 2: `Run pair (serial & burst)`**
   - *Presence in Dictionary:* Documented in Table 5.4, Row 3.
   - *Source:* Process 3.0 (Execute Concurrency Tests).
   - *Destination:* Process 4.0 (Oracle & Evidence Engine).
   - *Contract Model:* Defined in Section 5.2.4 (Model 10: `Run`).
   - *Verification Status:* **Verified Complete.**
3. **Flow 3: `worst-burst SqlEvents`**
   - *Presence in Dictionary:* Documented in Table 5.4, Row 8.
   - *Source:* Store D1 (SQL Trace Store).
   - *Destination:* Process 4.0 (Oracle & Evidence Engine).
   - *Contract Model:* Defined in Section 5.2.4 (Model 3: `SqlEvent`).
   - *Verification Status:* **Verified Complete.**
4. **Flow 4: `snapshot()`**
   - *Presence in Dictionary:* Documented in Table 5.4, Row 9.
   - *Source:* Process 2.0 (Sandbox & Boundary Seeding).
   - *Destination:* Store D2 (Database Snapshot Store).
   - *Contract Model:* PostgreSQL DDL command (`CREATE TABLE ws_snap_*`).
   - *Verification Status:* **Verified Complete.**
5. **Flow 5: `Report HTML, Terminal, Pytest`**
   - *Presence in Dictionary:* Documented in Table 5.4, Row 14.
   - *Source:* Process 5.0 (Output, Reporting & Test Generation).
   - *Destination:* Developer / QA Engineer.
   - *Contract Model:* Output artifacts rendered from `ScanReport` (Section 5.2.4, Model 15).
   - *Verification Status:* **Verified Complete.**

All data stores, boundary flows, internal seam flows, and Pydantic domain models in writeskew v0.1 are formally accounted for and aligned with system implementation contracts.
