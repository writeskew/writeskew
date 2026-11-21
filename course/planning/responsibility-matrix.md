# writeskew — RACI Responsibility Assignment Matrix

Continuous Comprehensive Assessment (CCA) Planning Deliverable (`S3-B-04`, `SKEW-98`) for **writeskew** v0.1.  
This document defines member responsibilities across product architecture lanes (`A–E`), course deliverables, report chapters, and Scrum management roles, compiled directly from [`scrum/team.yaml`](../../scrum/team.yaml), sprint plans ([`scrum/sprints/`](../../scrum/sprints/)), and the CCA guidelines ([`course/README.md`](../README.md)).

---

## 1. RACI Definitions & Framework

Responsibilities are assigned using the project's adapted three-role RACI framework:

| Role Code | Designation | Operational Definition within writeskew |
|:---:|---|---|
| **R** | **Responsible** | The team member who executes the task, authors the code/documentation, runs validations, and opens the pull request. |
| **A** | **Approves** | The member with final accountability and authority to approve the PR, verify acceptance criteria, and accept the deliverable into `main` (Product Owner Rafi for product/brand/overall deliverables; buddy reviewers for designated engineering lanes). |
| **C** | **Consulted** | The member(s) consulted for architectural guidance, contract compatibility, cross-lane buddy code review, or collaborative inputs before finalisation. |

---

## 2. Core Team Members & Roles

As established in [`scrum/team.yaml`](../../scrum/team.yaml):

| Member Name | GitHub ID | Primary Roles | Assigned Lanes | Default Code Reviewer |
|---|---|---|---|---|
| **Shaik Mohammed Mustaqeem Rafi** | `@Mustaqeem-Rafi` | Product Owner, Maintainer | Lane C, Lane D | `@theo-73` (Lane C), `@Pawanrudupa` (Lane D) |
| **Tejas** | `@theo-73` | Maintainer | Lane A | `@Mustaqeem-Rafi` |
| **Pawan** | `@Pawanrudupa` | Maintainer, Held-Out Author | Lane B | `@theo-73` |
| **Javeria Taj** | `@Javeria-taj` | Lead Designer, Maintainer | Lane E | `@Pawanrudupa` (code), `@Mustaqeem-Rafi` (brand) |

---

## 3. Architecture & Implementation Lanes (Lanes A–E)

Each engineering lane is owned by a single member to ensure continuous velocity across parallel workstreams ([ADR-0004](../../docs/adr/0004-contracts-first-lanes.md)), paired with an explicit cross-lane buddy reviewer:

| Architecture Lane | Scope & Target Modules | Rafi (`@Mustaqeem-Rafi`) | Tejas (`@theo-73`) | Pawan (`@Pawanrudupa`) | Javeria (`@Javeria-taj`) |
|---|---|:---:|:---:|:---:|:---:|
| **Lane A: Discovery** | Route mapping, `pg_catalog` inspection, SQL dry-run hook, target filtering (`src/writeskew/discovery/`, `src/writeskew/agent/`) | **A** / **C** *(Reviewer)* | **R** *(Owner)* | **C** *(Catalog sync)* | — |
| **Lane B: Sandbox, CI & RaceBench** | Docker isolation, Compose override, DSN guard, boundary seed planners, HTTPS stubs, doctor, CI, RaceBench suites (`src/writeskew/sandbox/`, `racebench/`, `.github/workflows/`) | **A** *(PO)* | **C** *(Reviewer)* | **R** *(Owner)* | **C** *(Ergonomics)* |
| **Lane C: Execution & Oracle** | Pre-opened TCP sockets, last-byte sync, one-at-a-time baseline, state normalization, violation evidence, timeline extraction (`src/writeskew/execution/`, `src/writeskew/oracle/`) | **R** *(Owner)* / **A** | **C** *(Reviewer)* | **C** *(Sync timing)* | — |
| **Lane D: Output & Agents** | CLI commands (`scan`, `show`, `verify`, `report`), terminal summary, JSON output, pytest test generator, MCP stdio server (`src/writeskew/output/`, `src/writeskew/mcp/`, `cli.py`, `pipeline.py`, `testing.py`) | **R** *(Owner)* / **A** | — | **C** *(Reviewer)* | **C** *(CLI formatting)* |
| **Lane E: Experience** | Overprint brand tokens, single-file HTML report template, landing site, docs site, demo deck (`design/`, `site/`, `src/writeskew/output/report/templates/`, `src/writeskew/output/explain/`) | **A** *(Brand sign-off)* | — | **C** *(Code reviewer)* | **R** *(Owner)* |
| **Core Seam Contracts** | Frozen Pydantic models (`src/writeskew/core/models.py`), protocols (`interfaces.py`), and test fixtures (`tests/fixtures/`) | **A** *(PO sign-off)* | **C** *(Contract change)* | **C** *(Contract change)* | **C** *(Contract change)* |

*Note: In accordance with project policy ([AGENTS.md](../../AGENTS.md)), any change to shared core contracts (`src/writeskew/core/`) requires an approved "contract change" PR with input from all affected lanes.*

---

## 4. Course Deliverables (CCA Tasks S3–S5)

All 12 Course Comprehensive Assessment (CCA) tasks are scheduled on dedicated course-doc days ([ADR-0009](../../docs/adr/0009-saturday-course-doc-days.md)) across Sprints 3, 4, and 5:

| Task ID | Jira Key | Scheduled Date | Deliverable Description & Target Artifacts | Rafi | Tejas | Pawan | Javeria |
|---|---|:---:|---|:---:|:---:|:---:|:---:|
| **`S3-D-03`** | `SKEW-96` | 2026-11-21 | CCA structure setup, report sections 1–3, and process model diagram (`course/README.md`, `course/report/01-introduction.md`, `course/report/02-requirements.md`, `course/report/03-process-model.md`, `course/diagrams/process-model.*`) | **R** / **A** | **C** | **C** | **C** |
| **`S3-A-05`** | `SKEW-97` | 2026-11-21 | DFD Level 0, 1, and 2 diagrams with balancing table (`course/diagrams/dfd-level-{0,1,2}.drawio`, `course/report/05a-dfd.md`) | **A** | **R** | **C** | **C** |
| **`S3-B-04`** | `SKEW-98` | 2026-11-21 | Project Risk Register and RACI Responsibility Assignment Matrix (`course/planning/risk-register.md`, `course/planning/responsibility-matrix.md`) | **A** | **C** | **R** | **C** |
| **`S3-E-04`** | `SKEW-99` | 2026-11-21 | Work Breakdown Structure (WBS) diagram and Gantt project schedule chart (`course/planning/wbs.drawio`, `course/planning/gantt.png`) | **A** | **C** | **C** | **R** |
| **`S4-D-05`** | `SKEW-100` | 2026-11-28 | Behavioral models: Sequence diagram, finding state transitions, and ethics analysis (`course/diagrams/sequence-scan.puml`, `course/diagrams/state-finding.puml`, `course/report/05c-sequence.md`, `course/report/07-ethics.md`) | **R** / **A** | **C** | **C** | — |
| **`S4-A-05`** | `SKEW-101` | 2026-11-28 | Data dictionary defining all DFD data flows, datastores, and Pydantic core models (`course/report/05b-data-dictionary.md`) | **A** | **R** | **C** | **C** |
| **`S4-B-05`** | `SKEW-102` | 2026-11-28 | System architecture & deployment diagram, container topology, and scalability analysis (`course/diagrams/architecture.drawio`, `course/report/05d-architecture.md`) | **A** | **C** | **R** | **C** |
| **`S4-E-05`** | `SKEW-103` | 2026-11-28 | Tooling, collaboration evidence, repository metrics, and individual contribution records (`course/report/06-tools.md`, `course/evidence/`) | **A** | **C** | **C** | **R** |
| **`S5-A-05`** | `SKEW-105` | 2026-11-29 | Cross-deliverable consistency audit: requirements vs. DFDs vs. design models (`course/report/`) | **A** | **R** | **C** | **C** |
| **`S5-E-05`** | `SKEW-107` | 2026-11-29 | CCA oral examination presentation slide deck and PDF backup (`course/presentation/`) | **C** *(Speaker)* | **C** *(Speaker)* | **C** *(Speaker)* | **R** / **A** *(Lead)* |
| **`S5-D-05`** | `SKEW-104` | 2026-12-05 | Conclusion, final assembled comprehensive PDF report, and README team documentation (`course/report/08-conclusion.md`, `course/report/writeskew-cca-report.pdf`, `README.md`) | **R** / **A** | **C** | **C** | **C** |
| **`S5-B-05`** | `SKEW-106` | 2026-12-05 | Instructor and external examiner access verification (Jira `SKEW`, GitHub repo, releases) and viva preparation check (`course/README.md`) | **A** | **C** | **R** | **C** |

---

## 5. Course Report Section Ownership

The 8-section CCA report structure maps to individual authors and reviewers as follows:

| Report Section | Section Title & Scope | Primary Author (**R**) | Approver (**A**) | Contributors & Reviewers (**C**) |
|:---:|---|---|---|---|
| **Section 1** | **Introduction & Scope:** Problem statement, objectives, scope boundaries, and stakeholders (`01-introduction.md`) | Rafi (`@Mustaqeem-Rafi`) | Rafi | Tejas, Pawan, Javeria |
| **Section 2** | **Requirements Specification:** Functional (`FR-1`–`FR-27`) & non-functional requirements, requirement trace matrix (`02-requirements.md`) | Rafi (`@Mustaqeem-Rafi`) | Rafi | Tejas (Lane A traceability), Pawan (Lane B traceability) |
| **Section 3** | **Software Process Model:** Scrum adaptation, five-sprint calendar, binary gates, and model comparison justification (`03-process-model.md`, `process-model.png`) | Rafi (`@Mustaqeem-Rafi`) | Rafi | All members |
| **Section 4** | **Project Planning & Scheduling:** WBS decomposition, Gantt chart, project risk register, and RACI responsibility matrix (`course/planning/`) | Pawan (`@Pawanrudupa`), Javeria (`@Javeria-taj`) | Rafi | Tejas |
| **Section 5** | **System Design Models:** DFD Levels 0–2 (`05a`), Data Dictionary (`05b`), Sequence & State diagrams (`05c`), Architecture & Deployment (`05d`) | Tejas (`@theo-73`), Pawan (`@Pawanrudupa`), Rafi (`@Mustaqeem-Rafi`) | Rafi | Javeria |
| **Section 6** | **Tools, Collaboration & Contribution:** Git workflow, Jira tracking, code review evidence, and individual contributions (`06-tools.md`, `evidence/`) | Javeria (`@Javeria-taj`) | Rafi | All members |
| **Section 7** | **Ethics, Safety & Professional Standards:** Responsible disclosure policy, sandbox safety guard, licensing, and ethical testing standards (`07-ethics.md`) | Rafi (`@Mustaqeem-Rafi`) | Rafi | Pawan, Tejas |
| **Section 8** | **Conclusion & Future Directions:** Summary of achievements, technical limitations, version 0.2 roadmap, and references (`08-conclusion.md`) | Rafi (`@Mustaqeem-Rafi`) | Rafi | All members |

---

## 6. Scrum Master Rotation Schedule

To foster shared leadership across the student team, the Scrum Master role rotates weekly ([`scrum/team.yaml`](../../scrum/team.yaml), [`course/report/03-process-model.md`](../report/03-process-model.md)):

| Sprint | Period | Scrum Master | Primary Scrum Responsibilities |
|:---:|:---:|:---:|---|
| **Sprint 0** | 1 Nov 2026 | **Rafi** (`@Mustaqeem-Rafi`) | Team onboarding, contract baseline review (`S0-C-01`), spike results aggregation. |
| **Sprint 1** | 2–6 Nov 2026 | **Tejas** (`@theo-73`) | Facilitate vertical slice standups, Thursday integration, and Sunday gate check. |
| **Sprint 2** | 9–13 Nov 2026 *(Diwali)* | **Pawan** (`@Pawanrudupa`) | Manage festival capacity adjustments, track duplicate creation & lost update delivery. |
| **Sprint 3** | 16–21 Nov 2026 | **Javeria** (`@Javeria-taj`) | Coordinate async couponshop gate, manage first course-doc day deliverables (`21 Nov`). |
| **Sprint 4** | 23–28 Nov 2026 | **Rafi** (`@Mustaqeem-Rafi`) | Oversee MCP server integration, ledger application delivery, and course-doc day 2 (`28 Nov`). |
| **Sprint 5** | 29 Nov – 5 Dec 2026 | **Tejas** (`@theo-73`) | Enforce code freeze (3 Dec 18:00), manage held-out evaluation, coordinate dress rehearsal (5 Dec). |

---

## 7. Cross-References

- **Scrum Team Configuration:** [`scrum/team.yaml`](../../scrum/team.yaml)
- **Course Deliverables Index:** [`course/README.md`](../README.md)
- **Sprint Schedule & Task Specs:** [`scrum/sprints/`](../../scrum/sprints/)
- **Process Model & Justification:** [`course/report/03-process-model.md`](../report/03-process-model.md)
- **Project Risk Register:** [`course/planning/risk-register.md`](risk-register.md)
