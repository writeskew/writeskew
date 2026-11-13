# ADR-0008: Jira replaces Linear as the planning tool

- **Status:** Accepted
- **Date:** 2026-11-12
- **Deciders:** Rafi
- **Supersedes:** the Linear part of [ADR-0002](0002-tracking-github-linear-notion.md)

## Context
The Software Engineering course now requires Jira for project planning and tracking. ADR-0002 chose Linear for that role. Development started on 1 Nov, so the change happens during Sprint 2 and must not disturb the daily workflow.

## Decision
We will use **Jira** (project key `SKEW`) where ADR-0002 says Linear. Everything else in ADR-0002 stays:

- The repo YAML is the plan.
- GitHub Issues hold the task state. A PR closes its issue with `Closes #<n>`.
- Jira is the planning view: sprints, board, timeline, burndown.
- An AI agent reads the plan from the repo and the state from GitHub. It never needs Jira.

Details:

- Jira issue `SKEW-<n>` is GitHub issue `#<n>` for the 90 task issues, so no second map file is necessary.
- The PR title ends with the Jira key (`… [S2-C-03] SKEW-33`). The GitHub for Jira app links the PR and the squash commit to the issue.
- Lanes are epics. Sprints 1 to 5 match the sprint files; Sprint 0 is inside Sprint 1. Stretch tasks stay in the backlog.
- One automation rule only (PR merged → Done), because Jira Free allows 100 rule runs each month.
- Linear is disconnected from GitHub and archived.

## Consequences
- Branch names, task IDs, labels, `scripts/scrum.py` and CI do not change.
- The Jira key `SKEW-<n>` and the old Linear ID `SKEW-<n+4>` are different numbers for the same task. Old Linear links are not valid.
- Jira statuses for work that is not merged (In Progress, In Review) are set by hand. They can be out of date; GitHub is right.
- Tasks added later get a Jira key that does not match their GitHub number. Put the key in the task's GitHub issue when that happens.
- The Sprint 1 burndown in Jira is empty, because the sprint was entered after it ended.

Setup steps: [`scrum/jira-setup.md`](../../scrum/jira-setup.md).
