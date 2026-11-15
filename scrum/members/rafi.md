# Shaik Mohammed Mustaqeem Rafi — @Mustaqeem-Rafi

Lanes: C Execution and oracle, D Output and agents. Roles: product-owner, maintainer. Default reviewer: @theo-73.

Every day: open your AI agent in the repo and say **"I am Rafi. Do today's task."** (or run `make today WHO=rafi`).

| Dates | Task | Size | Depends on |
|---|---|---|---|
| Sun 01 Nov | [S0-C-01](https://github.com/writeskew/writeskew/issues/3) Run the kickoff and accept contracts v0.1 | M | — |
| Mon 02 Nov | [S1-C-01](https://github.com/writeskew/writeskew/issues/7) Burst engine — pre-opened connections and last-byte sync | M | — |
| Tue 03 Nov | [S1-C-02](https://github.com/writeskew/writeskew/issues/11) One-at-a-time runs and generic normalization | M | S1-C-01 |
| Wed 04 Nov | [S1-C-03](https://github.com/writeskew/writeskew/issues/14) Compare, repeat, Reproduced — and decide the burst defaults (ADR-0003) | M | S1-C-02 |
| Thu 05 Nov | [S1-D-01](https://github.com/writeskew/writeskew/issues/17) writeskew scan — wire the pipeline end to end | L | S1-C-03 |
| Fri 06 Nov | [S1-D-02](https://github.com/writeskew/writeskew/issues/21) Terminal summary, JSON file, exit code — and pass the Sprint 1 gate | M | S1-D-01 |
| Mon 09 Nov → Tue 10 Nov | [S2-C-01](https://github.com/writeskew/writeskew/issues/25) Nondeterminism guard (FR-14) and duplicate counts in normalization | M | — |
| Wed 11 Nov | [S2-C-02](https://github.com/writeskew/writeskew/issues/29) Evidence levels, Suspected, and both identity modes | M | — |
| Thu 12 Nov | [S2-C-03](https://github.com/writeskew/writeskew/issues/33) The timeline — who read what and who wrote what (FR-21) | L | S1-A-02 |
| Fri 13 Nov | [S2-D-01](https://github.com/writeskew/writeskew/issues/37) HTML report and writeskew show | M | S2-E-03 |
| Mon 16 Nov | [S3-C-01](https://github.com/writeskew/writeskew/issues/41) Stub calls in the oracle, and retries as identical copies | S | — |
| Tue 17 Nov | [S3-C-02](https://github.com/writeskew/writeskew/issues/44) Detection policy final — early stop, per-mode rates, timing budget | M | — |
| Wed 18 Nov → Thu 19 Nov | [S3-D-01](https://github.com/writeskew/writeskew/issues/47) writeskew.testing and the pytest generator (FR-24) | L | — |
| Fri 20 Nov | [S3-D-02](https://github.com/writeskew/writeskew/issues/51) Report v1 — real timeline, evidence sections, JSON schema | M | S2-D-01 |
| Sat 21 Nov | [S3-D-03](https://github.com/writeskew/writeskew/issues/144) CCA report sections 1–3: introduction, stakeholders, requirements, process model | M | — |
| Mon 23 Nov → Tue 24 Nov | [S4-C-01](https://github.com/writeskew/writeskew/issues/57) writeskew verify — 50 bursts to Fix verified (FR-25) | L | — |
| Wed 25 Nov | [S4-D-01](https://github.com/writeskew/writeskew/issues/61) MCP server — scan, list, get, verify (FR-26) | M | — |
| Thu 26 Nov | [S4-D-02](https://github.com/writeskew/writeskew/issues/65) Claude Code skill and the agent loop demo | M | — |
| Fri 27 Nov | [S4-D-03](https://github.com/writeskew/writeskew/issues/69) Generated tests pass after the fix | M | S3-D-01 |
| Sat 28 Nov | [S4-D-05](https://github.com/writeskew/writeskew/issues/148) Sequence diagram, state transitions and the ethics table | M | — |
| Mon 30 Nov | [S5-C-01](https://github.com/writeskew/writeskew/issues/76) Tune defaults on public RaceBench and fix stability | M | — |
| Tue 01 Dec | [S5-D-01](https://github.com/writeskew/writeskew/issues/79) README final | M | — |
| Wed 02 Dec | [S5-D-02](https://github.com/writeskew/writeskew/issues/81) Bug hunt — 2 public FastAPI apps, local copies only | L | — |
| Thu 03 Dec | [S5-D-03](https://github.com/writeskew/writeskew/issues/85) Code freeze, release notes, go / no-go | M | — |
| Fri 04 Dec | [S5-D-04](https://github.com/writeskew/writeskew/issues/89) Sprint 5 report and the demo script | S | — |
| Sat 05 Dec | [S5-D-05](https://github.com/writeskew/writeskew/issues/152) Assemble the CCA report PDF, conclusion and README team section | M | S3-D-03, S4-D-05, S4-A-05, S4-B-05, S4-E-05 |
| stretch | [S3-C-90](https://github.com/writeskew/writeskew/issues/54) Shrink each violation to the smallest N (FR-19) | M | — |
| stretch | [S4-D-04](https://github.com/writeskew/writeskew/issues/73) writeskew init — detect the stack and write writeskew.toml | S | — |
