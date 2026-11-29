# 5. System Design Models

## 5.3 Sequence Diagram and Finding State Transitions

Figure 5.3a models the end-to-end interaction across the six system participants during `writeskew scan`, while Figure 5.3b models the complete lifecycle of a discovered race target across scanning and `writeskew verify`.

![Figure 5.3a — writeskew scan: Transaction Sequence & Alternative Flows (v0.1)](../diagrams/sequence-scan.png)

*Figure 5.3a — `writeskew scan` sequence diagram covering normal execution and two alternative flows, exported from [`sequence-scan.puml`](../diagrams/sequence-scan.puml).*

![Figure 5.3b — writeskew Finding Lifecycle & State Transitions (v0.1)](../diagrams/state-finding.png)

*Figure 5.3b — Finding state transition diagram from discovery through `writeskew verify`, exported from [`state-finding.puml`](../diagrams/state-finding.puml).*

### Behavioural Explanation

In the normal flow of `writeskew scan` (Figure 5.3a), the developer invokes the CLI, which validates configuration, boots the isolated Docker Compose sandbox (`DockerSandbox.up()`), hands off the guarded environment to `writeskew _inner` inside the driver container, and extracts routes and database constraints from `/openapi.json` and `pg_catalog`. After taking a baseline database snapshot, discovery sends one dry-run HTTP probe per data-changing route to capture in-app `SqlEvent` traces, restores the database, and evaluates ten safe-by-construction protection rules to emit unprotected check-then-write targets. For each target and configured identity mode, the pipeline seeds boundary state, executes three discarded warm-up bursts (`N = 20`) plus two sequential control runs (`FR-14`), and then releases synchronized `N = 2` last-byte bursts while restoring the snapshot between trials until two violations are observed (`ADR-0003`). When a race is confirmed, the engine shrinks `N` (`FR-19`), runs one `N = 20` impact burst, builds the interleaved SQL timeline (`Oracle`), writes the JSON findings, verify metadata, single-file HTML report, and optional pytest test (`Report`), tears down the sandbox, and exits with code `1` (or `0` when clean). In the first alternative flow, any route returning HTTP `422` during the dry run is assigned a `skip_reason`, excluded from target detection, and logged in `ScanReport.skipped` without aborting the scan. In the second alternative flow, if `writeskew doctor` reports an egress `FAIL` or the database guard rejects a non-sandbox DSN, the scan refuses to run, tears down any started containers, and exits immediately with code `2` (`SCAN_ERROR`).

Figure 5.3b tracks how a single discovered target transitions across evidence states (`src/writeskew/oracle/evidence.py`, `src/writeskew/verify.py`). Every unprotected read-then-write pair enters `Target Discovered` and moves to `Nondeterministic` (excluded from findings) if its two sequential baseline runs disagree (`FR-14`), `Passed` if all bursts produce zero differences, `Suspected` if only one burst violates serial equivalence (never failing a build), or `Reproduced` (`exit_code = 1`) once at least two violations occur. After a developer or AI agent patches the handler, `writeskew verify WS-xxx` re-runs discovery for that route and executes `50` synchronized bursts at the detection `N`: any remaining violation keeps the finding `Reproduced` with its updated rate (`exit 1`), whereas `0` violations across all `50` bursts promotes it to `Fix Verified` (`exit 0`) and updates the stored JSON and HTML reports (`FR-25`).

### State Transition Summary (Table 5.3)

| Current State | Trigger / Guard Condition | Next State | CLI Exit Impact | Code Reference |
|---|---|---|---|---|
| `[*]` | `discovery.targets()`: read-then-write pair with no safe protection | `Target Discovered` | — | `src/writeskew/discovery/targets.py` |
| `Target Discovered` | `run_target()`: 2 serial runs disagree (`FR-14`) | `Nondeterministic` | `0` (excluded) | `src/writeskew/oracle/evidence.py` |
| `Target Discovered` | `run_target()`: `0` violations across all identity modes | `Passed` | `0` | `src/writeskew/pipeline.py` |
| `Target Discovered` | `level(rate)`: `1` violation (`< 2`) | `Suspected` | `0` (advisory) | `src/writeskew/oracle/evidence.py` |
| `Target Discovered` | `level(rate)`: `>= 2` violations (`ADR-0003`) | `Reproduced` | `1` (fails build) | `src/writeskew/oracle/evidence.py` |
| `Suspected` | Re-scan with boundary override / `--bursts` hits `>= 2` violations | `Reproduced` | `1` (fails build) | `src/writeskew/pipeline.py` |
| `Reproduced` | `writeskew verify`: `>= 1` violation in `50` bursts | `Reproduced` | `1` | `src/writeskew/verify.py` |
| `Reproduced` | `writeskew verify`: `0` violations in `50` bursts (`FR-25`) | `Fix Verified` | `0` | `src/writeskew/verify.py` |
