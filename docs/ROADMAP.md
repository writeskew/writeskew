# Roadmap

v0.1 is the starter. This page shows where writeskew goes after it. Dates after 6 December are intentions, not commitments. The team reviews this page at the end of v0.1.

## v0.1 — race bugs, proven (demo 6 December 2026)

FastAPI + SQLAlchemy + PostgreSQL. Four bug classes, one oracle (serial equivalence), CLI, HTML/JSON report, generated pytest tests, `verify`, MCP server. Plan: [scrum/sprints.md](../scrum/sprints.md).

## v0.2 — tests that fail the same way every time

- **Deterministic replay.** Record the interleaving that broke the data and replay it in the generated test, so it fails every time, not 9 of 10. Possibly with interleave (MIT); talk to its author first.
- The P1 items that did not fit v0.1: risk ranking (FR-5), `--changed` (FR-6), rules oracle (FR-17), shrinking (FR-19) if missed, GitHub Action (FR-27), `--assist` (FR-29).
- SARIF output (FR-28).

## v0.3 — a second stack

Django ORM or Express + Prisma (open question in the PRD). Let users vote after launch.

## Module 2 — capacity: "how much server do I need for N users?"

The goal: answer the sizing question **on the developer's own machine**, with the same sandbox, instead of renting machines to run k6 or Locust.

1. **Traffic model.** "N users" means nothing without one: requests per user, think time, endpoint mix. Sources, in order: production logs if they exist, OpenAPI with sensible defaults, or an optional LLM proposal (the Rehearsal "scouts" idea from spec v0.2/v0.3).
2. **Measure the curve, don't generate the full load.** Run the app under fixed Docker CPU and memory limits (for example 0.5, 1 and 2 CPUs). Measure the cost of each request type and the throughput at each point.
3. **Model and predict.** Fit a scalability model (for example the Universal Scalability Law) to the points. Calibrate with a CPU benchmark of the host. Report a **range with the assumptions stated**, and name the first bottleneck (CPU, database connections, locks, external APIs). Never report one exact number.
4. **Check correctness under load too.** The oracle runs during the capacity test, so "fast but wrong" is caught. No other load tool does this.
5. **Prove it: CapacityBench.** Predict, then measure on real cloud VMs once, and publish the error. Without this, the claim is a liability.
6. **Work with k6, don't replace it.** Export the traffic model as a k6 script for a final check at real scale.

### Remote mode (test a server that already runs the app)

Only for servers the user owns, and only with all of these:

- **Ownership proof** before any traffic: a token served at `/.well-known/writeskew-<id>.txt` or a DNS TXT record.
- **Hard rate limits** and a stop button. The default ceiling is low.
- **No race bursts** against a remote server, because they write data on purpose. Remote mode measures capacity only.
- Clear logs of every request sent.

The Docker-only sandbox remains the default and the only mode for race bursts.

## v1.0 — the full suite

One engine, three faces:

- **CLI**: `writeskew scan`, `writeskew capacity`, `writeskew verify`.
- **MCP server**: the same calls for AI coding agents.
- **Claude Code skill**: instructions that tell an agent when to run which command and how to read a finding.

Plus a GitHub Action, the k6 export, and published RaceBench and CapacityBench results.
