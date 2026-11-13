# How we work

Four people, five one-week sprints, one demo on **Sunday 6 December 2026**. This page is the working agreement. The plan is in [`sprints/`](sprints/), the day-by-day view is in [`CALENDAR.md`](CALENDAR.md), and your own list is in [`members/`](members/).

## The team

| Person | GitHub | Lanes | Also |
|---|---|---|---|
| Rafi | @Mustaqeem-Rafi | C Execution and oracle · D Output and agents | Product Owner, org owner, releases |
| Tejas | @theo-73 | A Discovery | |
| Pawan | @Pawanrudupa | B Sandbox, CI and RaceBench | Writes the held-out set (private) |
| Javeria | @Javeria-taj | E Experience: design, report UI, landing page, docs site, demo | |

**Why lanes:** each person owns one part for the whole project, so they understand it deeply. **Why every sprint touches every lane:** each week has one goal (a "gate") that needs everyone's part, so nobody waits and everybody knows what the others are doing. Lanes do not wait for each other because they build against the contracts in `src/writeskew/core/` and the fixtures in `tests/fixtures/` ([ADR-0004](../docs/adr/0004-contracts-first-lanes.md)).

## Roles

- **Product Owner (Rafi):** owns the backlog (`scrum/sprints/*.yaml`) and the PRD, accepts or rejects work at the review, decides scope cuts.
- **Scrum Master (changes every sprint, see `team.yaml`):** runs the meetings, watches the standup thread for blockers, and makes sure blocked people get help the same day. Writes the sprint report draft with `scripts/scrum.py report`.
- **Developers:** everyone, including Rafi and Javeria.

## A normal day (about 2 hours, Monday to Friday)

1. Open your AI coding agent in the repo and say: **"I am <your name>. Do today's task."** The agent follows [`AGENTS.md`](../AGENTS.md): it finds your task, creates the branch, does the work with you, runs `make check`, and opens a PR that closes the issue. Without an agent: `make today WHO=<you>`, then follow the issue.
2. **Stay in the loop.** You are responsible for what the agent writes. Read the diff before the PR goes up.
3. **Review one PR from another lane** (your name is on it through CODEOWNERS or the task's reviewer). Reviews come before your own new work: a PR waiting a day blocks someone.
4. **Post the standup** in the team channel by 21:00 IST (the agent drafts it; template in [`templates/standup.md`](templates/standup.md)): done · next · blocked.

If your task depends on another task that is not merged yet, build against the fixture or a fake (every task says which), open your PR as a **draft**, and say so in the standup. Never sit idle: if you are truly blocked, take the oldest unreviewed PR, then a stretch task (ask Rafi).

## The week

| When | What | Who | Length |
|---|---|---|---|
| Sunday 18:00 (except Diwali, see below) | Review: demo the gate, PASS or FAIL. Retro. Next sprint planning | All | 45 min |
| Monday 20:00 | Planning check: anything changed since Sunday? | All | 20 min |
| Thursday 20:00 | **Integration:** run the real tool together on RaceBench, fix the seams | All | 60 min |
| Every day | Written standup by 21:00 | All | 3 lines |

Sprint 1's review is on **Friday 6 November** because of the Diwali weekend. Sprint 2 (9–13 Nov) has 1-hour tasks on Monday and Tuesday.

**The gate is binary.** At the review we run the gate commands from the sprint file. If it fails, the next sprint starts by finishing it, and the Product Owner moves the lowest-priority task of the new sprint to the stretch pool. We do not quietly move the line.

## Kickoff (Sunday 1 November, 11:00, 90 minutes)

1. 10 min: the problem and the PRD in one picture (Rafi).
2. 20 min: architecture and lanes (`docs/architecture.md`).
3. 30 min: contracts, model by model (`core/models.py`, `core/interfaces.py`). Each lane owner: "can I build my Sprint 1 tasks against this and the fixtures?" Changes are made by Rafi in S0-C-01.
4. 15 min: this page. Agree or change the working agreement.
5. 15 min: Sprint 1 walk-through: each person reads their 5 tasks out loud and names their dependencies.

## Pull requests

- **One task, one PR, one issue closed.** The PR body says `Closes #<issue>` (CI fails without it). The PR title is the one in the issue, ending with `[<task id>]`.
- Squash merge only, after a green CI and one approval from **outside your lane**. Never merge your own PR. Never push to `main`.
- The squash commit keeps the `[<task id>]` in its subject. That is how `scripts/scrum.py` knows a task is done, even without `gh`.
- Contract changes (`src/writeskew/core/`, `tests/fixtures/`): title contains "contract change"; every affected lane owner approves; fixtures regenerated in the same PR.

## Definition of Ready (a task can start)

- It has a goal, steps, acceptance criteria with checkboxes, and a check command.
- Its dependencies are merged, or it says which fixture or fake to use instead.
- It fits in its days at about 2 hours a day.

## Definition of Done (a task is finished)

- Every acceptance criterion is met, and the check command passes.
- `make check` is green locally and in CI.
- Tests cover the new behaviour.
- The RaceBench clean twins still give 0 findings (from Sprint 1 on).
- A CHANGELOG line under "Unreleased" (skip for docs-only).
- Reviewed by another lane and merged. The issue is closed by the merge.

## Tools: what lives where ([ADR-0002](../docs/adr/0002-tracking-github-linear-notion.md), [ADR-0008](../docs/adr/0008-jira-replaces-linear.md))

| | Where | Notes |
|---|---|---|
| The plan (task specs, dates, owners) | `scrum/sprints/*.yaml` | Change by PR. `make scrum-check` validates it |
| Task state | GitHub Issues | Created by `scripts/scrum.py github issues --apply`; closed by PRs |
| Sprints, board, timeline, burndown | Jira project `SKEW` (`SKEW-<n>` is GitHub issue `#<n>`) + GitHub milestones | See [`jira-setup.md`](jira-setup.md) |
| Meeting notes, retros, standup archive | Notion | Links go in the sprint report |
| Decisions | `docs/adr/` | Use the template |
| Sprint reports | `scrum/reports/sprint-<n>.md` | `scripts/scrum.py report --sprint <n>` |

## Software engineering records (for the course)

| Artifact | Where |
|---|---|
| Requirements (SRS) | [docs/PRD.md](../docs/PRD.md) |
| Traceability: requirement → task → issue → PR → test | `fr:` on each task in `sprints/*.yaml`; issue titles carry the task ID; PR titles carry it; tests live next to the code the task names |
| Architecture and design decisions | [docs/architecture.md](../docs/architecture.md), [docs/adr/](../docs/adr/) |
| Risk register | PRD, "Risks and mitigations" |
| Test strategy | Unit tests per lane, contract tests on fixtures, Docker/e2e tests on RaceBench, held-out measurement (PRD success metrics) |
| Process | This page; sprint reports; Jira board, timeline and burndown |

## Safety rules for everyone (and every agent)

- Never point writeskew, a script, or a burst at a server or database you do not own. Real-world apps: **local copies only**.
- Never post a race bug found in someone else's project in public. Follow [SECURITY.md](../SECURITY.md).
- The held-out RaceBench repo is Pawan's. Tejas and Rafi do not open it before the S5 measurement.
- No real personal data, no secrets in the repo.
