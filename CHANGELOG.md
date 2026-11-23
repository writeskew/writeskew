# Changelog

All notable changes are listed here. Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Versions: [SemVer](https://semver.org/).

Add one line under **Unreleased** in every PR that changes behaviour. Start the line with the task ID.

## Unreleased

### Added
- S4-B-04: Clean-machine install check in CI (uv tool install, doctor, scan under 5 min) and trusted publishing release workflow for TestPyPI and PyPI (.github/workflows/release.yml, .github/workflows/ci.yml, scrum/github-setup.md).
- S4-E-02: Docs pages "Getting started" (every command run on a Mac, real output) and "Reading a finding" (an annotated real report; the fixes for each bug class come from the explanation templates) (docs/).
- S4-E-01: Docs site with MkDocs Material, themed from the Overprint tokens (fonts, mark, dark mode); the CLI reference is built from the CLI itself; CI builds it with --strict (mkdocs.yml, docs/).
- S4-B-02: racebench/measure.py — PRD success metrics runner reporting recall per class, clean false alarms, code attribution, stability across repeat scans, and scan runtime (racebench/measure.py, racebench/results/).
- S4-C-01: `writeskew verify WS-001` reruns a finding's target 50 times: exit 0 Fix verified, 1 still Reproduced, 2 could not run. The scan saves what verify needs in `.writeskew/writeskew-verify.json` (src/writeskew/verify.py, src/writeskew/cli.py, src/writeskew/pipeline.py).
- S3-C-90: Shrink each Reproduced finding to the smallest N that still reproduces it (FR-19) (src/writeskew/oracle/evidence.py, src/writeskew/pipeline.py).
- S3-A-04: Fewer false targets — Suspected quality pass: protections for advisory locks, SKIP LOCKED, earlier parent row locks, and disjoint row equality conditions (src/writeskew/discovery/targets.py, tests/discovery/).
- S4-B-01: RaceBench app 3: sync ledger with repository pattern, raw text() SQL, dependency row loading, background-free transfer between two accounts, Stripe and SendGrid retry duplication, clean twin, bugs.yaml, and burst check (racebench/apps/ledger/).
- S3-D-02: HTML report v1 evidence sections, real RaceBench timelines, and published JSON schema (FR-23).
- S3-A-03: Point flushed ORM write sites to attribute mutation lines and add() calls (day 1 of 2) (src/writeskew/agent/hook.py, tests/agent/).
- S3-D-01: Public test helpers (`one_at_a_time`, `burst`, `same_result`) in `writeskew.testing`, the `pytest11` session sandbox plugin (`writeskew.pytest_plugin`), and the pytest regression test generator (`writeskew.output.testgen`) (FR-24).
- S3-B-03: Real concurrency measurement via in-app hook request start/end trace lines, sweep line interval overlap, burst measurement in doctor with candidate route discovery, and workers demotion to informational (src/writeskew/agent/hook.py, src/writeskew/sandbox/doctor.py).
- S3-B-02: RaceBench app 2: async couponshop with coupon limit overrun, payment retry duplication with payment stub, and points lost update in a service module, clean twin, bugs.yaml, and burst check (racebench/apps/couponshop/).
- S3-A-02: Retry targets — idempotency keys and third-party calls: Route.headers and RequestTrace.stub_calls contract addition, Idempotency-Key parameter extraction in OpenAPI, header propagation and stub counting in dry run, and retry duplication target detection with unique constraint / ON CONFLICT protections (src/writeskew/core/models.py, src/writeskew/discovery/, tests/discovery/).
- S3-C-02: `--route` limits scan targets, `--n` and `--bursts` overrides work end to end, detection skips redundant warm-up bursts on the second identity mode, and multi-mode findings record per-mode rates in `Finding.explanation` (src/writeskew/oracle/evidence.py, src/writeskew/pipeline.py, src/writeskew/cli.py).
- S3-A-01: Async engines and async handlers in the SQL hook: support for AsyncEngine, asyncpg positional parameters ($1), greenlet/asyncio call-site tracking, and do_orm_execute contextvar propagation (src/writeskew/agent/hook.py, tests/agent/test_async_hook.py).
- S3-C-01: Normalization adds `stub.<service>.calls` from `sandbox.stub_calls()` to `NormalizedState`, and retry targets send the same `Idempotency-Key` header on every copy (`src/writeskew/oracle/`, `pipeline.py`).
- S3-B-01: In-sandbox third-party HTTPS stubs for Stripe, Razorpay, SendGrid, Twilio with dynamic name-constrained CA, call counting, and restore reset (src/writeskew/sandbox/).
- S2-B-04: e2e CI job runs writeskew scan on the bookshop planted (exit 1, 3 findings) and clean (exit 0); held-out set batch 1 (private): 2 apps, 4 bugs.
- S2-D-01: Single-file HTML report (`output/html_report.py`, `writeskew report [--open]`), `writeskew show <id>` with a two-column `buyer A | buyer B` timeline fitting 100 columns (`output/terminal.py`, `cli.py`), and populated `Finding.explanation` from `output/explain/` templates (`pipeline.py`).
- S2-A-04: Better dry-run inputs supporting examples, enums, formats, constraints, and path parameters (src/writeskew/discovery/inputs.py, tests/discovery/test_inputs.py).
- S2-A-03: Seen values extraction (table.column@pk) for boundary planning, route skip reasons for 4xx/5xx dry-run responses, and boundary_plan integration (src/writeskew/discovery/, src/writeskew/core/models.py, pipeline.py).
- S2-C-03: The timeline — who read what and who wrote what from real SQL trace (FR-21): plain-language TimelineEvents (read, write, commit, response) extracted from the worst burst trace with millisecond offsets from the first event, tagged burst copies `X-Writeskew-Request: b<burst>-c<copy>`, and regenerated bookshop fixtures (src/writeskew/oracle/timeline.py, pipeline.py, tests/fixtures/).
- S2-B-03: Boundary seeding for duplicate creation (`plan_duplicate_creation`) and lost update (`plan_lost_update`), `planner_for()`, atomic `DELETE` support and live starting-value verification (src/writeskew/sandbox/seed.py, tests/sandbox/).
- S2-E-03: the HTML report template `src/writeskew/output/report/templates/report.html.j2`: one file, the only input is a `ScanReport`, and for the bookshop fixture it renders the same page as the design mock. Also covers clean scans, all four bug classes and all three evidence levels.
- S2-B-02: No-config identity detection from OpenAPI securitySchemes (OAuth2 password flow with sign-up route or PBKDF2 hash prefix DB fallback, header API keys via .env.example, and clear errors for unsupported schemes) and ADR-0007 (src/writeskew/sandbox/, docs/adr/0007-identities.md).
- S2-A-02: Target rules for duplicate creation and lost update, 6 protection rules, and multi-route bookshop fixtures (src/writeskew/discovery/targets.py, tests/fixtures/).
- S2-C-02: The identity modes are tried in config order and the first one that gives Reproduced stops the search (no second mode, and the impact burst uses that mode); without one, the mode with the most violations gives a Suspected finding that never fails the build, and 0 violations everywhere stays a pass (pipeline.py).
- S2-E-02: the race timeline in the report mock: one lane per buyer on one time axis, the overlap hatched, the code line on hover, focus or tap, and one ordered list so screen readers get time order. Made from `Finding.timeline` by `design/report-mock/timeline.py`.
- S2-C-01: Nondeterminism guard (FR-14): the one-at-a-time baseline runs twice, and a route whose two runs differ goes in `ScanReport.nondeterministic` with no bursts and no finding; normalization adds `<table>.<column>.dupes` for text columns without a key or unique rule, so two sign-ups with one email show as `users.email.dupes: 0 → 1` (src/writeskew/oracle/, pipeline.py).
- S2-A-01: Read constraints, indexes, keys, and column types from database catalog pg_catalog (src/writeskew/discovery/catalog.py).
- S2-B-01: Bookshop app planted with duplicate creation (POST /signup), lost update (POST /wallet/deposit), and a nondeterministic route (POST /lottery) with clean twin and bugs.yaml (racebench/apps/bookshop/).
- S2-E-01: report visual design: a verdict cell the failure breaks, evidence stamps for Reproduced, Suspected and Fix verified, a difference ledger with plain words for metric names, `file:line` pointers with a copy button and the SQL folded, an A4 print stylesheet, and embedded Atkinson fonts (`design/report-mock/`).
- S1-B-05: writeskew doctor checks for Docker, Compose v2, egress block with control container, and worker processes (src/writeskew/sandbox/doctor.py, cli.py).
- S1-E-04: README how-it-works picture under the tagline: 20 requests one at a time make 1 order, the same 20 at once make 14, and the difference is the bug. Light and dark SVGs with Atkinson Hyperlegible Next as outlines, made from the fixture and `tokens.css` by `gen.py`; `check.py` checks size, colours, text size and the alt text (`design/readme/`).
- S1-D-02: `writeskew scan` prints the PRD's terminal summary (a FAIL block per Reproduced finding with its read and write lines, PASS per passed route, a summary with the exit code; colour only on FAIL and PASS, off with `NO_COLOR` or in a pipe) and keeps the report in `.writeskew/writeskew-findings.json` (`output/terminal.py`, `output/json_report.py`).
- S1-A-04: Find read-then-write targets (FR-4) without row locks or atomic updates, and the SqlDiscovery class (src/writeskew/discovery/targets.py, src/writeskew/discovery/__init__.py).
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
- S3-E-01: writeskew.dev landing page from the S2-E-04 wireframe (`site/index.html`, `site/styles.css`): the two-lane design, a real scan of the planted bookshop in the hero, a copy button on the install commands (`site/copy.js`), the self-hosted Atkinson Hyperlegible subset (`site/fonts/`) and checks for shared tokens and no external requests (`tests/test_site.py`). Lighthouse 99 to 100 on mobile and desktop.
- S3-E-02: the landing page's two figures in `site/sim.js`: drag buyer B in the race window (mouse, touch, keys, `aria-valuetext`), and ten buyers, one book, with the model tuned to our real bursts (27% of buyers get an order) and the 10 real bursts beside it; reduced motion shows the end state with a Play button.

### Fixed
- docs(design): link the problem-statement page from docs/design/
- docs(adr): record ADR-0004 (evidence loop) and ADR-0005 (split scan command)
