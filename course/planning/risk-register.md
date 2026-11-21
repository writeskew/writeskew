# writeskew — Project Risk Register

Continuous Comprehensive Assessment (CCA) Planning Deliverable (`S3-B-04`, `SKEW-98`) for **writeskew** v0.1.  
This document operationalises the product risks identified in the Software Requirements Specification ([`docs/PRD.md`](../../docs/PRD.md)) alongside execution, environmental, and infrastructure risks for the five-sprint engineering plan leading to the 6 December 2026 public demonstration.

---

## 1. Risk Management Framework

### 1.1 Assessment Criteria

Every risk is assessed on a three-tier qualitative scale for both **Probability** (likelihood of occurrence) and **Impact** (severity on product correctness, schedule, or team deliverables):

| Level | Probability ($P$) Definition | Impact ($I$) Definition |
|:---:|---|---|
| **L** (Low) | Unlikely to occur under normal project operation ($< 20\%$ likelihood). | Negligible disruption; easily absorbed within standard two-hour daily sprint capacity. |
| **M** (Medium) | Plausible occurrence ($20\% - 50\%$ likelihood) requiring proactive monitoring. | Significant disruption to one lane or sprint goal; requires re-scoping or mitigation action. |
| **H** (High) | Highly probable ($> 50\%$ likelihood) without architectural or operational intervention. | Threatens core product proof, binary sprint gate, demo viability, or course deliverable. |

### 1.2 Risk Severity Matrix

The intersection of Probability ($P$) and Impact ($I$) determines overall risk severity:

| Probability \ Impact | Low (L) | Medium (M) | High (H) |
|:---:|:---:|:---:|:---:|
| **High (H)** | Moderate | Critical | **Catastrophic** |
| **Medium (M)** | Minor | Moderate | Critical |
| **Low (L)** | Minor | Minor | Moderate |

### 1.3 Risk Lifecycle Status

- **Mitigated:** Architectural control or operational policy has been implemented, validated, and frozen.
- **Active / Managed:** Risk is present throughout active development and managed via recurring ceremony checks.
- **Monitored:** Residual or future risk tracked at weekly sprint planning and retrospective reviews.

---

## 2. Consolidated Risk Register

The following consolidated table covers all 10 product risks from the PRD and the 5 project/operational risks specified in the course planning requirements.

| ID | Risk | Probability (L/M/H) | Impact (L/M/H) | Owner | Mitigation | Status |
|---|---|:---:|:---:|---|---|---|
| **RSK-PROD-01** | **Bursts miss race window:** Network jitter or CPU scheduling separates requests so that the critical check-then-write window is not breached; race goes undetected. | M | H | Rafi (Lane C) | Pre-opened TCP connections, HTTP/1.1 last-byte synchronization ([ADR-0003](../../docs/adr/0003-burst-defaults.md)), warm-up connection priming, and burst repetition ($N=2$ to $N=20$). Week 1 spike confirmed $50/50$ oversell reproduction. | Mitigated |
| **RSK-PROD-02** | **Single-worker sandbox masking:** The target application server runs in single-worker mode inside Docker, serialising all requests and masking concurrency defects present in production. | M | H | Pawan (Lane B) | `writeskew doctor` and sandbox supervisor enforce $\ge 4$ uvicorn/gunicorn worker processes (`FR-8`). In-app SQL hook measures real overlap of request lifecycles to detect serialisation. | Mitigated |
| **RSK-PROD-03** | **Wrong boundary state:** Endpoint requires specific precondition state (e.g., stock = 1, coupon remaining = 1) to trigger race; default database state prevents reproduction. | M | M | Pawan (Lane B) | `src/writeskew/sandbox/seed.py` implements automated boundary seeding (`plan_duplicate_creation`, `plan_lost_update`) using column metadata and seen values extracted from dry-run traces (`FR-12`). | Mitigated |
| **RSK-PROD-04** | **Nondeterministic route false positives:** Endpoints emitting random tokens, UUIDs, or timestamps produce differing sequential states, causing the oracle to report false bugs. | H | M | Rafi (Lane C) | Double one-at-a-time baseline check (`FR-14`): routes showing variance between sequential baselines are flagged `nondeterministic` and suppressed from burst testing. Normalization strips dynamic tokens. | Mitigated |
| **RSK-PROD-05** | **Generated pytest tests timing flakiness:** Generated regression tests rely on timing bursts; developers lose confidence if tests pass intermittently in CI. | M | M | Rafi (Lane D) | Generated tests repeat bursts up to 10 iterations, calculate reproduction percentage, and clearly label tests as timing-based until deterministic replay (v0.2). Test helpers provided via `writeskew.testing` (`FR-24`). | Mitigated |
| **RSK-PROD-06** | **Market competition / Discovery overlap:** Commercial DAST tools or academic scanners add basic race detection, diminishing product distinctiveness. | L | M | Rafi (Product Owner) | Focus on database-backed proof with zero handwritten scenarios, public RaceBench benchmark suites, and MCP-first agent integration for automated AI coding agent workflows. | Active / Managed |
| **RSK-PROD-07** | **Accidental or malicious scan of external systems:** Tool executed against production systems or third-party infrastructure causes denial of service or unauthorized data modification. | L | H | Pawan (Lane B) | Sandbox guard unconditionally refuses connections to non-local IP addresses and external database DSNs (`FR-7`, `SECURITY.md`). Compose runs on an isolated internal network without port exposure. | Mitigated |
| **RSK-PROD-08** | **Name or trademark conflict:** Project name "writeskew" conflicts with existing open-source tool or registered trademark, forcing late rebrand. | L | L | Rafi (Product Owner) | Package registries (PyPI, npm, GitHub) verified clean on 18 Oct 2026. Name specifically denotes the database transaction anomaly; formal trademark check scheduled before any commercial release. | Monitored |
| **RSK-PROD-09** | **Scope creep threatens 6 Dec demo:** Team attempts to support Django/Node.js stacks or full load testing in v0.1, missing the demo deadline. | M | H | Rafi (Product Owner) | Strict v0.1 scope freeze to FastAPI + SQLAlchemy 2.x + PostgreSQL 14+ ([ADR-0005](../../docs/adr/0005-rebaseline-5-sprints.md)). Non-goals explicitly documented; P1 features managed in stretch pool. | Mitigated |
| **RSK-PROD-10** | **Academic commitments & festival schedule compression:** Diwali festival (Sprint 2) and university course exams reduce developer capacity. | H | M | All Team | Re-baselined calendar with a lighter Diwali sprint (Sprint 2), vertical slice delivered early (Sprint 1), and four dedicated weekend course-doc days ([ADR-0009](../../docs/adr/0009-saturday-course-doc-days.md)). | Mitigated |
| **RSK-PROJ-01** | **Team member unavailable:** Illness, academic deadlines, or emergencies cause unexpected absence of a lane owner during an active sprint. | M | M | Javeria (Scrum Master S3) | Contracts-first architecture ([ADR-0004](../../docs/adr/0004-contracts-first-lanes.md)) isolates lanes behind frozen interfaces; cross-lane buddy reviewers (`scrum/team.yaml`) can step in; binary gates allow moving P1 tasks to stretch pool. | Active / Managed |
| **RSK-PROJ-02** | **Developer laptop Docker resource constraints:** Limited RAM, slow macOS/Windows filesystem bind mounts, or Docker Desktop crashes slow down test iteration. | H | M | Pawan (Lane B) | Unit tests run completely without Docker (`make test` via mocks/stubs). Docker tests isolated under `@pytest.mark.docker`. Docker Compose files use lightweight alpine/postgres images with resource limits. | Mitigated |
| **RSK-PROJ-03** | **Held-out benchmark leakage:** Private test suite (`racebench-heldout`) accidentally committed to public repo, invalidating objective model evaluation. | L | H | Pawan (Heldout Author) | Held-out apps kept strictly in a separate, private repository (`writeskew/racebench-heldout`). Access restricted to Pawan only ([AGENTS.md](../../AGENTS.md)). CI runs evaluations in an isolated workflow. | Mitigated |
| **RSK-PROJ-04** | **Demo machine failure during live presentation:** Projector mismatch, network failure, or local container crash during the 6 Dec 2026 oral examination. | M | H | Javeria (Lane E) | Primary demo laptop tested with venue hardware at 5 Dec dress rehearsal (10:00 IST). Standby secondary laptop configured with identical Docker images. Offline fallback screen-recording clips prepared. | Active / Managed |
| **RSK-PROJ-05** | **Jira GitHub integration webhook synchronization failure:** Webhook drops or GitHub app disconnects cause Jira board (`SKEW`) to fall out of sync with pull requests. | M | L | Rafi (Product Owner) | Task and sprint specifications in `scrum/sprints/*.yaml` serve as local single source of truth. CLI synchronization script (`scripts/scrum.py`) reconciles GitHub issues/milestones independently of Jira webhooks. | Mitigated |

---

## 3. Risk Monitoring, Escalation, and Review Cadence

Risk management is embedded directly into writeskew's recurring Scrum ceremonies ([`course/report/03-process-model.md`](../report/03-process-model.md)):

1. **Monday Planning Check (20:00 IST, 20 min):** Review active lane dependencies (`RSK-PROD-01`, `RSK-PROJ-01`) and verify that required seam mocks/fixtures are in place before daily implementation starts.
2. **Thursday Integration Session (20:00 IST, 60 min):** Whole-team end-to-end execution on Dockerized RaceBench apps to surface laptop performance issues (`RSK-PROJ-02`) and timing flakiness (`RSK-PROD-05`) before weekend reviews.
3. **Sunday Sprint Review & Retrospective (18:00 IST, 45 min):** Evaluate binary sprint gate metrics against the risk register. If a risk materialises, the Product Owner moves corresponding P1 items into the stretch pool to defend the 6 December demo date (`RSK-PROD-09`).
4. **Pre-Demo Rehearsal (Saturday 5 Dec 2026, 10:00 IST):** Dry run of the complete 5-minute presentation and live scan to validate machine redundancy and projection readiness (`RSK-PROJ-04`).

---

## 4. Cross-References

- **Product Requirements Specification (PRD):** [`docs/PRD.md`](../../docs/PRD.md) (Section: *Risks and mitigations*)
- **Scrum Team & Lane Roles:** [`scrum/team.yaml`](../../scrum/team.yaml)
- **Course Deliverables Plan:** [`course/README.md`](../README.md)
- **Process Model & Sprints:** [`course/report/03-process-model.md`](../report/03-process-model.md)
- **Architecture & Sandboxing:** [`docs/architecture.md`](../../docs/architecture.md), [`src/writeskew/sandbox/`](../../src/writeskew/sandbox/)
