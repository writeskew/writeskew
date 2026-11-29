# 6. Tools, collaboration and contribution evidence

The team used one source of truth for each kind of information ([ADR-0002](../../docs/adr/0002-tracking-github-linear-notion.md), [ADR-0008](../../docs/adr/0008-jira-replaces-linear.md)): the plan lives in the repository, the state of every task lives on GitHub, and Jira is the planning view. This section describes each tool, shows the evidence (figures 6.1 to 6.10, in [`course/evidence/`](../evidence/)), and counts who did what (table 6.1).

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

## 6.3 Contribution

Table 6.1. Contribution by member. GitHub counts were taken from the GitHub API on 26 November 2026 at 09:40 UTC. Tasks are counted from `scrum/sprints/*.yaml` (planned) and the commits on `main` that carry the task ID (done), which is the rule `scripts/scrum.py` uses for task status.

| Member | GitHub | Lanes | Tasks planned | Tasks done | PRs opened | PRs merged | Reviews given |
|---|---|---|---|---|---|---|---|
| Shaik Mohammed Mustaqeem Rafi | `Mustaqeem-Rafi` | C Execution and oracle, D Output and agents | 26 | 18 | 31 | 31 | 55 (on 48 PRs) |
| Tejas | `theo-73` | A Discovery | 24 | 16 | 17 | 16 | 3 |
| Pawan | `Pawanrudupa` | B Sandbox, CI and RaceBench | 24 | 18 | 22 | 21 | 0 |
| Javeria Taj | `Javeria-taj` | E Experience | 23 | 14 | 16 | 14 | 1 |
| **Team** | | | **97** | **66** | **86** | **82** | **59** |

- "Reviews given" counts formal GitHub reviews (approve, comment or request changes) on other members' PRs. Comments without a review are not counted.
- "Tasks done" counts tasks merged by 26 November. Sprint 5 runs until 6 December.
- **Jira numbers are still to be added** (issues completed per assignee, from the Jira sprint reports): see [`course/evidence/README.md`](../evidence/README.md).

<!-- How the numbers were made (re-run before the final PDF, S5-D-05):
     gh pr list --state all --limit 1000 --json number,state,author     (PRs opened and merged per author)
     gh api graphql ... pullRequests { reviews { author state } }       (reviews on PRs by someone else)
     tasks: scrum/sprints/*.yaml owner + "[<task id>]" in `git log origin/main --format=%s` -->

## 6.4 Links

- Jira board: `https://smrafi405.atlassian.net/jira/software/projects/SKEW/boards` (the site and project key are in [`scrum/jira-setup.md`](../../scrum/jira-setup.md); check the board number before the PDF is assembled)
- Repository: [https://github.com/writeskew/writeskew](https://github.com/writeskew/writeskew)
