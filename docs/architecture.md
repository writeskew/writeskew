# Architecture

How the code is split, who owns each part, and what crosses the seams. The contracts are in [`src/writeskew/core/models.py`](../src/writeskew/core/models.py) and [`interfaces.py`](../src/writeskew/core/interfaces.py). This page explains them.

## Processes and containers

```
 your machine                                   writeskew sandbox (Docker, internal network, no internet)
 ┌──────────────────────────┐                   ┌─────────────────────────────────────────────────────────┐
 │ writeskew CLI / MCP      │  docker compose   │  api  (the user's app, ≥ 4 workers)                     │
 │  cli.py         (D)      │ ───────────────►  │    + writeskew/agent hook (A): SQL + call site → trace  │
 │  discovery/     (A)      │                   │  db   (PostgreSQL; snapshot/restore)               (B)  │
 │  sandbox/       (B)      │                   │  stubs (payments, email, SMS; record calls)        (B)  │
 │  execution/     (C) ─────┼── bursts run from │  driver (burst engine runs here, next to the app)  (C)  │
 │  oracle/        (C)      │   inside ───────► │                                                         │
 │  output/        (D + E)  │ ◄── trace files ──│  /writeskew/trace/*.jsonl   (shared volume)             │
 └──────────────────────────┘                   └─────────────────────────────────────────────────────────┘
```

- **The app is never changed on disk.** writeskew layers its own Compose override on top of the app's `docker-compose.yml`, mounts the hook read-only, and adds it to the app's Python path (`sitecustomize`).
- **Bursts run from a driver container inside the sandbox network.** No host ports are published, and the timing does not depend on Docker Desktop's port forwarding.
- **The database is reachable only inside the sandbox.** `sandbox/guard.py` refuses any DSN that resolves outside it (FR-7). There is no override flag.

## Pipeline and seams

| Step | Module | Lane | Input → Output (models) | FR |
|---|---|---|---|---|
| Start | `sandbox/compose.py` | B | app dir + Config → running `Sandbox` | 7, 8 |
| Map routes | `discovery/openapi.py` | A | OpenAPI JSON → `list[Route]` | 1 |
| Read models | `discovery/models.py` | A | app's SQLAlchemy metadata → tables, constraints | 2 |
| Dry run | `discovery/dryrun.py` | A | `Route` → `RequestTrace` (from the hook's `SqlEvent` lines) | 3 |
| Targets | `discovery/targets.py` | A | `RequestTrace` + constraints → `list[Target]` | 4, 5 |
| Boundary | `sandbox/seed.py` | B | `Target` + trace + DB values → `SeedPlan`, applied | 10 |
| Identities | `sandbox/identity.py` | B | n, `IdentityMode` → per-copy headers | 11 |
| Snapshot | `sandbox/snapshot.py` | B | → `snapshot()`, `restore()` | 9 |
| One at a time | `execution/serial.py` | C | `list[HttpRequest]` → `Run` | 12, 14 |
| Burst | `execution/burst.py` | C | `list[HttpRequest]` → `Run` | 13, 15 |
| Normalize | `oracle/normalize.py` | C | DB + statuses + stub calls → `NormalizedState` | 16 |
| Compare | `oracle/compare.py` | C | two `NormalizedState` → `list[Difference]` | 16 |
| Evidence | `oracle/evidence.py` | C | runs → `Rate`, `EvidenceLevel`, smallest N | 18, 19 |
| Timeline | `oracle/timeline.py` | C | burst trace → `list[TimelineEvent]` | 21 |
| Explain | `output/explain/` | D + E | `Finding` → plain-language text | 21 |
| Report | `output/terminal.py`, `json_report.py`, `html_report.py` | D (+ E templates) | `ScanReport` → text, JSON, HTML | 22, 23 |
| Tests | `output/testgen.py`, `testing.py` | D | `Finding` + `Target` → pytest file | 24 |
| Verify | `cli.py verify` | C | finding → 50 bursts → `FIX_VERIFIED` or rate | 25 |
| Agents | `mcp/server.py`, `skills/writeskew/` | D | MCP tools over the same calls | 26 |

## Why the seams sit here

- **Discovery vs sandbox.** Discovery decides *what* to race; the sandbox decides *how the data looks*. Boundary seeding needs both, so the `Discovery.boundary_plan()` contract carries what A knows (checked columns, the UPDATE parameter) to B, which reads current values and applies them.
- **Execution vs oracle.** The burst engine knows nothing about correctness. The oracle knows nothing about sockets. Both are lane C, but separate modules, so the capacity module can reuse the engine later (see [ROADMAP.md](ROADMAP.md)).
- **Output vs experience.** D owns the code that renders. E owns the templates, design tokens and the wording. Templates receive a `ScanReport` and nothing else, so E can design against `tests/fixtures/scan_report_bookshop.json` from day 1.

## Things the spike already taught us

1. Bursts at N = 2 to 5 find the race far more reliably than N = 20 on small machines (ADR-0003).
2. One worker does not hide a race in a sync handler (thread pool). FR-8 must measure real concurrency, not count processes (task S3-B-03).
3. The stock column hides the oversell (`stock = 0` either way). Only `orders.count` shows it. Keep the oracle generic: compare every table's counts and sums.
4. ORM flushes put the UPDATE's call site at `commit()`. Attribution needs attribute-set events (task S3-A-03).
