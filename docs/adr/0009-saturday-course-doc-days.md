# ADR-0009: Saturday course-doc days

- **Status:** Accepted
- **Date:** 2026-11-14
- **Deciders:** Rafi

## Context
The course (CCA guidelines) asks for a report, design models (DFD Level 0–2, data dictionary, sequence and state diagrams, architecture), a WBS, a Gantt chart, a risk register, an ethics table, contribution evidence and a presentation, due around the 6 Dec demo. Every member already has one product task on every weekday from 16 Nov to 4 Dec, and the plan allows one task per person per day.

## Decision
Add three Saturdays, **21 Nov, 28 Nov and 5 Dec**, as working days (`course_days` in `scrum/team.yaml`; other Saturdays stay off) for course documentation only (about 2 hours each). Sprints 3, 4 and 5 now end on those Saturdays. Each member has one course task on each of those days: 12 tasks, `type: docs`, in the `course/` folder.

Tasks added after the Jira switch carry their own Jira key (`jira:` in the sprint file), because their GitHub issue numbers no longer match the Jira numbers. `scrum.py` adds the key to the PR title.

## Consequences
- No product task moves, and the demo date stays.
- About 2 extra hours per member per week for three weeks.
- 5 Dec is also the dress-rehearsal day (10:00): the course tasks that day start after it.
