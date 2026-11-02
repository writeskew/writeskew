# Machine Profile — Tejas (@theo-73)

Benchmark results for the week 1 spike (`spike/gate.py`) against `racebench/apps/bookshop`.

## Machine Specifications

- **OS:** Microsoft Windows 11 Home Single Language (10.0.26300, 64-bit)
- **CPU Model:** Intel(R) Core(TM) i3-1005G1 CPU @ 1.20GHz
- **Number of Cores:** 2 physical cores, 4 logical processors
- **RAM:** 16 GB (15.7 GB)
- **Execution Mode:** Local (PostgreSQL 18.0, Python 3.13.7, uvicorn with 4 workers)

## Spike Results

| App Target | N (Concurrency) | Bursts | Violations | Result |
|---|---|---|---|---|
| `racebench/apps/bookshop/planted` | 2 | 10 | 8 / 10 | GATE PASS (need >= 8) |
| `racebench/apps/bookshop/planted` | 5 | 10 | 8 / 10 | GATE PASS (need >= 8) |
| `racebench/apps/bookshop/planted` | 20 | 10 | 10 / 10 | GATE PASS (need >= 8) |
| `racebench/apps/bookshop/clean` | 2 | 10 | 0 / 10 | GATE PASS (need 0) |

## Key Findings

1. **Race Condition Reproducibility:**
   - At $N = 2$, 8 of 10 bursts reproduced the oversell (selling 2 orders from 1 in stock).
   - At $N = 5$, 8 of 10 bursts reproduced the oversell, with the worst burst selling 5 copies from 1 in stock.
   - At $N = 20$, 10 of 10 bursts reproduced the oversell, with the worst burst selling 7 copies from 1 in stock.
2. **Clean Twin Verification:**
   - The clean twin (using `SELECT ... FOR UPDATE` row locking) had 0 violations across all 10 bursts (serial equivalence preserved).
3. **Hardware / Timing Observation (ADR-0003):**
   - On a 2-core / 4-thread machine, $N = 20$ creates heavy competition for worker execution (release spread reaches 5–11 ms), but still consistently hits the ~3 ms race window, causing 10/10 violations.
