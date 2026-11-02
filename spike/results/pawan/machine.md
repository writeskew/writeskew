# Machine Benchmark Profile — Pawan

## Environment
- **OS:** Windows 11 Home (Single Language)
- **CPU:** AMD Ryzen 7 7445HS w/ Radeon 740M Graphics
- **Cores / Threads:** 6 Cores / 12 Threads
- **RAM:** 16 GB
- **Docker Engine:** v29.8.1 (WSL2 backend)

## Results Summary

| Target | Concurrency (N) | Bursts | Result / Violations | Status |
| :--- | :--- | :--- | :--- | :--- |
| `bookshop/planted` | 2 | 10 | 8/10 – 10/10 violations | GATE PASS |
| `bookshop/planted` | 5 | 10 | 10/10 violations | GATE PASS |
| `bookshop/planted` | 20 | 10 | 5/10 violations | Reproduced |
| `bookshop/clean` | 2 | 10 | 0/10 violations | GATE PASS (clean) |
