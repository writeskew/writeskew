# Spike results: Rafi's machine (1 Nov 2026, task S0-C-01 step 6)

## Machine

| | |
|---|---|
| OS | macOS 27.2 (26B123), arm64 |
| CPU | Apple M5 Pro |
| Cores | 15 (`hw.physicalcpu` 15, `hw.logicalcpu` 15; `perflevel0` 5, `perflevel1` 10) |
| RAM | 24 GiB |
| Docker | Yes: Docker Desktop, engine 29.9.2, Compose 5.6.1, Linux VM with 15 CPUs and 7.7 GiB memory (kernel 7.0.14-linuxkit) |
| Sandbox | `spike/compose.writeskew.yml` as written: internal network, no host ports, 4 uvicorn workers, **api container capped at `cpus: 2`** |

## Results

One run of 10 bursts per row. `identity=many-users`, warm-up off, boundary `books[7].stock = 1`. The one-at-a-time baseline was stable in every run (1 order, codes {201, 409}).

| App | N | Violations | Gate (≥ 8 of 10 planted, 0 clean) | Worst burst | Release spread | File |
|---|---|---|---|---|---|---|
| planted | 2 | **8 / 10** | pass | 2 orders from 1 copy | 48–278 µs | `planted-n2.json` |
| planted | 5 | **6 / 10** | fail | 5 orders from 1 copy | 64–302 µs | `planted-n5.json` |
| planted | 20 | **7 / 10** | fail | 12 orders from 1 copy | 169–258 µs | `planted-n20.json` |
| clean | 2 | **0 / 10** | pass | — | 43–314 µs | `clean-n2.json` |

## What to know before using these numbers (ADR-0003)

- **The server still had 2 CPUs.** The sandbox override caps the api container at `cpus: 2`, so this is not a "more cores for the server" measurement. Only the driver container and PostgreSQL had more CPU. To measure the server on more cores, change the cap for a measurement run only.
- **At N = 2, both misses were bursts 1 and 2**, the first bursts after the app started. Bursts 3–10 all found the race. The 2 vCPU sandbox run (22 Oct, no Docker) found it in 50 of 50. Not tested here: whether `--warmup` removes those first misses.
- **N = 5 and N = 20 found the race less often than N = 2.** That matches Finding 1 in `spike/README.md`. N = 20 still shows the biggest impact (12 orders from 1 copy).
- One run per row is a small sample. Treat these as one data point next to the other members' machines.

## How it was run

`spike/ws up racebench/apps/bookshop/planted` (then `clean`), and `spike/ws down` after each app.

`spike/ws gate ... --json <path>` writes the JSON **inside** the driver container, which `--rm` then deletes, so the file never reaches the host. I ran the same `docker compose ... run --rm -T driver` command that `spike/ws gate` runs, adding `-v "$PWD/spike/results/rafi:/out"`, and passed `--json /out/<file>.json`. The mount gives the driver only this results folder. It adds no ports, network or privileges.
