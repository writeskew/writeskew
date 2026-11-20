# writeskew — Course Deliverables (CCA)

Continuous Comprehensive Assessment (CCA) documentation for **writeskew** v0.1, developed alongside the five-sprint product schedule ([ADR-0009](../docs/adr/0009-saturday-course-doc-days.md)).

## Folder Layout

| Directory | Purpose | Primary Owners |
|---|---|---|
| [`requirements/`](requirements/) | Requirement index and links to the SRS ([docs/PRD.md](../docs/PRD.md)) and problem statement ([docs/problem-statement.md](../docs/problem-statement.md)) | Rafi (Lane D), Tejas (Lane A) |
| `planning/` | Risk register, responsibility matrix, Work Breakdown Structure (`.drawio` / `.png`), and Gantt chart | Pawan (Lane B), Javeria (Lane E) |
| [`diagrams/`](diagrams/) | Process, data-flow, sequence, state, and architecture models (`.drawio` or `.puml` source + `.png` export side by side) | Rafi, Tejas, Pawan |
| [`report/`](report/) | CCA report sections 1–8 in Markdown and final assembled PDF (`writeskew-cca-report.pdf`) | All (assembled by Rafi) |
| `presentation/` | CCA oral-demonstration slide deck and PDF backup (every member presents a section) | Javeria (Lane E) + All |
| `evidence/` | Jira board, backlog, timeline, burndown, and GitHub repository/PR/CI screenshots | Javeria (Lane E) |

## CCA Guidelines & Conventions

1. **Single source of truth — link, do not duplicate.** Product specifications stay in [docs/PRD.md](../docs/PRD.md), [docs/architecture.md](../docs/architecture.md), [docs/adr/](../docs/adr/), and [scrum/sprints/](../scrum/sprints/). Course files link to them rather than copying large blocks of text.
2. **Diagram format.** Architecture, process, WBS, and data-flow diagrams use diagrams.net (`.drawio`); behavioural models use PlantUML (`.puml`). Every diagram lives in `course/diagrams/` (or `course/planning/` for WBS/Gantt) with a readable `.png` export next to the source file.
3. **Visual consistency.** Diagrams follow the **Overprint** brand palette and rules in [design/tokens.css](../design/tokens.css) and [design/brand.md](../design/brand.md). Always write `writeskew` in lowercase.
4. **Report structure (8 sections).** Report prose goes in `course/report/` as one Markdown file per section (or sub-section for Section 5 design models), with numbered figures and tables ready for assembly into `course/report/writeskew-cca-report.pdf` (`S5-D-05`):
   - **Section 1:** Introduction, problem statement, objectives, scope, assumptions, stakeholders (`01-introduction.md`)
   - **Section 2:** Functional and non-functional requirements with task traceability (`02-requirements.md`)
   - **Section 3:** Software process model and justification (`03-process-model.md`)
   - **Section 4:** Project planning — WBS, Gantt chart, risk register, responsibility matrix (`course/planning/`)
   - **Section 5:** System design models — DFDs (`05a-dfd.md`), data dictionary (`05b-data-dictionary.md`), sequence & state transitions (`05c-sequence.md`), architecture & deployment (`05d-architecture.md`)
   - **Section 6:** Tools, collaboration, and contribution evidence (`06-tools.md`, `course/evidence/`)
   - **Section 7:** Ethics, safety, licensing, and professional responsibility (`07-ethics.md`)
   - **Section 8:** Conclusion, limitations, and references (`08-conclusion.md`)
5. **Oral demonstration coverage.** The presentation in `course/presentation/` covers: problem and scope, process model, project plan and Jira tracking, DFDs, sequence and state diagrams, architecture, GitHub workflow & contribution evidence, ethics, and the live product walkthrough.

## Deliverables & Ownership

All 12 CCA tasks run on dedicated course-documentation days ([ADR-0009](../docs/adr/0009-saturday-course-doc-days.md)): Saturday 21 Nov, Saturday 28 Nov, Sunday 29 Nov, and Saturday 5 Dec 2026.

| Task ID | Jira | Date | Owner | Deliverable | Target Paths |
|---|---|---|---|---|---|
| `S3-D-03` | `SKEW-96` | 2026-11-21 | Rafi | CCA folder setup + Report sections 1–3 + Process model diagram | `course/README.md`, `course/report/01-introduction.md`, `course/report/02-requirements.md`, `course/report/03-process-model.md`, `course/diagrams/process-model.drawio` |
| `S3-A-05` | `SKEW-97` | 2026-11-21 | Tejas | DFD Level 0, 1, and 2 + balancing table | `course/diagrams/dfd-level-{0,1,2}.drawio`, `course/report/05a-dfd.md` |
| `S3-B-04` | `SKEW-98` | 2026-11-21 | Pawan | Risk register and RACI responsibility matrix | `course/planning/risk-register.md`, `course/planning/responsibility-matrix.md` |
| `S3-E-04` | `SKEW-99` | 2026-11-21 | Javeria | WBS diagram and Gantt chart | `course/planning/wbs.drawio`, `course/planning/gantt.png` |
| `S4-D-05` | `SKEW-100` | 2026-11-28 | Rafi | Sequence diagram, state transitions, and ethics table | `course/diagrams/sequence-scan.puml`, `course/diagrams/state-finding.puml`, `course/report/05c-sequence.md`, `course/report/07-ethics.md` |
| `S4-A-05` | `SKEW-101` | 2026-11-28 | Tejas | Data dictionary for all DFD flows, stores, and core models | `course/report/05b-data-dictionary.md` |
| `S4-B-05` | `SKEW-102` | 2026-11-28 | Pawan | Architecture and deployment diagram + scalability notes | `course/diagrams/architecture.drawio`, `course/report/05d-architecture.md` |
| `S4-E-05` | `SKEW-103` | 2026-11-28 | Javeria | Tools, collaboration, screenshots, and contribution table | `course/report/06-tools.md`, `course/evidence/` |
| `S5-A-05` | `SKEW-105` | 2026-11-29 | Tejas | Consistency review across requirements, DFDs, and design | `course/report/` |
| `S5-E-05` | `SKEW-107` | 2026-11-29 | Javeria | CCA presentation slides (every member speaks) + PDF backup | `course/presentation/` |
| `S5-D-05` | `SKEW-104` | 2026-12-05 | Rafi | Conclusion, assembled PDF report, and README team section | `course/report/08-conclusion.md`, `course/report/writeskew-cca-report.pdf`, `README.md` |
| `S5-B-05` | `SKEW-106` | 2026-12-05 | Pawan | Instructor access check (Jira, GitHub) and viva prep | `course/README.md` |

## Related Project Records

- **Software Requirements Specification (PRD):** [docs/PRD.md](../docs/PRD.md)
- **Problem Statement:** [docs/problem-statement.md](../docs/problem-statement.md)
- **Architecture & Contracts:** [docs/architecture.md](../docs/architecture.md), [src/writeskew/core/models.py](../src/writeskew/core/models.py)
- **Architecture Decision Records:** [docs/adr/](../docs/adr/)
- **Scrum Plan & Calendar:** [scrum/README.md](../scrum/README.md), [scrum/CALENDAR.md](../scrum/CALENDAR.md), [scrum/sprints.md](../scrum/sprints.md)
- **Jira & Issue Setup:** [scrum/jira-setup.md](../scrum/jira-setup.md) (`smrafi405.atlassian.net`, project `SKEW`)
- **Repository:** [github.com/writeskew/writeskew](https://github.com/writeskew/writeskew)
