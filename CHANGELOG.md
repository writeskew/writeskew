# Changelog

All notable changes are listed here. Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Versions: [SemVer](https://semver.org/).

Add one line under **Unreleased** in every PR that changes behaviour. Start the line with the task ID.

## Unreleased

### Added
- S1-B-04: Boundary seeding (FR-10, limit overrun) and identity generation for same-user and many-users modes (FR-11) (src/writeskew/sandbox/).
- S1-A-03: Dry run execution for data-changing routes with FK heuristic and trace capture (src/writeskew/discovery/dryrun.py).
- S1-E-02: static HTML report mock on the bookshop fixture, one file with no network requests: summary, findings list, the case-file finding (where the bug is, evidence rail, timeline placeholder, why, how to fix, the test), passed and nondeterministic routes; `check.py` proves every value shown comes from the fixture (`design/report-mock/`).
- S1-E-03: plain-language explanations for the four bug classes (FR-21): writing rules, four templates with fixes and a one-line SQLAlchemy example each, and `render()` / `explanation()` that fill them from a `Finding` (`src/writeskew/output/explain/`).
- S1-B-02: Database snapshot and restore before every run using atomic in-database table copy with sequence preservation and FK topological sorting (src/writeskew/sandbox/snapshot.py).
- S1-B-01: DockerSandbox runtime managing isolated Compose override lifecycle, driver container execution, and non-published database networking (src/writeskew/sandbox/).
- S1-B-03: SQL hook mount, shared trace directory between app and driver, and database guard refusing outside hosts (src/writeskew/sandbox/).
- S1-A-02: In-app SQL hook capturing statements, request IDs, call sites, and transactions (src/writeskew/agent/).
- S1-A-01: OpenAPI 3.x route mapping in `writeskew.discovery` (`routes_from_openapi()`, `fetch_openapi()`, local `$ref` resolution, and authentication requirement detection).
- S0-A-01: Spike burst benchmark measurements and machine profile for Tejas's machine (`spike/results/tejas/`).
- S0: repository scaffold, contracts v0.1 (`core/models.py`, `core/interfaces.py`), fixtures from the real bookshop app, CLI stubs, CI.
- Week 1 spike: hand-written burst reproduces the planted oversell in 50 of 50 bursts at N = 2, and 0 of 50 on the clean twin (`spike/`).
- S3-E-03 (part, done early): the writeskew mark, primary and statement lockups, favicons, GitHub avatar, social preview, OG image and CLI banner art (`design/brand/`, `site/`); brand rules in `design/brand.md`.
- S1-C-01: burst engine in `writeskew.execution` (`burst()`: pre-opened connections, last-byte release, clear connect and timeout errors) and `warm_up()`, which opens the app's database connections before measured bursts.
- S1-C-02: one-at-a-time runs (`writeskew.execution.serial()`) and generic normalization (`writeskew.oracle.normalize()`: a count per table and sums of numeric non-key, non-generated columns from the PostgreSQL catalog, plus `response.codes`; same state in any row order gives the same metrics).
- S1-C-03: serial-equivalence `compare()` and the evidence loop in `writeskew.oracle` (`run_target()`: route warm-up, one-at-a-time baseline, bursts until the 2nd violation; `level()`: Reproduced from 2 violations). Burst defaults decided in ADR-0003 (Accepted): `[scan] burst_size` 20 → 2, `bursts = 10`, new `impact_size = 20` (contract change).
- S1-D-01: `writeskew scan` runs the pipeline end to end (`writeskew.pipeline`: `scan()`, `scan_inside()`), split into a host half (up, hand-off, down) and a hidden `writeskew _inner` half in the driver container; the finding headline (`output/headline.py`); the real `SocketExecutor` and `PostgresOracle`; `normalize()` now connects through the sandbox guard.
- S1-E-01: design tokens for light and dark (`design/tokens.css`, Overprint direction), a WCAG contrast check for every token pair (`design/contrast.py`), and colour, type, font and name rules in `design/brand.md`.

### Fixed
- S1-D-01 (follow-up): `writeskew scan` exits with 2 when it cannot run or finish (a crash in the driver, Docker failing, a broken `writeskew.toml`), never with 1, which means a Reproduced finding; it refuses `[scan] identities = []` before starting Docker; and it writes the hand-off `scan-input.json` as UTF-8 on every host.
- S1-B-02 (follow-up): snapshot and restore over a guarded database connection (`snapshot_over_connection()`, `restore_over_connection()`), and `DriverSandbox` for the driver container, which reads the host's hand-off file `.writeskew/sandbox.json` (`write_handoff()`); a restore from the driver takes about 2 ms on the bookshop.
- S1-B-02: Fix table discovery to discover partitioned parent tables only and map partition FK edges, preventing duplicate row inserts on restore (src/writeskew/sandbox/snapshot.py).
- docs(design): link the problem-statement page from docs/design/
- docs(adr): record ADR-0004 (evidence loop) and ADR-0005 (split scan command)
