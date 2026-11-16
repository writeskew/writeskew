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

## Update 2026-11-16: a fourth course day, Sunday 29 Nov
Five Dec had four course tasks and the 10:00 dress rehearsal on the same day. Rafi moved two of the tasks.

- `course_days` now also has **2026-11-29** (a Sunday).
- **S5-A-05** (Tejas, consistency review) and **S5-E-05** (Javeria, CCA slides) move from 5 Dec to 29 Nov. They now come before the rehearsal. The review now comes before Rafi assembles the PDF.
- **S5-D-05** (Rafi, PDF) and **S5-B-05** (Pawan, access check and viva prep) stay on 5 Dec, after the rehearsal.
- Sprint 5 now starts on Sun 29 Nov (it was Mon 30 Nov). `scrum.py check` rejects a task that is dated before its sprint starts.
- Rafi and Pawan have no course task on 29 Nov. The Sprint 4 review and retro (18:00, 45 min) is on the same day.
