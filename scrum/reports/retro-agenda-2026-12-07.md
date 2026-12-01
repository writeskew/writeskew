# Project Retrospective Agenda — 7 December 2026

- **When:** Monday 7 December 2026, `18:00–19:00 IST` (60 minutes)
- **Facilitator:** Rafi (`Mustaqeem-Rafi`)
- **Attendees:** Rafi, Tejas (`theo-73`), Pawan (`Pawanrudupa`), Javeria (`Javeria-taj`)

---

## Agenda

| Time | Topic | Owner | Notes |
|---|---|---|---|
| `18:00–18:10` (10 min) | **6 December demo & `v0.1.0` release debrief** | Rafi / All | What went smoothly on stage, backup clip usage, clean-machine install feedback, and any post-demo questions. |
| `18:10–18:25` (15 min) | **What went well** | All | Celebrate wins: `0` clean false alarms across public & held-out twins, `100%` attribution & stability, `104.27s` autonomous MCP agent loop, single-file offline HTML report, and `S4`/`S5` docs/slides. |
| `18:25–18:40` (15 min) | **What to change & root causes** | All | Review process friction: CLI stub test breakage (`#219` vs `#220`), README formatting check before merge (`#223`), release infra prep (`writeskew/disclosures`, public Pages & tag rulesets before freeze), and held-out misses (`limit_overrun` 1/2, `duplicate_creation` 1/2). |
| `18:40–18:55` (15 min) | **`v0.2` backlog triage** | Rafi / All | Triage open issues `#200` (`[app] service` override), `#201` (SQLAlchemy `< 2.0` warning), `#202` (`doctor` `NOT_PROVEN` details), `#203` (`0 routes passed` wording + phase timing), `#204` (`.writeskew/trace/` rotation), plus `v0.2` deterministic replay (`FR-25`), raw DBAPI hooks, background-worker tracing, and fresh held-out batch 2. |
| `18:55–19:00` (5 min) | **Action items & next milestone owners** | Rafi | Confirm owners and dates for `v0.1.1` hotfixes (if any) and `v0.2` kickoff. |
