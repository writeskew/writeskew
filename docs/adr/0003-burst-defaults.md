# ADR-0003: Burst defaults — detect small, show big

- **Status:** Accepted (4 Nov 2026, task S1-C-03). Proposed 27 Oct 2026.
- **Decided by:** Rafi (product owner), with the measurements from every developer's machine (S0). The config defaults are a contract change, approved by Tejas and Pawan in the S1-C-03 PR.
- **Task:** S1-C-03

## Context
PRD FR-13 proposed N = 20 copies and 10 bursts. The week 1 spike (2 vCPU, 4 workers, [spike/README.md](../../spike/README.md)) found the race more reliably with small bursts: the release spread is under 0.3 ms, but 20 requests compete for 2 CPUs before their first query, so the server starts them over 30–100 ms, while the race window (read to commit) is about 3 ms. GitHub-hosted runners have 2 to 4 vCPUs, so this case is real for CI.

## Measurements
Planted bookshop, 4 server workers, boundary `books[7].stock = 1`, many users, 10 bursts per run, cold app (no warm-up through the route). A violation is a burst whose state differs from the one-at-a-time run. Every number below comes from a result file, except where marked.

| Machine | Setup | N = 2 | N = 5 | N = 20 | Clean twin, N = 2 | Source |
|---|---|---|---|---|---|---|
| Spike sandbox (22 Oct) | 2 vCPU Linux, no Docker | 50 / 50 | 26 / 30 | 61 / 80 (one run 4 / 10) | 0 / 50 | [spike/README.md](../../spike/README.md), `spike/results/*.json` |
| Rafi | Apple M5 Pro, 15 cores, Docker Desktop; the sandbox caps the api at 2 CPUs | 8 / 10 | 6 / 10 | 7 / 10 | 0 / 10 | `spike/results/rafi/` |
| Tejas | Intel i3-1005G1, 2 cores / 4 threads, Windows, local (no Docker) | 8 / 10 | 8 / 10 | 10 / 10 | 0 / 10 | `spike/results/tejas/` |
| Pawan | AMD Ryzen 7 7445HS, 6 cores / 12 threads, Windows, Docker (WSL2) | 8 / 10 | 10 / 10 \* | 5 / 10 \* | 0 / 10 | `spike/results/pawan/` |
| CI | GitHub-hosted runner, Docker | 57 / 80 (8 runs) | — | — | — | spike/README.md, Finding 5 |

\* Reported in `spike/results/pawan/machine.md`; there is no result file for these runs.

Worst burst: 2 orders from 1 copy at N = 2 (the most N = 2 can show), 5 at N = 5, 7 to 17 at N = 20 (20 in a same-user run).

With a warm-up through the route first (a throwaway N = 20 burst, 3 times), N = 2 found the race in every burst measured: 60 / 60 with the spike gate over 3 fresh starts ([spike/README.md](../../spike/README.md), Finding 5), and 10 / 10 twice with the packaged engine, against 8 / 10 and 9 / 10 cold on the same app ([PR #98](https://github.com/writeskew/writeskew/pull/98)). Both on Rafi's machine.

### What the numbers say
1. **N = 2 is the steadiest detector.** It found the race in at least 8 of 10 bursts in every run on every machine. N = 20 ranged from 4 / 10 to 10 / 10, and N = 5 from 6 / 10 to 10 / 10.
2. **No false alarms.** The clean twin showed 0 violations in every setup.
3. **Stopping at the 2nd violation is safe at N = 2.** With up to 10 bursts, the chance that a buggy route is not Reproduced is about 4 × 10⁻⁶ at 8 / 10 per burst, 1 × 10⁻⁴ at CI's cold 72%, but 5% at 4 / 10, the worst N = 20 run. The PRD's stability target (the same Reproduced findings in 95% of 3 repeat scans) needs the steady small-N rate. A buggy route reaches its verdict in about 2.5 bursts at 8 / 10.
4. **N = 20 shows the impact best:** up to 17 orders from 1 copy with many users, which is the headline.
5. **Misses are not only the first bursts.** Rafi's two N = 2 misses were bursts 1 and 2; Pawan's were 2 and 10, and Tejas's 3 and 8. The warm-up removed every miss where it was measured, but only on one machine so far.

## Decision
1. **Detect** with N = 2 copies, up to 10 bursts per identity mode, and stop at the 2nd violation, which is enough for Reproduced. Setting the number of bursts (`--bursts`, or `bursts` in `writeskew.toml`) runs all of them, for a full rate such as "7 of 10". `--n` and `[scan] burst_size` still override N.
2. **Warm up first.** Before detecting, send 3 throwaway bursts through the route under test, each as large as the impact burst (20 copies), so every server worker has opened its database connections. Warm-up runs are not counted. The executor restores the sandbox before every run; the in-database restore of [ADR-0006](0006-snapshot-method.md) keeps the app's connections open, so the warm-up survives it.
3. **Show the impact** with one burst at N = 20, after its own one-at-a-time run, for the headline ("14 orders from 1 copy").
4. **Evidence:** Reproduced from 2 violations. A single violation stays Suspected and never fails the build.

In code: `core/config.py` (`[scan] burst_size = 2`, `bursts = 10`, `impact_size = 20`) and `oracle/evidence.py` (`detection_policy()`, `IMPACT`, `level()`).

## Not confirmed
- **Machines with 8+ cores at N = 2, 5 and 20.** Rafi's machine has 15 cores, but the sandbox caps the api at 2 CPUs (that cap is the product's own setting, so this is the realistic case). Pawan's 6-core machine has result files for N = 2 and the clean twin only.
- **A target where N = 2 cannot show the bug.** RaceBench has only the bookshop, whose boundary leaves exactly 1 copy. A limit above 1 that boundary seeding cannot lower (for example, 3 coupons per user) needs N = limit + 1. Revisit when RaceBench gets such an app; until then `--n` covers it.
- **The warm-up on more than one machine.** Confirmed across 3 repeat scans on all 3 public RaceBench apps (`racebench/results/2026-11-21-public.md`, S5-C-01) and on GitHub Actions CI runners (`spike gate (docker)` and `e2e`).

## Consequences
- Faster scans: 2 copies per burst, and a buggy route reaches its verdict in a few bursts. A clean route still runs all 10 bursts per identity mode.
- Rates in reports read "2 of 3 bursts" unless the user sets the number of bursts. Report wording (lanes D and E) must not assume "of 10".
- The "smallest N" shrink step (FR-19) becomes nearly free.
- PRD FR-13 ("N = 20, 10 bursts") is replaced by this ADR; see "Changes since v0.1" in [PRD.md](../PRD.md).
- **Public RaceBench stability & frozen v0.1 defaults (S5-C-01):** Measured with `racebench/measure.py` across 3 repeat scans on `bookshop`, `couponshop`, and `ledger` (`racebench/results/2026-11-21-public.md`):
  - **Stability:** **100.0%** across 3 repeat runs (`bookshop` 3/3 bugs in 3/3 runs; `couponshop` 2/3 bugs in 3/3 runs; `ledger` 5/6 bugs in 3/3 runs), meeting the `>= 95%` PRD target.
  - **Recall, false alarms, attribution, speed:** `83.3%` overall recall (`10/12`), **0 false alarms** across all 3 clean twins, **100.0%** code attribution (`10/10`), and **34.4s mean scan duration** (`35.3s` median, `< 120s` target).
  - **Final frozen defaults (`src/writeskew/core/config.py`):** `burst_size = 2` (`N = 2`), `bursts = 10` (early stop at 2nd violation), `impact_size = 20`, `settle_ms = 100`, 3 warm-up rounds of `20` copies, and `identities = ["same-user", "many-users"]`.
  - **Frozen SHA for held-out evaluation (`S5-B-01`):** `ef3eb79` (with no held-out tuning applied).
- Generated `pytest` regression tests (`src/writeskew/output/testgen.py`, `src/writeskew/testing.py`) use `n = 2` (the detection `Finding.n`), `attempts = 10` bursts, `settle_ms = 100`, and 3 warm-up bursts of 20 copies once per route per pytest session (`writeskew.pytest_plugin`), failing reliably on the planted twins and passing with 0 violations across 10 attempts on the clean twins (`S4-D-03`).
