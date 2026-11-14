#!/usr/bin/env python3
"""writeskew Scrum tool: the plan lives in scrum/*.yaml, the state lives on GitHub.

    python scripts/scrum.py today --member tejas            # what do I do today?
    python scripts/scrum.py today --member tejas --date 2026-11-03 --json
    python scripts/scrum.py task S1-A-02                     # one task's full spec
    python scripts/scrum.py check                            # validate the plan (CI runs this)
    python scripts/scrum.py calendar                         # regenerate CALENDAR.md and members/*.md
    python scripts/scrum.py github labels|milestones|issues [--apply]   # Rafi, once (dry run by default)
    python scripts/scrum.py report --sprint 1                # sprint report from GitHub state

Status of a task = its GitHub issue is closed, or a commit on origin/main has "[<task id>]" in its
subject (squash-merged PR titles carry the task ID). The second rule works without `gh` login.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import yaml

ROOT = Path(__file__).resolve().parents[1]
SCRUM = ROOT / "scrum"
ISSUE_MAP = SCRUM / "issue-map.json"
TASK_ID = re.compile(r"\bS(\d)-([A-E])-(\d{2})\b")
DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
TYPES = {"feature", "fix", "test", "docs", "design", "chore", "ci", "perf", "refactor"}
SIZES = {"S", "M", "L"}
DEFAULT_REPO = "writeskew/writeskew"


# --------------------------------------------------------------------------- model


@dataclass
class Member:
    id: str
    name: str
    github: str
    aliases: list[str]
    lanes: list[str]
    roles: list[str]
    reviewer: str
    reviewer_by_lane: dict[str, str]
    full_name: str | None = None

    def reviewer_for(self, lane: str) -> str:
        return self.reviewer_by_lane.get(lane, self.reviewer)


@dataclass
class Task:
    id: str
    title: str
    owner: str
    lane: str
    body: str
    sprint: int
    size: str = "M"
    type: str = "feature"
    fr: list[str] = field(default_factory=list)
    depends_on: list[str] = field(default_factory=list)
    paths: list[str] = field(default_factory=list)
    start: dt.date | None = None
    due: dt.date | None = None
    stretch: bool = False
    jira: str | None = None

    @property
    def dated(self) -> bool:
        return self.start is not None

    def days(self) -> list[dt.date]:
        if not self.dated:
            return []
        assert self.start and self.due
        return [self.start + dt.timedelta(d) for d in range((self.due - self.start).days + 1)]

    def branch(self, github: str) -> str:
        slug = re.sub(r"[^a-z0-9]+", "-", self.title.lower()).strip("-")
        slug = "-".join(slug.split("-")[:6])
        return f"{github.lower()}/{self.id.lower()}-{slug}"

    def pr_title(self) -> str:
        scope = {"A": "discovery", "B": "sandbox", "C": "engine", "D": "output", "E": "design"}[
            self.lane
        ]
        kind = {"design": "feat", "perf": "perf"}.get(self.type, self.type)
        if kind not in {"feat", "fix", "test", "docs", "chore", "ci", "perf", "refactor"}:
            kind = "feat"
        title = f"{kind}({scope}): {self.title} [{self.id}]"
        return f"{title} {self.jira}" if self.jira else title


@dataclass
class Sprint:
    number: int
    name: str
    start: dt.date
    end: dt.date
    goal: str
    gate: str
    notes: str
    ceremonies: list[dict[str, Any]]
    tasks: list[Task]


@dataclass
class Plan:
    tz: ZoneInfo
    workdays: list[str]
    demo: dt.date
    members: dict[str, Member]
    lanes: dict[str, dict[str, Any]]
    scrum_master: dict[str, str]
    sprints: list[Sprint]
    course_days: list[dt.date] = field(default_factory=list)

    def is_workday(self, d: dt.date) -> bool:
        return DAYS[d.weekday()] in self.workdays or d in self.course_days

    @property
    def tasks(self) -> dict[str, Task]:
        return {t.id: t for s in self.sprints for t in s.tasks}

    def member(self, who: str) -> Member:
        key = who.strip().lower().removeprefix("@")
        for m in self.members.values():
            names = {m.id, m.name.lower(), m.github.lower(), *(a.lower() for a in m.aliases)}
            if m.full_name:
                names.add(m.full_name.lower())
            if key in names:
                return m
        known = ", ".join(f"{m.name} ({m.github})" for m in self.members.values())
        raise SystemExit(f"Unknown member '{who}'. Known: {known}")


def _date(v: Any) -> dt.date | None:
    if v is None:
        return None
    if isinstance(v, dt.date):
        return v
    return dt.date.fromisoformat(str(v))


def load_plan(root: Path = ROOT) -> Plan:
    scrum = root / "scrum"
    team = yaml.safe_load((scrum / "team.yaml").read_text())
    members = {
        m["id"]: Member(
            id=m["id"],
            name=m["name"],
            github=m["github"],
            aliases=m.get("aliases", []),
            lanes=m.get("lanes", []),
            roles=m.get("roles", []),
            reviewer=m.get("reviewer", ""),
            reviewer_by_lane=m.get("reviewer_by_lane") or {},
            full_name=m.get("full_name"),
        )
        for m in team["members"]
    }
    sprints: list[Sprint] = []
    for f in sorted((scrum / "sprints").glob("sprint-*.yaml")):
        s = yaml.safe_load(f.read_text())
        n = int(s["sprint"])
        tasks = []
        for raw in (s.get("tasks") or []) + (s.get("stretch") or []):
            tasks.append(
                Task(
                    id=raw["id"],
                    title=raw["title"],
                    owner=raw["owner"],
                    lane=raw["lane"],
                    body=raw.get("body", ""),
                    sprint=n,
                    size=raw.get("size", "M"),
                    type=raw.get("type", "feature"),
                    fr=raw.get("fr", []) or [],
                    depends_on=raw.get("depends_on", []) or [],
                    paths=raw.get("paths", []) or [],
                    start=_date(raw.get("start")),
                    due=_date(raw.get("due")),
                    stretch=bool(raw.get("stretch", False)),
                    jira=raw.get("jira"),
                )
            )
        sprints.append(
            Sprint(
                number=n,
                name=s["name"],
                start=_date(s["start"]),  # type: ignore[arg-type]
                end=_date(s["end"]),  # type: ignore[arg-type]
                goal=s["goal"],
                gate=s["gate"],
                notes=s.get("notes", ""),
                ceremonies=s.get("ceremonies", []) or [],
                tasks=tasks,
            )
        )
    return Plan(
        tz=ZoneInfo(team.get("timezone", "Asia/Kolkata")),
        workdays=team.get("workdays", DAYS[:5]),
        demo=_date(team["demo"]),  # type: ignore[arg-type]
        members=members,
        lanes=team["lanes"],
        scrum_master={str(k): v for k, v in (team.get("scrum_master") or {}).items()},
        sprints=sorted(sprints, key=lambda s: s.number),
        course_days=[_date(d) for d in team.get("course_days", []) or []],  # type: ignore[misc]
    )


# --------------------------------------------------------------------------- check


def check(plan: Plan, root: Path = ROOT) -> list[str]:
    errors: list[str] = []
    tasks = plan.tasks
    seen: set[str] = set()
    by_member_day: dict[tuple[str, dt.date], str] = {}
    for s in plan.sprints:
        for t in s.tasks:
            where = f"{t.id} (sprint-{s.number}.yaml)"
            if t.id in seen:
                errors.append(f"{where}: duplicate task id")
            seen.add(t.id)
            m = TASK_ID.fullmatch(t.id) or re.fullmatch(r"S(\d)-([A-E])-(\d{2})", t.id)
            if not m:
                errors.append(f"{where}: id must look like S1-A-01")
            elif int(m.group(1)) != s.number:
                errors.append(f"{where}: id sprint digit differs from the file's sprint {s.number}")
            elif m.group(2) != t.lane:
                errors.append(f"{where}: id lane letter differs from lane {t.lane}")
            if t.owner not in plan.members:
                errors.append(f"{where}: unknown owner '{t.owner}'")
            elif t.lane not in plan.members[t.owner].lanes:
                errors.append(f"{where}: {t.owner} does not own lane {t.lane} (team.yaml)")
            if t.lane not in plan.lanes:
                errors.append(f"{where}: unknown lane {t.lane}")
            if t.size not in SIZES:
                errors.append(f"{where}: size must be one of {sorted(SIZES)}")
            if t.type not in TYPES:
                errors.append(f"{where}: type must be one of {sorted(TYPES)}")
            if "## Acceptance criteria" not in t.body or "- [ ]" not in t.body:
                errors.append(f"{where}: body needs '## Acceptance criteria' with '- [ ]' items")
            if t.stretch:
                if t.dated:
                    errors.append(f"{where}: stretch tasks have no dates (they are a pool)")
                continue
            if not t.dated or t.due is None:
                errors.append(f"{where}: needs start and due (or stretch: true)")
                continue
            assert t.start is not None
            if t.due < t.start:
                errors.append(f"{where}: due is before start")
            for d in t.days():
                if not (s.start <= d <= s.end):
                    errors.append(f"{where}: {d} is outside the sprint {s.start}..{s.end}")
                if s.number != 0 and not plan.is_workday(d):
                    errors.append(f"{where}: {d} is a {DAYS[d.weekday()]} (not a workday)")
                key = (t.owner, d)
                if key in by_member_day:
                    errors.append(f"{where}: {t.owner} already has {by_member_day[key]} on {d}")
                by_member_day[key] = t.id
    for t in tasks.values():
        for dep in t.depends_on:
            if dep not in tasks:
                errors.append(f"{t.id}: depends on unknown task {dep}")
                continue
            d = tasks[dep]
            if t.dated and d.dated and d.due and t.start and d.due >= t.start:
                errors.append(
                    f"{t.id}: depends on {dep}, which is due {d.due}, not before {t.start}"
                )
            if t.dated and not d.dated:
                errors.append(f"{t.id}: depends on stretch task {dep}")
    # Every task ID mentioned in code or docs must exist.
    for path in _text_files(root):
        rel = path.relative_to(root)
        if rel.parts[0] in {"scrum", ".git", ".venv"} or rel.name == "CHANGELOG.md":
            continue
        for m in TASK_ID.finditer(path.read_text(errors="ignore")):
            if m.group(0) not in tasks:
                errors.append(f"{rel}: mentions {m.group(0)}, which is not a task")
    # Scrum master rotation covers every sprint.
    for s in plan.sprints:
        if str(s.number) not in plan.scrum_master:
            errors.append(f"team.yaml: no scrum_master for sprint {s.number}")
    return errors


def _text_files(root: Path):
    for p in root.rglob("*"):
        if p.is_file() and p.suffix in {".py", ".md", ".yml", ".yaml", ".toml", ".j2", ".html"}:
            parts = set(p.relative_to(root).parts)
            if not parts & {".git", ".venv", "node_modules", "__pycache__", "results"}:
                yield p


# --------------------------------------------------------------------------- status


def _gh_ok() -> bool:
    if not shutil.which("gh"):
        return False
    r = subprocess.run(["gh", "auth", "status"], capture_output=True, text=True)
    return r.returncode == 0


def issue_map() -> dict[str, int]:
    if ISSUE_MAP.exists():
        return {k: int(v) for k, v in json.loads(ISSUE_MAP.read_text()).items()}
    return {}


def merged_task_ids(ref: str = "origin/main") -> set[str]:
    r = subprocess.run(["git", "log", ref, "--format=%s"], cwd=ROOT, capture_output=True, text=True)
    if r.returncode != 0:
        return set()
    return {m.group(0) for line in r.stdout.splitlines() for m in TASK_ID.finditer(line)}


def statuses(task_ids: list[str], repo: str) -> dict[str, str]:
    """'done' | 'open' | 'unknown' per task."""
    merged = merged_task_ids()
    imap = issue_map()
    gh = _gh_ok()
    out: dict[str, str] = {}
    for tid in task_ids:
        if tid in merged:
            out[tid] = "done"
            continue
        n = imap.get(tid)
        if gh and n:
            r = subprocess.run(
                ["gh", "issue", "view", str(n), "--repo", repo, "--json", "state"],
                capture_output=True,
                text=True,
            )
            if r.returncode == 0:
                out[tid] = "done" if json.loads(r.stdout)["state"] == "CLOSED" else "open"
                continue
        out[tid] = "open" if (gh and n) else "unknown"
    return out


# --------------------------------------------------------------------------- today


def today_view(plan: Plan, who: str, date: dt.date, repo: str) -> dict[str, Any]:
    me = plan.member(who)
    mine = [t for t in plan.tasks.values() if t.owner == me.id]
    dated = sorted([t for t in mine if t.dated], key=lambda t: (t.start, t.id))
    relevant = [t for t in dated if t.start and t.start <= date]
    all_deps = sorted({d for t in dated for d in t.depends_on})
    st = statuses([t.id for t in relevant] + all_deps, repo)
    today = [t for t in dated if t.start and t.due and t.start <= date <= t.due]
    past = [t for t in dated if t.due and t.due < date]
    overdue = [t for t in past if st.get(t.id) == "open"]
    unverified = [t for t in past if st.get(t.id) == "unknown"]
    upcoming = [t for t in dated if t.start and t.start > date][:2]
    sprint = next((s for s in plan.sprints if s.start <= date <= s.end), None)
    stretch = [t for t in mine if t.stretch and (sprint is None or t.sprint <= sprint.number)]
    imap = issue_map()

    def info(t: Task) -> dict[str, Any]:
        lane_reviewer = me.reviewer_for(t.lane)
        return {
            "id": t.id,
            "title": t.title,
            "sprint": t.sprint,
            "lane": t.lane,
            "start": str(t.start) if t.start else None,
            "due": str(t.due) if t.due else None,
            "day": (t.days().index(date) + 1, len(t.days())) if date in t.days() else None,
            "status": st.get(t.id, "unknown"),
            "issue": imap.get(t.id),
            "branch": t.branch(me.github),
            "pr_title": t.pr_title(),
            "reviewer": lane_reviewer,
            "depends_on": [
                {"id": d, "status": st.get(d, "unknown"), "issue": imap.get(d)}
                for d in t.depends_on
            ],
            "paths": t.paths,
            "stretch": t.stretch,
            "body": t.body,
        }

    return {
        "date": str(date),
        "weekday": DAYS[date.weekday()],
        "workday": plan.is_workday(date) or bool(today),
        "member": {"id": me.id, "name": me.name, "github": me.github, "lanes": me.lanes},
        "sprint": None
        if sprint is None
        else {
            "number": sprint.number,
            "name": sprint.name,
            "goal": sprint.goal,
            "gate": sprint.gate,
        },
        "overdue": [info(t) for t in overdue],
        "unverified": [info(t) for t in unverified],
        "today": [info(t) for t in today],
        "next": [info(t) for t in upcoming],
        "stretch_pool": [info(t) for t in stretch],
        "repo": repo,
        "gh_authenticated": _gh_ok(),
    }


def print_today(v: dict[str, Any]) -> None:
    m = v["member"]
    print(
        f"# {m['name']} (@{m['github']}) · {v['weekday']} {v['date']} · lanes {', '.join(m['lanes'])}"
    )
    if v["sprint"]:
        s = v["sprint"]
        print(f"Sprint {s['number']} — {s['name']}. Goal: {s['goal']}")
    print(f"gh authenticated: {'yes' if v['gh_authenticated'] else 'no'}")
    print()

    def show(label: str, items: list[dict[str, Any]], full: bool) -> None:
        if not items:
            return
        print(f"## {label}")
        for t in items:
            day = f" (day {t['day'][0]} of {t['day'][1]})" if t["day"] and t["day"][1] > 1 else ""
            issue = f"#{t['issue']}" if t["issue"] else "issue: not created yet"
            print(f"- [{t['id']}] {t['title']}{day} — {issue} — status {t['status']}")
            when = "stretch, no date" if t["stretch"] else f"dates {t['start']} → {t['due']}"
            print(f"  {when} · branch `{t['branch']}` · reviewer @{t['reviewer']}")
            for d in t["depends_on"]:
                warn = "" if d["status"] == "done" else "   <-- NOT DONE"
                print(f"  depends on {d['id']}: {d['status']}{warn}")
            if full:
                print(f"  PR title: {t['pr_title']}")
                print()
                print("\n".join("  " + line for line in t["body"].rstrip().splitlines()))
            print()

    show("Overdue — finish these first", v["overdue"], full=True)
    if v["unverified"]:
        print("## Earlier tasks with unknown status")
        print(
            "gh is not logged in (or the issue does not exist) and no commit on origin/main names"
        )
        print(
            "these tasks. Check each one: `git fetch origin && git log origin/main --oneline | grep <id>`."
        )
        print("If one is not merged, it comes before today's task.")
        for t in v["unverified"]:
            print(f"- [{t['id']}] {t['title']} (due {t['due']})")
        print()
    show("Today", v["today"], full=True)
    if not v["overdue"] and not v["today"]:
        print("No task is scheduled for you today.")
        if not v["workday"]:
            print("It is not a team workday. Rest, or finish an unmerged task from the list above.")
            print()
            show("Next", v["next"], full=False)
            return
        if v["stretch_pool"]:
            print("Optional: a stretch task (ask Rafi before you start):")
        print()
        show("Stretch pool", v["stretch_pool"], full=False)
    show("Next", v["next"], full=False)


# --------------------------------------------------------------------------- calendar


def write_calendar(plan: Plan, root: Path = ROOT) -> None:
    imap = issue_map()
    members = list(plan.members.values())

    def link(t: Task) -> str:
        n = imap.get(t.id)
        return f"[{t.id}](https://github.com/{DEFAULT_REPO}/issues/{n})" if n else f"`{t.id}`"

    lines = [
        "# Calendar",
        "",
        "Generated by `python scripts/scrum.py calendar` from `scrum/sprints/*.yaml`. Do not edit by hand.",
        "",
        "Team: " + ", ".join(m.name + " (lanes " + "+".join(m.lanes) + ")" for m in members) + ". "
        f"Work days: {', '.join(plan.workdays)}, plus course-doc Saturdays {', '.join(f'{d:%d %b}' for d in plan.course_days) or 'none'}, about 2 hours a day. Demo: **{plan.demo:%a %d %b %Y}**.",
        "",
    ]
    for s in plan.sprints:
        sm = plan.members.get(plan.scrum_master.get(str(s.number), ""), None)
        lines += [
            f"## Sprint {s.number} — {s.name} ({s.start:%a %d %b} → {s.end:%a %d %b})",
            "",
            f"**Goal:** {s.goal}",
            "",
            f"**Gate:** {s.gate}",
            "",
        ]
        if sm:
            lines += [f"**Scrum Master:** {sm.name}", ""]
        if s.notes:
            lines += [f"> {s.notes}", ""]
        lines += [
            "| Day | " + " | ".join(m.name for m in members) + " |",
            "|---" * (len(members) + 1) + "|",
        ]
        d = s.start
        while d <= s.end:
            if s.number == 0 or plan.is_workday(d):
                row = [f"{d:%a %d %b}"]
                for m in members:
                    cell = [
                        f"{link(t)} {t.title}"
                        + (
                            f" *(day {t.days().index(d) + 1}/{len(t.days())})*"
                            if len(t.days()) > 1
                            else ""
                        )
                        for t in s.tasks
                        if t.owner == m.id and d in t.days()
                    ]
                    row.append("<br>".join(cell) or "—")
                lines.append("| " + " | ".join(row) + " |")
            d += dt.timedelta(1)
        lines.append("")
        if s.ceremonies:
            lines += ["**Meetings:**", ""]
            lines += [f"- {c['when']} ({c['length_min']} min): {c['what']}" for c in s.ceremonies]
            lines.append("")
        stretch = [t for t in s.tasks if t.stretch]
        if stretch:
            lines += ["**Stretch pool** (only when the sprint's own tasks are done):", ""]
            lines += [f"- {link(t)} {t.title} — {plan.members[t.owner].name}" for t in stretch]
            lines.append("")
    (root / "scrum" / "CALENDAR.md").write_text("\n".join(lines) + "\n")

    out = root / "scrum" / "members"
    out.mkdir(exist_ok=True)
    for m in members:
        mine = sorted(
            [t for t in plan.tasks.values() if t.owner == m.id],
            key=lambda t: (t.stretch, t.start or dt.date.max, t.id),
        )
        ml = [
            f"# {m.full_name or m.name} — @{m.github}",
            "",
            "Lanes: " + ", ".join(lane + " " + plan.lanes[lane]["name"] for lane in m.lanes) + ". "
            f"Roles: {', '.join(m.roles)}. Default reviewer: @{m.reviewer}.",
            "",
            "Every day: open your AI agent in the repo and say "
            f'**"I am {m.name}. Do today\'s task."** (or run `make today WHO={m.id}`).',
            "",
            "| Dates | Task | Size | Depends on |",
            "|---|---|---|---|",
        ]
        for t in mine:
            when = (
                "stretch"
                if t.stretch
                else (
                    f"{t.start:%a %d %b}"
                    if t.start == t.due
                    else f"{t.start:%a %d %b} → {t.due:%a %d %b}"
                )
            )
            ml.append(
                f"| {when} | {link(t)} {t.title} | {t.size} | {', '.join(t.depends_on) or '—'} |"
            )
        (out / f"{m.id}.md").write_text("\n".join(ml) + "\n")


# --------------------------------------------------------------------------- github


LANE_COLOURS = {"A": "1d76db", "B": "0e8a16", "C": "b60205", "D": "5319e7", "E": "d93f0b"}


def labels(plan: Plan) -> list[tuple[str, str, str]]:
    out = [(f"lane:{k}", LANE_COLOURS[k], v["name"]) for k, v in plan.lanes.items()]
    out += [(f"sprint:{s.number}", "c5def5", f"Sprint {s.number}: {s.name}") for s in plan.sprints]
    out += [(f"type:{t}", "ededed", t) for t in sorted(TYPES | {"task", "bug"})]
    out += [(f"size:{s}", "fbca04", f"size {s}") for s in sorted(SIZES)]
    out += [
        ("stretch", "f9d0c4", "P1 item: only if time allows (ADR-0005)"),
        ("contract-change", "b60205", "Changes src/writeskew/core or fixtures"),
        ("release-blocking", "b60205", "Must be fixed before the release"),
        ("no-issue", "ededed", "PR does not close an issue (CI skips the check)"),
        ("triage", "fef2c0", "New, not yet planned"),
    ]
    return out


def milestone_title(s: Sprint) -> str:
    return f"Sprint {s.number} · {s.name}"


def issue_body(plan: Plan, t: Task, imap: dict[str, int]) -> str:
    owner = plan.members[t.owner]
    deps = ", ".join(f"#{imap[d]} ({d})" if d in imap else d for d in t.depends_on) or "none"
    when = "stretch pool (no date)" if t.stretch else f"{t.start:%a %d %b} → {t.due:%a %d %b %Y}"
    head = (
        f"| Task | Owner | Lane | When | Size | Requirements | Depends on |\n"
        f"|---|---|---|---|---|---|---|\n"
        f"| `{t.id}` | @{owner.github} | {t.lane} {plan.lanes[t.lane]['name']} | {when} | {t.size} "
        f"| {', '.join(t.fr) or '—'} | {deps} |\n\n"
        f"Branch: `{t.branch(owner.github)}` · PR title: `{t.pr_title()}` · "
        f"Reviewer: @{owner.reviewer_for(t.lane)}\n\n"
    )
    foot = (
        f"\n\n---\nGenerated from `scrum/sprints/sprint-{t.sprint}.yaml`. Change the spec there, then "
        f"run `python scripts/scrum.py github issues --apply`. The PR for this task must say "
        f"`Closes #<this issue>`."
    )
    return head + t.body.rstrip() + foot


def _gh(args: list[str], apply: bool, input_text: str | None = None) -> subprocess.CompletedProcess:
    print(
        ("$ " if apply else "(dry run) $ ") + " ".join(a if " " not in a else repr(a) for a in args)
    )
    if not apply:
        return subprocess.CompletedProcess(args, 0, "", "")
    r = subprocess.run(args, capture_output=True, text=True, input=input_text)
    if r.returncode != 0:
        print(r.stderr, file=sys.stderr)
    return r


def github(plan: Plan, what: str, repo: str, apply: bool) -> None:
    if apply and not _gh_ok():
        raise SystemExit("gh is not authenticated. Run `gh auth login` first.")
    if what == "labels":
        for name, colour, desc in labels(plan):
            _gh(
                [
                    "gh",
                    "label",
                    "create",
                    name,
                    "--repo",
                    repo,
                    "--color",
                    colour,
                    "--description",
                    desc,
                    "--force",
                ],
                apply,
            )
    elif what == "milestones":
        existing: set[str] = set()
        if apply:
            r = _gh(["gh", "api", f"repos/{repo}/milestones?state=all&per_page=100"], True)
            existing = {m["title"] for m in json.loads(r.stdout or "[]")}
        for s in plan.sprints:
            title = milestone_title(s)
            if title in existing:
                print(f"exists: {title}")
                continue
            _gh(
                [
                    "gh",
                    "api",
                    f"repos/{repo}/milestones",
                    "-f",
                    f"title={title}",
                    "-f",
                    f"due_on={s.end}T23:59:00Z",
                    "-f",
                    f"description=Goal: {s.goal}\n\nGate: {s.gate}",
                ],
                apply,
            )
    elif what == "issues":
        imap = issue_map()
        ordered = sorted(
            plan.tasks.values(), key=lambda t: (t.sprint, t.stretch, t.start or dt.date.max, t.id)
        )
        for pass_no in (1, 2):  # pass 2 fills "#N" for dependencies created in pass 1
            for t in ordered:
                owner = plan.members[t.owner]
                title = f"[{t.id}] {t.title}"
                lab = [
                    f"lane:{t.lane}",
                    f"sprint:{t.sprint}",
                    f"type:{t.type}",
                    f"size:{t.size}",
                    "type:task",
                ]
                if t.stretch:
                    lab.append("stretch")
                body = issue_body(plan, t, imap)
                if t.id not in imap:
                    if pass_no == 2:
                        continue
                    args = [
                        "gh",
                        "issue",
                        "create",
                        "--repo",
                        repo,
                        "--title",
                        title,
                        "--body-file",
                        "-",
                        "--assignee",
                        owner.github,
                        "--milestone",
                        milestone_title(plan.sprints[t.sprint]),
                    ]
                    for lb in lab:
                        args += ["--label", lb]
                    r = _gh(args, apply, input_text=body)
                    if apply and r.returncode == 0:
                        imap[t.id] = int(r.stdout.strip().rstrip("/").split("/")[-1])
                        ISSUE_MAP.write_text(
                            json.dumps(dict(sorted(imap.items())), indent=2) + "\n"
                        )
                elif pass_no == 2 or not apply:
                    _gh(
                        [
                            "gh",
                            "issue",
                            "edit",
                            str(imap[t.id]),
                            "--repo",
                            repo,
                            "--title",
                            title,
                            "--body-file",
                            "-",
                        ],
                        apply,
                        input_text=body,
                    )
        if apply:
            write_calendar(plan)
            print(
                f"issue-map.json: {len(imap)} issues. Commit scrum/issue-map.json, CALENDAR.md, members/."
            )
    else:
        raise SystemExit(f"unknown github action {what}")


# --------------------------------------------------------------------------- report


def report(plan: Plan, number: int, repo: str) -> str:
    s = next(x for x in plan.sprints if x.number == number)
    st = statuses([t.id for t in s.tasks], repo)
    imap = issue_map()
    done = [t for t in s.tasks if st[t.id] == "done" and not t.stretch]
    planned = [t for t in s.tasks if not t.stretch]
    lines = [
        f"# Sprint {s.number} report — {s.name} ({s.start} → {s.end})",
        "",
        f"**Goal:** {s.goal}",
        "",
        f"**Gate:** {s.gate}",
        "",
        "**Gate result:** <!-- PASS / FAIL, with the evidence (command output, links) -->",
        "",
        f"**Done:** {len(done)} of {len(planned)} planned tasks "
        f"({sum({'S': 1, 'M': 2, 'L': 3}[t.size] for t in done)} of "
        f"{sum({'S': 1, 'M': 2, 'L': 3}[t.size] for t in planned)} size points, S=1 M=2 L=3)",
        "",
        "| Task | Owner | Status | Issue |",
        "|---|---|---|---|",
    ]
    for t in s.tasks:
        n = imap.get(t.id)
        lines.append(
            f"| {t.id} {t.title}{' (stretch)' if t.stretch else ''} | {plan.members[t.owner].name} "
            f"| {st[t.id]} | {'#' + str(n) if n else '—'} |"
        )
    lines += [
        "",
        "## Carried over",
        "",
        *(f"- {t.id} {t.title}" for t in planned if st[t.id] != "done"),
        "",
        "## Retro",
        "",
        "- Went well:",
        "- Change:",
        "- Try next sprint:",
        "",
    ]
    return "\n".join(lines)


# --------------------------------------------------------------------------- cli


def main(argv: list[str] | None = None) -> int:
    if hasattr(__import__("signal"), "SIGPIPE"):  # `scrum.py today | head` should not crash
        import signal

        signal.signal(signal.SIGPIPE, signal.SIG_DFL)
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--repo", default=DEFAULT_REPO)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("today", help="today's task for a member")
    p.add_argument("--member", "-m", required=True, help="name, alias or GitHub login")
    p.add_argument("--date", help="YYYY-MM-DD (default: today in the team's time zone)")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("task", help="print one task")
    p.add_argument("id")
    sub.add_parser("check", help="validate the plan")
    sub.add_parser("calendar", help="regenerate CALENDAR.md and members/*.md")
    p = sub.add_parser("github", help="create labels, milestones and issues (dry run by default)")
    p.add_argument("what", choices=["labels", "milestones", "issues"])
    p.add_argument("--apply", action="store_true")
    p = sub.add_parser("report", help="sprint report")
    p.add_argument("--sprint", type=int, required=True)
    a = ap.parse_args(argv)

    plan = load_plan()
    if a.cmd == "today":
        date = dt.date.fromisoformat(a.date) if a.date else dt.datetime.now(plan.tz).date()
        v = today_view(plan, a.member, date, a.repo)
        if a.json:
            print(json.dumps(v, indent=2))
        else:
            print_today(v)
    elif a.cmd == "task":
        t = plan.tasks.get(a.id.upper())
        if not t:
            raise SystemExit(f"no task {a.id}")
        print(
            f"[{t.id}] {t.title} — {plan.members[t.owner].name}, lane {t.lane}, "
            f"{t.start or 'stretch'} → {t.due or ''}\n"
        )
        print(t.body)
    elif a.cmd == "check":
        errors = check(plan)
        for e in errors:
            print(f"error: {e}", file=sys.stderr)
        n = len(plan.tasks)
        print(
            f"{n} tasks in {len(plan.sprints)} sprints for {len(plan.members)} members: "
            f"{'OK' if not errors else f'{len(errors)} errors'}"
        )
        return 1 if errors else 0
    elif a.cmd == "calendar":
        write_calendar(plan)
        print("wrote scrum/CALENDAR.md and scrum/members/*.md")
    elif a.cmd == "github":
        github(plan, a.what, a.repo, a.apply)
    elif a.cmd == "report":
        print(report(plan, a.sprint, a.repo))
    return 0


if __name__ == "__main__":
    sys.exit(main())
