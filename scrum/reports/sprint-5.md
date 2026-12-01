# Sprint 5 report — Measure, hunt, release (2026-11-29 → 2026-12-05)

**Goal:** v0.1.0 is measured on data we never tuned on, tested on real projects, released, and ready to demo.

**Gate:** Held-out results published (recall per class ≥ 80%, 0 false alarms, or the real numbers with an honest note). At least 6 public FastAPI apps scanned on local copies; every real bug reported privately. README final with the 30-second recording. writeskew 0.1.0 on PyPI (`pipx install writeskew` works). Landing page live. Code freeze Thursday 3 December 18:00 IST; after that, only release-blocking fixes approved by Rafi.

**Gate result:** **IN PROGRESS (as of 2026-12-02, pre-freeze)**
- **Held-out results published:** PASS with honest note — `racebench/results/2026-11-30-heldout.md` at frozen commit `ef3eb79` reports `0` false alarms on 4 clean twins, `100.0%` attribution (`6/6`), `100.0%` stability (`8/8`), `33.2s` mean/median scan, `100.0%` recall on `lost_update` (`2/2`) and `retry_duplication` (`2/2`), and `50.0%` (`1/2`) on `limit_overrun` and `duplicate_creation` (`75.0%` overall, `6/8`).
- **6 public FastAPI apps scanned & disclosed:** IN PROGRESS — `S5-A-01` (Tejas, `#74`) and `S5-B-02` (Pawan, `#78`) completed and filed public tool issues `#197`–`#204` (`#197`–`#199` fixed in `S5-A-02`); `S5-D-02` (`#81`, draft PR `#224`) adds anonymized test coverage for 2 more app patterns, awaiting creation of the private `writeskew/disclosures` repo and private maintainer notifications.
- **README final with 30s recording:** MERGED (`README.md` + `design/demo/readme.gif` + `design/demo/readme.mp4`), with indentation cleanup pending in PR `#223`.
- **writeskew 0.1.0 on PyPI:** PENDING — release workflow (`S5-B-03`) and `scripts/demo_prep.py` (`S5-B-04`) merged; awaiting Thursday 3 December 18:00 IST freeze (`S5-D-03`, draft PR `#225`), `v0.1.0rc2` TestPyPI rehearsal, and `v0.1.0` tag push.
- **Landing page live:** BLOCKED on repo visibility — `site/index.html` and `.github/workflows/pages.yml` (`S5-E-02`) are merged on `main`, awaiting making `writeskew/writeskew` public and enabling GitHub Pages (`Source: GitHub Actions`).

**Done:** 16 of 21 planned tasks (32 of 41 size points, S=1 M=2 L=3)

| Task | Owner | Status | Issue |
|---|---|---|---|
| S5-A-01 Bug hunt — 2 public FastAPI apps, local copies only | Tejas | done | #74 |
| S5-A-02 Fix the discovery problems found in the hunt | Tejas | done | #80 |
| S5-A-03 Freeze day — release blockers only, and "what writeskew can't see yet" | Tejas | done | #83 |
| S5-A-04 Rehearsal prep — run the full demo on your own machine | Tejas | open | #87 |
| S5-B-01 Measure on the held-out set and publish the numbers | Pawan | done | #75 |
| S5-B-02 Bug hunt — 2 public FastAPI apps, local copies only | Pawan | done | #78 |
| S5-B-03 Release pipeline to PyPI, signed and attested | Pawan | done | #84 |
| S5-B-04 Release day — publish 0.1.0 and set up the demo machine | Pawan | done | #88 |
| S5-C-01 Tune defaults on public RaceBench and fix stability | Rafi | done | #76 |
| S5-D-01 README final | Rafi | done | #79 |
| S5-D-02 Bug hunt — 2 public FastAPI apps, local copies only | Rafi | open | #81 |
| S5-D-03 Code freeze, release notes, go / no-go | Rafi | open | #85 |
| S5-D-04 Sprint 5 report and the demo script | Rafi | open | #89 |
| S5-E-01 Record the 30-second README video and the demo backup clips | Javeria | done | #77 |
| S5-E-02 Landing page final and deploy | Javeria | done | #82 |
| S5-E-03 Launch visuals | Javeria | done | #86 |
| S5-E-04 Demo slides for 6 December | Javeria | done | #90 |
| S5-D-05 Assemble the CCA report PDF, conclusion and README team section | Rafi | open | #152 |
| S5-A-05 Consistency review: requirements, DFDs and design agree | Tejas | done | #150 |
| S5-B-05 Access check and viva prep: Jira, repo and diagrams | Pawan | done | #151 |
| S5-E-05 CCA presentation slides (every member speaks) | Javeria | done | #153 |

## Carried over / remaining before 6 December

- `S5-A-04` Rehearsal prep — run the full demo on Tejas's machine (`#87`)
- `S5-D-02` Bug hunt — private `writeskew/disclosures` notes and maintainer notifications (`#81`, draft PR `#224`)
- `S5-D-03` Code freeze, release notes, go / no-go (`#85`, draft PR `#225`, Thu 3 Dec 18:00 IST)
- `S5-D-04` Sprint 5 report and the demo script (`#89`, this PR — finalize gate result after release & rehearsal)
- `S5-D-05` Assemble the CCA report PDF, conclusion and README team section (`#152`, Sat 5 Dec after dress rehearsal)

## Retro (prompts for Monday 7 December, 18:00–19:00 IST)

- **Went well:** Zero clean false alarms across all public (`3/3`) and held-out (`4/4`) clean twins; `100.0%` attribution (`6/6` held-out, `10/10` public) and `100.0%` repeat-run stability; autonomous MCP agent loop verified in `104.27s`.
- **Change:** Keep `tests/` synced when removing CLI stubs across parallel PRs (`scan --changed` in `#219` broke `tests/test_cli.py` until `#220`), catch README formatting glitches before merge (`#223`), and provision private disclosure/release infrastructure (`writeskew/disclosures`, public Pages, tag protection) before freeze day.
- **Try next sprint:** Record deterministic interleavings in `v0.2` (`FR-25`) so generated tests fail 10/10 instead of timing-based retries, close the two held-out misses (`limit_overrun` and `duplicate_creation`), and triage `#200`–`#204`.

See [`demo-script.md`](demo-script.md) and [`retro-agenda-2026-12-07.md`](retro-agenda-2026-12-07.md).
