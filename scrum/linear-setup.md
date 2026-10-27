# Linear setup (after the GitHub issues exist)

**Status, 27 Oct 2026:** done — workspace `linear.app/writeskew`, team `writeskew` (key `SKEW`, IST), T-shirt estimates, 1-week cycles from Mon 2 Nov (6 auto-created, auto-add started/completed issues on, active issues off), project "v0.1.0 race bugs" (1 Nov → 6 Dec, lead Rafi, Gate 1–5 milestones). **Still to do:** invite the team (§1), connect GitHub Issues sync (§4), views (§5). The 4 onboarding sample issues from Linear can be deleted.

Linear is the planning view: cycles, burndown, velocity. GitHub stays the source of task state, and the repo YAML stays the source of task specs ([ADR-0002](../docs/adr/0002-tracking-github-linear-notion.md)). Agents never need Linear.

## 1. Workspace and team

- Workspace: `writeskew`. Invite the three teammates.
- One team: **writeskew**, key **`SKEW`** (not `WS`: `WS-001` is a finding ID in the tool).
- Workflow states: Backlog → Todo → In Progress → In Review → Done, plus Canceled.

## 2. Cycles = sprints

- Team settings → Cycles: on, **1 week**, starting **Monday 2 November 2026**, no cooldown.
- Sprint 0 (Sunday 1 November) is too short for a cycle: leave its 4 issues out of cycles, or put them in Cycle 1.
- Auto-add active issues to the current cycle: off. Assign each issue to its cycle by the sprint label (bulk-select by label `sprint:N` → set cycle).

## 3. Projects = releases

- Project **v0.1.0 race bugs**, target date 6 Dec 2026. Add project milestones: Gate 1 (6 Nov), Gate 2 (13 Nov), Gate 3 (20 Nov), Gate 4 (27 Nov), Gate 5 (4 Dec).
- Later projects: v0.2, Capacity module, v1.0 suite (see docs/ROADMAP.md).

## 4. Connect GitHub

- Settings → Integrations → GitHub: connect the `writeskew` org, repo `writeskew/writeskew`.
- **GitHub Issues sync**: on, for the writeskew team, two-way. The 90 task issues come in with their labels and assignees, and new public issues from outside contributors land in Triage.
- PR automation: PR opened → In Review; PR merged → Done. Linear also links PRs whose branch or title contains the Linear ID, but our PRs carry the **task ID** and `Closes #<github issue>`, which is enough: closing the GitHub issue syncs Done to Linear.
- Labels: map `lane:*`, `sprint:*`, `size:*`, `stretch` as Linear labels (the sync creates them).
- Estimates: T-shirt sizes (S, M, L) to match `size:*`.

## 5. Views to create

- **My day**: assigned to me, current cycle, not Done, sorted by due date.
- **Board by lane**: current cycle, grouped by `lane:*` label.
- **Blocked**: issues whose description mentions an open dependency (manual "Blocked" label).

## 6. Weekly

- Sunday review: Linear cycle report (burndown, scope change) goes into `scrum/reports/sprint-N.md` next to `scripts/scrum.py report`.
- Product Owner posts a Linear project update each Sunday: gate PASS/FAIL, what changed.
