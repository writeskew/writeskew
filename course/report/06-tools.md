# 6. Tools, collaboration and contribution evidence

The team used one source of truth for each kind of information ([ADR-0002](../../docs/adr/0002-tracking-github-linear-notion.md), [ADR-0008](../../docs/adr/0008-jira-replaces-linear.md)): the plan lives in the repository, the state of every task lives on GitHub, and Jira is the planning view. This section describes each tool, shows the evidence (figures 6.1 to 6.11, in [`course/evidence/`](../evidence/)), and counts who did what (table 6.1).

## 6.1 The tools

**Jira (planning).** Project `Writeskew`, key `SKEW`, on `smrafi405.atlassian.net`. Each of the 90 product tasks is a Jira task, and `SKEW-<n>` is the same number as GitHub issue `#<n>`. The five lanes are epics, and each of the five sprints is a Jira sprint that runs Monday to the Sunday review. The board has the columns To Do, In Progress, In Review and Done. The Timeline view, built from each task's start and due dates, is the Gantt chart. Every pull request title ends with its Jira key (for example `… [S4-E-03] SKEW-66`), which links the PR to the card. Jira replaced Linear on 12 November 2026 because the course requires it ([ADR-0008](../../docs/adr/0008-jira-replaces-linear.md)); the 12 course-documentation tasks are `SKEW-96` to `SKEW-107` ([`scrum/jira-setup.md`](../../scrum/jira-setup.md)).

**GitHub (code, task state, review).** Repository [`writeskew/writeskew`](https://github.com/writeskew/writeskew). Task specs are YAML files in `scrum/sprints/`, and `scripts/scrum.py` turns them into GitHub issues, one per task. Each task gets its own branch, named after the member and the task (for example `javeria-taj/s4-e-03-report-polish-and-accessibility-audit`), and one pull request. The PR template asks for `Closes #<issue>`, the task ID, the lane, the Jira key, the commands that were run with their real output, and an honest Definition of Done. Merging the PR closes the issue, and a task counts as done when a commit on `main` carries its task ID. Every PR asks for review from the reviewer named for the task in [`scrum/team.yaml`](../../scrum/team.yaml).

**Continuous integration (GitHub Actions).** Every pull request runs eight checks ([`.github/workflows/ci.yml`](../../.github/workflows/ci.yml)): lint, unit tests and the plan check on Python 3.11 and 3.13 (`make check`); the docs site built with `mkdocs --strict`; a clean-machine install check; the GitHub Action on the bookshop app; an end-to-end scan; the week-1 burst gate in Docker; and `pr-links-issue`, which fails a PR whose body does not close an issue. A second workflow ([`release.yml`](../../.github/workflows/release.yml)) builds the package and publishes it to TestPyPI and PyPI.

**Notion (wiki).** Meeting notes, retrospectives, onboarding and discussion of decisions. Decisions themselves are written as ADRs in [`docs/adr/`](../../docs/adr/), and Notion links to them, so a decision has one copy ([ADR-0002](../../docs/adr/0002-tracking-github-linear-notion.md)).

**The AGENTS.md workflow.** Each member works with an AI coding agent that follows [`AGENTS.md`](../../AGENTS.md). The member says "I am <name>. Do today's task." The agent then:

1. starts from a clean, up-to-date `main`;
2. runs `scripts/scrum.py today` to find overdue work first, then today's task;
3. checks the task's dependencies;
4. builds inside the task's paths only, never changing the shared contracts without a "contract change" PR;
5. runs the task's check and `make check`;
6. opens the PR with the filled template.

For design tasks the agent offers two or three options and the designer chooses. The agent never merges, approves or pushes to `main`, and it must never claim a result it did not produce. The plan and the state live in the repository and on GitHub, so the agent needs no Jira access.

## 6.2 Evidence

| Figure | Screenshot | What it shows |
|---|---|---|
| 6.1 | `evidence/jira-board.png` | The Jira board for the current sprint: the four columns, with cards by lane |
| 6.2 | `evidence/jira-backlog.png` | The backlog: the five sprints, and the stretch tasks with no sprint |
| 6.3 | `evidence/jira-timeline.png` | The Timeline view (the Gantt chart), with the lane epics |
| 6.4 | `evidence/jira-sprint-2-burndown.png` | Sprint 2 burndown chart |
| 6.5 | `evidence/jira-sprint-3-burndown.png` | Sprint 3 burndown chart |
| 6.6 | `evidence/jira-sprint-report.png` | A sprint report: completed and not completed issues |
| 6.7 | `evidence/github-repo-home.png` | The repository home page and README |
| 6.8 | `evidence/github-tree.png` | The folder tree (`src/`, `racebench/`, `design/`, `docs/`, `scrum/`, `course/`) |
| 6.9 | `evidence/github-commits.png` | The commit history of `main`: one squash commit per task, each with its task ID |
| 6.10 | `evidence/github-reviewed-pr.png` | A reviewed pull request: the template, the review, `Closes #…` |
| 6.11 | `evidence/github-ci-checks.png` | The eight CI checks of one pull request, all passing |

How to take each screenshot, and its caption, is in [`course/evidence/README.md`](../evidence/README.md).

![Figure 6.1 — The Jira board for Sprint 5](../evidence/jira-board.png)

*Figure 6.1 — The Jira board for Sprint 5: To Do, In Progress, In Review and Done, with one card per task.*

![Figure 6.2 — The backlog](../evidence/jira-backlog.png)

*Figure 6.2 — The backlog: five sprints, and the stretch tasks that have no sprint.*

![Figure 6.3 — The Timeline view](../evidence/jira-timeline.png)

*Figure 6.3 — The Timeline view: the Gantt chart, built from each task's start and due dates.*

![Figure 6.4 — Sprint 2 burndown](../evidence/jira-sprint-2-burndown.png)

*Figure 6.4 — Sprint 2 burndown.*

![Figure 6.5 — Sprint 3 burndown](../evidence/jira-sprint-3-burndown.png)

*Figure 6.5 — Sprint 3 burndown.*

![Figure 6.6 — Sprint 3 report](../evidence/jira-sprint-report.png)

*Figure 6.6 — Sprint 3 report: what was completed and what moved on.*

![Figure 6.7 — The repository home page](../evidence/github-repo-home.png)

*Figure 6.7 — The repository home page.*

![Figure 6.8 — The folder tree](../evidence/github-tree.png)

*Figure 6.8 — The folder tree: the tool, the benchmark, design, docs, the plan and the course files.*

![Figure 6.9 — The history of main](../evidence/github-commits.png)

*Figure 6.9 — The history of `main` in late November: one squash-merged commit per task, with its task ID.*

![Figure 6.10 — A reviewed pull request](../evidence/github-reviewed-pr.png)

*Figure 6.10 — A reviewed pull request.*

![Figure 6.11 — The eight CI checks on a pull request](../evidence/github-ci-checks.png)

*Figure 6.11 — The eight CI checks on a pull request, all passing.*

## 6.3 Contribution

Table 6.1. Contribution by member. GitHub PR and review counts were taken from the GitHub API on 5 December 2026 (`gh pr list` and GraphQL `reviews`). Tasks are counted from `scrum/sprints/*.yaml` (scheduled + stretch) and commits on `origin/main` that carry the task ID (done), which is the rule `scripts/scrum.py` uses for task status.

| Member | GitHub | Lanes | Tasks planned | Tasks done | PRs opened | PRs merged | Reviews given |
|---|---|---|---|---|---|---|---|
| Shaik Mohammed Mustaqeem Rafi | `Mustaqeem-Rafi` | C Execution and oracle, D Output and agents | 28 (26 + 2 stretch) | 28 | 43 | 42 | 81 (on 74 PRs) |
| Tejas | `theo-73` | A Discovery | 26 (24 + 2 stretch) | 26 | 27 | 26 | 3 |
| Pawan | `Pawanrudupa` | B Sandbox, CI and RaceBench | 25 (24 + 1 stretch) | 23 | 25 | 25 | 0 |
| Javeria Taj | `Javeria-taj` | E Experience | 23 (23 + 0 stretch) | 22 | 26 | 26 | 1 |
| **Team** | | | **102 (97 + 5 stretch)** | **99** | **121** | **119** | **85** |

- "Reviews given" counts formal GitHub reviews (approve, comment or request changes) on other members' PRs (excluding automated bot reviews). Comments without a review are not counted.
- "Tasks done" counts commits carrying `[<task id>]` merged on `origin/main` as of 5 December 2026 (all 102 Sprint 0–5 task issues are closed on GitHub; the remaining three tasks were merged under follow-up/earlier PR titles).
- **Jira numbers:** live Sprint board, timeline, and sprint reports are hosted on Jira (`SKEW`, board 1); `scripts/scrum.py` and GitHub remain the canonical task-state record ([`scrum/jira-setup.md`](../../scrum/jira-setup.md)).

## 6.4 Links

- Jira board: [https://smrafi405.atlassian.net/jira/software/projects/SKEW/boards/1](https://smrafi405.atlassian.net/jira/software/projects/SKEW/boards/1)
- Repository: [https://github.com/writeskew/writeskew](https://github.com/writeskew/writeskew)
