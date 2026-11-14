# Jira setup

**Status, 12 Nov 2026:** done. Jira replaced Linear as the planning tool ([ADR-0008](../docs/adr/0008-jira-replaces-linear.md)). Site `smrafi405.atlassian.net`, project `Writeskew` (key `SKEW`, team-managed Scrum), board 1. **Still to do:** install GitHub for Jira (§4), the automation rule (§5), invite the team and the course instructor (§1), disconnect and archive Linear (§6).

Jira is the planning view: sprints, board, timeline, burndown. GitHub stays the source of task state, and the repo YAML stays the source of task specs. If Jira and GitHub disagree, GitHub is right. Agents never need Jira.

## 1. People

- Invite Tejas, Pawan, Javeria and the course instructor (Jira Free allows 10 users).
- When a member joins, assign their issues: filter by label `owner:<name>`, select all, set the assignee. Rafi's issues are assigned already.

## 2. What is in the project

| Jira | Comes from |
|---|---|
| `SKEW-1` … `SKEW-90` (Task) | The 90 tasks. **`SKEW-<n>` is GitHub issue `#<n>`**, so `scrum/issue-map.json` gives both numbers |
| `SKEW-91` … `SKEW-95` (Epic) | Lanes A to E. Each task has its lane epic as parent |
| Sprint 1 … Sprint 5 | `scrum/sprints/sprint-1..5.yaml`. Sprint 0 (kickoff) is inside Sprint 1. Each sprint runs Monday to the Sunday review |
| Start date, Due date | `start` and `due` of the task. The Timeline view is the Gantt chart |
| Labels `lane:*`, `sprint:*`, `size:*`, `type:*`, `owner:*`, `stretch` | The same labels as GitHub, plus `owner:*` |
| Backlog (no sprint, no dates) | The 5 stretch tasks (ADR-0005) |
| `SKEW-96` … `SKEW-107` | The 12 course-doc tasks (ADR-0009). Their GitHub numbers differ, so each has `jira:` in its sprint file and `scrum.py` puts that key in the PR title |

Each Jira description holds only the task ID, owner, lane, size, dependencies and the GitHub link. The spec stays in the GitHub issue and the YAML, so there is one copy to keep correct.

## 3. Workflow

Columns: To Do → In Progress → In Review → Done.

- Start a task: move the card to In Progress.
- Open the PR: move it to In Review.
- Merge: the card goes to Done (§5), or move it by hand.

## 4. Connect GitHub

- Jira → Apps → Explore more apps → **GitHub for Jira** (by Atlassian) → install → connect the `writeskew` organization → select repo `writeskew/writeskew`.
- Jira links a PR to an issue when the PR title, the branch name or a commit message contains the issue key. Our rule: **the PR title ends with the Jira key**, for example `feat(engine): The timeline [S2-C-03] SKEW-33`. PRs are squash-merged with the PR title as the commit subject, so the commit on `main` carries the key too.
- The key for a task is `SKEW-<GitHub issue number>`. `scripts/scrum.py today` prints the issue number.
- Branch names do not change. `Closes #<n>` in the PR body does not change: it closes the GitHub issue, and CI still requires it.

## 5. Automation (one rule only)

Jira Free allows 100 rule runs each month. Use them for one rule:

- Project settings → Automation → Create rule: **When** pull request merged → **Then** transition the issue to Done.

Members move cards to In Progress and In Review by hand.

## 6. Linear and Notion

- Linear: disconnect the GitHub Issues sync first (Linear → Settings → Integrations → GitHub), then archive the workspace. While the sync is on, a change in Linear can change a GitHub issue.
- Notion: keeps meeting notes and retros. Task status lives in Jira and GitHub, not in the Notion task database.

## 7. For the course

- Board, backlog and Timeline (Gantt) screenshots go in the report. Reports → Burndown chart and Sprint report give the sprint evidence.
- Sprint 1 was closed in Jira on 12 Nov with all 22 issues Done, so its burndown is not meaningful. Use `scrum/reports/sprint-1.md` and the merged PRs as the Sprint 1 evidence. The Sprint 2 burndown starts on 12 Nov.
- Check that the instructor can open the board before you submit its URL.
