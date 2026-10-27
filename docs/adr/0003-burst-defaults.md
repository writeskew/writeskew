# ADR-0003: Burst defaults — detect small, show big

- **Status:** Proposed (decided in task S1-C-03 with measurements from every member's machine, collected in S0)
- **Date:** 2026-10-27
- **Task:** S1-C-03

## Context
PRD FR-13 proposed N = 20 copies and 10 bursts. The week 1 spike (2 vCPU, 4 workers, [spike/README.md](../../spike/README.md)) measured:

| N | Violations per 10 bursts (runs) |
|---|---|
| 2 | 10, 10, 10, 10, 10 |
| 5 | 9, 7, 10 (no warm-up) |
| 10 | 5, 8, 7 |
| 20 | 9, 7, 8, 7, 10, 4 (and others) |

The SQL log shows why: the release spread is under 0.3 ms, but 20 requests compete for 2 CPUs before their first query, so the server starts them over 30–100 ms. The race window is about 3 ms. GitHub-hosted runners have 2 to 4 vCPUs, so this case is real for CI.

## Proposed decision
We will **detect** with small bursts and **show impact** with one large burst:

1. Detection: N = 2, up to 10 bursts per identity mode. Stop at the 2nd violation (that is enough for Reproduced).
2. Impact: one burst at N = 20 for the headline ("14 orders from 1 copy").
3. `--n` and `[scan] burst_size` still override.

## To confirm in S1-C-03
- Rates at N = 2, 5, 20 on at least two machines with 8+ cores (S0 results in `spike/results/<member>/`).
- One target where N = 2 cannot show the bug but N > 2 can (for example a quota of 3). If found, detection becomes "N = boundary + 1".

## Consequences
Faster scans (2 copies instead of 20), fewer flaky results in CI. The "smallest N" shrink step (FR-19) becomes nearly free.
