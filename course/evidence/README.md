# Evidence screenshots (S4-E-05)

Screenshots for report section 6 ([`../report/06-tools.md`](../report/06-tools.md)). Take them in a desktop browser at **1440 × 900, 100% zoom, light theme**, so the text stays readable when the report is printed at A4 width. Crop to the content, not the whole screen. Save as PNG with the file name below.

**Taken on 3 December 2026** (logged out, so nothing personal is on screen): the five `github-*.png`. **Still to take:** the six `jira-*.png`. They need a Jira login. The repository is public, so crop out email addresses and anything about a bug in someone else's project.

| File | Where to go | What must be visible | Caption (paste under the figure) |
|---|---|---|---|
| `jira-board.png` | Jira → Writeskew → Board, the active sprint | The four columns and cards from more than one lane | Figure 6.1. The Jira board for Sprint 5: To Do, In Progress, In Review and Done, with one card per task. |
| `jira-backlog.png` | Jira → Backlog | Sprint 1 to 5 headers, and the backlog with the stretch tasks | Figure 6.2. The backlog: five sprints, and the stretch tasks that have no sprint. |
| `jira-timeline.png` | Jira → Timeline, zoom to months | The five lane epics as bars, from November to 6 December | Figure 6.3. The Timeline view: the Gantt chart, built from each task's start and due dates. |
| `jira-sprint-2-burndown.png` | Jira → Reports → Burndown chart → Sprint 2 | The whole chart with its date axis | Figure 6.4. Sprint 2 burndown. |
| `jira-sprint-3-burndown.png` | Jira → Reports → Burndown chart → Sprint 3 | The same, for Sprint 3 | Figure 6.5. Sprint 3 burndown. |
| `jira-sprint-report.png` | Jira → Reports → Sprint report → Sprint 3 | Completed and not-completed issues | Figure 6.6. Sprint 3 report: what was completed and what moved on. |
| `github-repo-home.png` | github.com/writeskew/writeskew | The file list and the top of the README with the lockup | Figure 6.7. The repository home page. |
| `github-tree.png` | The repository, with the folders `src/writeskew/`, `racebench/`, `design/`, `docs/`, `scrum/`, `course/` visible (expand them in the file tree) | The folder structure | Figure 6.8. The folder tree: the tool, the benchmark, design, docs, the plan and the course files. |
| `github-commits.png` | Commits on `main`, until 28 November | Commits with their task IDs | Figure 6.9. The history of `main` in late November: one squash-merged commit per task, with its task ID. |
| `github-reviewed-pr.png` | A merged PR with a review, for example #188 or #179 | The template (Closes #…, task, lane, Jira), and the review | Figure 6.10. A reviewed pull request. |
| `github-ci-checks.png` | The Checks list of the same PR | All eight checks with their green marks | Figure 6.11. The eight CI checks on a pull request, all passing. |

Still to add to table 6.1: **issues completed per assignee in Jira**, from the sprint reports (Jira → Reports → Sprint report, one per sprint). Add a column "Jira issues done" with the total per member, and the date you counted.
