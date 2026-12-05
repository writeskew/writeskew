<h1>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="design/brand/lockup-dark.svg">
    <img src="design/brand/lockup.svg" alt="writeskew" height="48">
  </picture>
</h1>

**Your tests send one request at a time. writeskew sends them together and shows what breaks.**

writeskew finds data-corruption bugs that appear only when requests arrive at the same moment (`limit_overrun`, `duplicate_creation`, `lost_update`, and `retry_duplication`). It proves each one against real PostgreSQL, points to the read and write lines of code, and generates a failing pytest regression test with no user-written scenarios.

> **Release: `v0.1.0`** is live on [PyPI](https://pypi.org/project/writeskew/) ([release notes](https://github.com/writeskew/writeskew/releases/tag/v0.1.0)) — install with `pipx install writeskew`.

<a href="design/demo/readme.mp4"><img src="design/demo/readme.gif" width="720" alt="A 30-second recording. writeskew scans the bookshop app: with 1 copy in stock, 20 requests at once made 12 orders. The report's timeline shows two buyers read stock = 1 before either one saved, at app/checkout.py line 23. The fix locks the row in one line, and writeskew verify reports Fix verified, 0 of 50 bursts."></a>

<sub>A real scan and verify on the bookshop app in our benchmark, 30 November 2026. The waits are sped up and say so. The count at once changes from run to run. [MP4, 1080p](design/demo/readme.mp4) · [how it was made](design/demo/record/README.md)</sub>

## Install

**Prerequisites:** Docker with Compose v2, Python 3.11+ (with [`pipx`](https://pipx.pypa.io/) or [`uv`](https://docs.astral.sh/uv/getting-started/installation/)), and Git (macOS, Linux, or Windows WSL2). v0.1 targets **FastAPI + SQLAlchemy 2 (sync or async) + PostgreSQL 14+**.

```bash
pipx install writeskew
writeskew --version
```

Or run from source against the built-in RaceBench apps:

```bash
git clone https://github.com/writeskew/writeskew
cd writeskew
uv sync
uv run writeskew doctor racebench/apps/bookshop/planted
uv run writeskew scan racebench/apps/bookshop/planted
```

To scan your own Docker Compose app, run `writeskew init /path/to/app` then `writeskew scan /path/to/app` (or pass `--changed` in CI). See [`docs/getting-started.md`](docs/getting-started.md) for the full walkthrough.

## Real terminal output

Recorded on 23 November 2026 against `racebench/apps/bookshop/planted` (`15s` scan time, exit code `1`; long SQL lines shortened with `...`):

```text
$ uv run writeskew scan racebench/apps/bookshop/planted
writeskew 0.0.1.dev0   planted   FastAPI, SQLAlchemy 2, PostgreSQL
Mapped 6 routes. 4 change data. 3 read, then write, the same table.

FAIL WS-001 POST /checkout         limit overrun   Reproduced 2 of 2 bursts
     books.stock = 1, 20 requests at once.
     One at a time: 1 row in orders. At once: 2 rows.
     read   app/checkout.py:23   SELECT books.id AS books_id, ... FROM books WHERE books.id = ...
     write  app/checkout.py:29   UPDATE books SET stock=%(stock)s::INTEGER WHERE books.id = ...

FAIL WS-002 POST /signup           duplicate creation   Reproduced 2 of 2 bursts
     20 requests at once.
     One at a time: 51 rows in users. At once: 53 rows.
     read   app/signup.py:21   SELECT id FROM users WHERE email = %(email)s
     write  app/signup.py:25   INSERT INTO users (name, email) VALUES (%(name)s, %(email)s) ...

FAIL WS-003 POST /wallet/deposit   lost update   Reproduced 2 of 2 bursts
     20 requests at once.
     One at a time: wallets.balance.sum = 5020. At once: 5002.
     read   app/wallet.py:22   SELECT balance FROM wallets WHERE user_id = %(uid)s
     write  app/wallet.py:27   UPDATE wallets SET balance = %(bal)s WHERE user_id = %(uid)s

0 routes passed. Exit code 1.
```

On the fixed clean twin (`racebench/apps/bookshop/clean`), the same command reports `0` findings and exits `0`. Inspect findings or prove a fix with `writeskew show WS-001`, `writeskew report --open`, and `writeskew verify WS-001` (`0 of 50 bursts`).

## How it works

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="design/readme/how-it-works-dark.svg">
  <img src="design/readme/how-it-works.svg" alt="With 1 copy in stock, 20 buyers send the same order. Sent one at a time, 1 order is made and 19 buyers are told it is sold out. Sent all at once, 14 orders are made for the 1 copy. The results differ, so writeskew reports a bug." width="720">
</picture>

1. **Map the app.** Read OpenAPI and PostgreSQL catalog metadata; run each data-changing route once while recording SQL events and source call sites.
2. **Pick targets.** Select routes that read and later write the same table without a row lock, conditional update, unique constraint, or `SERIALIZABLE` isolation.
3. **Put data at its limit.** Seed boundary state (stock `1`, unused coupon, balance equal to one withdrawal).
4. **One at a time, then all at once.** Run `N` sequential requests, restore the database snapshot, then release `N` concurrent requests in a synchronized burst.
5. **Compare.** Check whether the concurrent database state and responses match any valid sequential order (*serial equivalence*).
6. **Prove, point, keep.** Repeat the burst to measure the rate, attribute the read/write lines, and write a failing pytest regression test.

See [`docs/how-it-works.md`](docs/how-it-works.md), [`docs/reading-a-finding.md`](docs/reading-a-finding.md), and [`docs/limitations.md`](docs/limitations.md) (what v0.1 cannot see yet).

## Measured results (held-out)

Measured by `racebench/measure.py` on the private 4-app held-out benchmark (`16` scans: `3` planted + `1` clean per app, `530.9s` total) at frozen commit [`ef3eb79`](https://github.com/writeskew/writeskew/commit/ef3eb7912b2d58660b7b81418ab7a9f25526ee0a). Full report: [`racebench/results/2026-11-30-heldout.md`](racebench/results/2026-11-30-heldout.md).

| Metric | Target at demo | Measured |
|---|---|---|
| Recall per class | `>= 80%` per class | **75.0% overall (6/8)**: `lost_update` **100.0%** (2/2), `retry_duplication` **100.0%** (2/2), `limit_overrun` **50.0%** (1/2), `duplicate_creation` **50.0%** (1/2) |
| False alarms | `0` | **0** across 4 clean twins |
| Attribution | `>= 90%` | **100.0% (6/6)** reproduced findings (read and write lines) |
| Stability | `>= 95%` | **100.0% (8/8)** across 3 repeat scans |
| Time per scan | `< 2 min` | **33.2s** mean (**33.2s** median) |
| Agent loop | Autonomous fix & verify | **3/3 bookshop bugs** reproduced, fixed, and `fix_verified` (`0 of 50 bursts`) in **104.27s** with **0** human interventions ([`docs/agents.md`](docs/agents.md)) |

`limit_overrun` and `duplicate_creation` each missed the `80%` target on the frozen held-out run; fixes are deferred to `v0.2` and will be measured on a fresh held-out batch.

## For AI agents

`writeskew mcp` exposes a stdio MCP server with four tools (`writeskew_scan`, `writeskew_list_findings`, `writeskew_get_finding`, `writeskew_verify`) so a coding agent can scan changed routes, apply fixes, and prove them against real PostgreSQL.

- **Claude Code:** `claude mcp add writeskew -- writeskew mcp` (and install [`skills/writeskew/SKILL.md`](skills/writeskew/SKILL.md))
- **Cursor:** add `{"mcpServers": {"writeskew": {"command": "writeskew", "args": ["mcp"]}}}` to `.cursor/mcp.json`

In the recorded 24 November 2026 session on `racebench/apps/bookshop/planted`, Claude Code reproduced all `3` planted bugs, fixed each one, and reached `fix_verified` (`0 of 50 bursts`) in `104.27s` with `0` human interventions. See [`docs/agents.md`](docs/agents.md).

## Safety

- **Isolated sandbox network:** Apps run in Docker Compose on an internal network with no host ports and no internet egress (`writeskew doctor` verifies egress is blocked using a control container).
- **Database DSN guard:** writeskew refuses any database address that resolves outside the sandbox, with no override flag.
- **Synthetic data, no AI calls:** All seed data is generated and no LLM, account, or telemetry is used.

> **Never point writeskew at a server you do not own.** Scan only **local copies** of code you have the right to run. See [`docs/safety.md`](docs/safety.md) and [`SECURITY.md`](SECURITY.md).

## Roadmap

- **v0.1 (demo 6 December 2026):** FastAPI + SQLAlchemy 2 (sync/async) + PostgreSQL 14+, 4 bug classes, CLI (`init`, `doctor`, `scan`, `show`, `report`, `verify`, `mcp`), HTML/JSON reports, generated pytest tests, `--changed`, and GitHub Action. See [`docs/compatibility.md`](docs/compatibility.md).
- **v0.2:** Deterministic interleaving replay, fixes for the two held-out misses, raw DBAPI hooks, background-worker tracing, and SARIF output.
- **v0.3 & Module 2:** Second web stack (Django ORM or Express + Prisma) and local capacity sizing calibrated on CapacityBench. See [`docs/ROADMAP.md`](docs/ROADMAP.md).

## Team

| Member | GitHub | Roles | Lanes |
|---|---|---|---|
| **Shaik Mohammed Mustaqeem Rafi** | [`@Mustaqeem-Rafi`](https://github.com/Mustaqeem-Rafi) | Product Owner, Maintainer | C Execution and oracle, D Output and agents |
| **Tejas** | [`@theo-73`](https://github.com/theo-73) | Maintainer | A Discovery |
| **Pawan** | [`@Pawanrudupa`](https://github.com/Pawanrudupa) | Maintainer, Held-Out Author | B Sandbox, CI and RaceBench |
| **Javeria Taj** | [`@Javeria-taj`](https://github.com/Javeria-taj) | Lead Designer, Maintainer | E Experience |

## Tools

- **Jira (planning):** [Writeskew `SKEW` board](https://smrafi405.atlassian.net/jira/software/projects/SKEW/boards/1) — sprint board, timeline (Gantt), and burndown charts ([`scrum/jira-setup.md`](scrum/jira-setup.md)).
- **GitHub (code, issues, review):** [`github.com/writeskew/writeskew`](https://github.com/writeskew/writeskew) — YAML task specs in [`scrum/sprints/`](scrum/sprints/) synced via `scripts/scrum.py`, branch-per-task PRs with `Closes #<issue>` and `SKEW-<n>`, and cross-lane peer review ([`scrum/team.yaml`](scrum/team.yaml)).
- **CI, Release & Pages (GitHub Actions):** [`.github/workflows/ci.yml`](.github/workflows/ci.yml) (`make check`, `mkdocs build --strict`, clean install, Docker e2e), [`.github/workflows/release.yml`](.github/workflows/release.yml) (PyPI Trusted Publishing via OIDC + Sigstore build provenance), and [`.github/workflows/pages.yml`](.github/workflows/pages.yml) (landing page deployment).
- **Course deliverables (CCA):** [`course/README.md`](course/README.md), [`course/report/writeskew-cca-report.pdf`](course/report/writeskew-cca-report.pdf), and [`course/presentation/writeskew-cca.pdf`](course/presentation/writeskew-cca.pdf).

## Contributing

| Path | What |
|---|---|
| `src/writeskew/` | Core engine, discovery, sandbox, oracle, output, and MCP server |
| `racebench/` | Public benchmark apps (planted + clean twins) and held-out result reports |
| `docs/` | [Getting started](docs/getting-started.md), [architecture](docs/architecture.md), [compatibility](docs/compatibility.md), [limitations](docs/limitations.md), [ADRs](docs/adr/) |
| `skills/` | Claude Code / agent skill for running `writeskew` MCP tools |
| `design/`, `site/` | Brand tokens, README assets, report templates, and landing page |
| `scrum/` | Team plan, sprint definitions, and release checklist |
| `AGENTS.md` | Instructions for AI coding agents working in this repository |

We work in public. Read [`CONTRIBUTING.md`](CONTRIBUTING.md) and [`scrum/README.md`](scrum/README.md). Do not report security issues in public issues: see [`SECURITY.md`](SECURITY.md). Licensed under [`Apache-2.0`](LICENSE).
