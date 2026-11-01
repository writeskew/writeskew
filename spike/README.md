# writeskew — week 1 spike

Week 1 gate (PRD v0.1): *a hand-written burst reproduces the planted oversell in at least 8 of 10 bursts, with 4 server workers. `writeskew doctor` proves egress is blocked.*

This folder is the first code in the repo. It is throwaway-quality on purpose: it proves the timing before the real CLI exists. The real code ports it into `src/writeskew/` (task S1-C-01). Do not import from `spike/`.

```
racebench/apps/bookshop/planted/   FastAPI + SQLAlchemy 2 + PostgreSQL bookshop. POST /checkout has a check-then-write oversell.
racebench/apps/bookshop/clean/     The clean twin. One line differs: the read takes a row lock (SELECT ... FOR UPDATE).
spike/compose.writeskew.yml   The sandbox override: internal network, no host ports, no privileges, 4 workers.
spike/gate.py                 The hand-written burst and the gate (stdlib + psycopg only).
spike/egress_probe.py         The egress probe that the doctor runs inside the sandbox.
spike/ws                      Runner: up, gate, doctor, down.
spike/results/                Raw JSON from the runs below.
spike/parse_pg_log.py         Reads the PostgreSQL statement log; shows when each burst's reads and first commit ran.
```

## Run it (Docker)

```bash
spike/ws up     racebench/apps/bookshop/planted
spike/ws doctor racebench/apps/bookshop/planted          # egress + worker count
spike/ws gate   racebench/apps/bookshop/planted --n 2     # the gate
spike/ws gate   racebench/apps/bookshop/planted           # N = 20, the PRD default
spike/ws down   racebench/apps/bookshop/planted

spike/ws up     racebench/apps/bookshop/clean
spike/ws gate   racebench/apps/bookshop/clean --n 2 --expect clean
spike/ws down   racebench/apps/bookshop/clean
```

Useful flags for `gate`: `--n`, `--bursts`, `--identity same-user|many-users`, `--warmup`, `--settle-ms`, `--json out.json`. The exit code is 0 when the gate passes.

## Run it (no Docker)

Needs a local PostgreSQL 14+ with a `bookshop` role and database.

```bash
cd racebench/apps/bookshop/planted
export DATABASE_URL=postgresql+psycopg://bookshop:bookshop@127.0.0.1:5432/bookshop
python -m app.init_db
uvicorn app.main:app --port 8000 --workers 4 &
cd ../../../.. && python spike/gate.py --n 2
```

## How the burst works

1. One at a time: reset the boundary state (`books[7].stock = 1`, no orders). Send N copies in sequence. Do this two times. If the two results differ, stop: the route is nondeterministic (FR-14).
2. All at once: reset again. Open N TCP connections. On each, send the full request except its last byte. Wait 100 ms. Then send the N last bytes in one tight loop (release spread is about 100–300 µs).
3. Compare: order count, sums of numeric columns, and the set of response codes. Any difference from step 1 is a violation (FR-16).

The burst uses raw sockets. An HTTP client library would hide the byte that we hold back.

## Results (22 Oct 2026)

Measured in a 2 vCPU Linux sandbox: PostgreSQL 16, READ COMMITTED, `uvicorn --workers 4`, Python 3.13. The Docker path is not measured yet (see "Not done yet").

| App | Workers | N | Warm-up | Violations | Runs that pass (≥ 8/10) |
|---|---|---|---|---|---|
| planted | 4 | 2 | off | **50 / 50** | 5 of 5 |
| planted | 4 | 2 | on | 30 / 30 | 3 of 3 |
| planted | 4 | 5 | off / on | 26 / 30 · 29 / 30 | 2 of 3 · 3 of 3 |
| planted | 4 | 10 | off / on | 20 / 30 · 22 / 30 | 1 of 3 · 2 of 3 |
| planted | 4 | 20 | off | 61 / 80 | 4 of 8 |
| planted | 4 | 20 | on | 32 / 40 | 2 of 4 |
| planted, same-user | 4 | 20 | off | 24 / 30 | 2 of 3 |
| planted | **1** | 2 / 20 | off | 28 / 30 · 29 / 30 | 3 of 3 · 3 of 3 |
| clean | 4 | 2, 5, 20 (both identities) | off / on | **0 / 50** | — |

Worst burst seen: 15 orders from 1 copy in stock. The one-at-a-time baseline was stable in every run (1 order, codes {201, 409}).

**Gate status: the burst half passes at N = 2 (50 of 50, and 0 of 50 false alarms on the clean twin). The doctor half is written but not run (no Docker images here).**

## Findings

**1. A bigger burst finds the race less often on 2 vCPUs.** The release spread is under 0.3 ms. But the SQL log shows that the server starts the 20 requests over 30–100 ms, because 20 requests compete for 2 CPUs before their first query. The race window (read to commit) is only about 3 ms. In a miss, one request reads, writes and commits before any other request reads. With N = 2, both requests start inside the window every time.

Data for the open question on burst defaults: detect with small bursts (N = 2 to 5, many attempts), then run one N = 20 burst to show the impact ("6 orders from 1 book"). This also matches the shrink step (FR-19). Measure again on a laptop with more cores before you decide; GitHub-hosted runners have 2 to 4 vCPUs, so the 2 vCPU case is real for CI.

**2. One worker does not hide this race.** FastAPI runs a sync `def` handler in a thread pool (40 threads), so one worker still runs requests at the same time (28/30 and 29/30). FR-8 as written ("warn when the app server handles one request at a time") is still right, but counting workers is the wrong test. The real one-at-a-time case is an `async def` handler that calls a blocking driver: it blocks the event loop. Proposal for FR-8: measure effective concurrency (two overlapping slow requests) instead of counting processes. Not tested yet.

**3. The stock column hides the bug.** Every burst ends with `books.stock.sum` unchanged (17), because each racer writes `stock = 1 - 1 = 0`. Only `orders.count` shows the oversell. A rule like "stock never below zero" would not catch this shape. The serial-equivalence oracle does.

**4. Warm-up helps a little at N = 5, not at N = 20.** Keep it as an option, not a default.

**5. A cold app hides the race: open the database connections first (1 Nov 2026, Docker).** Each uvicorn worker has its own SQLAlchemy pool, and the pool starts empty. A request that has to open a new PostgreSQL connection (TCP, backend start, SCRAM auth, pre-ping) reaches its read a few ms late. That is longer than the read-to-commit window, so the other request commits first and the burst misses. In CI the N = 2 gate found the race in about 72% of bursts (57 of 80 over 8 runs), and burst 1 missed in 7 of those 8 runs, so the ≥ 8 of 10 gate passed only 3 times. Measured on a laptop:

| Run on a fresh app | Found | New app→database connections during the run |
|---|---|---|
| N = 2 gate, cold | 7 / 10 | 4 |
| same gate after one `--n 20 --bursts 3` run | 10 / 10 | 0 |
| N = 2, after the N = 20 warm-up, 3 fresh starts | 60 / 60 | — |

`--warmup` (Finding 4) cannot fix this: it sends `GET /health`, which never touches the database. CI now runs a throwaway `--n 20 --bursts 3 --need 0` gate before each measured gate. The real burst engine should do the same through the route under test (task S1-C-01).

## Not done yet (week 1)

- Run `spike/ws up / doctor / gate` in Docker on a real machine. Docker Hub is blocked in the sandbox where this was written, so the images were never built. `docker compose config` on the merged files is checked: every service is on the internal network only, and no ports are published.
- The doctor's egress check uses a negative control: the same image on Docker's default bridge must get out. If the control also fails, the doctor reports "not proven", not "pass".
- Reset is SQL (`TRUNCATE` + `UPDATE`), not snapshot/restore (FR-9, week 2).
- License decided: Apache-2.0 (docs/adr/0001-license-apache-2.md).
