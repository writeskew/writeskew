"""The plan in scrum/ must stay valid, and `today` must pick the right task."""

from __future__ import annotations

import datetime as dt
import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("scrum", ROOT / "scripts" / "scrum.py")
assert _spec and _spec.loader
scrum = importlib.util.module_from_spec(_spec)
sys.modules["scrum"] = scrum
_spec.loader.exec_module(scrum)


@pytest.fixture(scope="module")
def plan():
    return scrum.load_plan(ROOT)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """No network, no gh: statuses come only from the fake merged set."""
    monkeypatch.setattr(scrum, "_gh_ok", lambda: False)
    monkeypatch.setattr(scrum, "merged_task_ids", lambda ref="origin/main": {"S0-A-01"})


def test_plan_is_valid(plan) -> None:
    assert scrum.check(plan, ROOT) == []


# Sun 29 Nov and Sat 5 Dec are course days for two members each (ADR-0009 update).
# No other day may have a gap.
PARTIAL_COURSE_DAYS = {
    dt.date(2026, 11, 29): {"tejas", "javeria"},
    dt.date(2026, 12, 5): {"rafi", "pawan"},
}


def test_every_member_has_work_every_workday(plan) -> None:
    for s in plan.sprints:
        if s.number == 0:
            continue
        d = s.start
        while d <= s.end:
            for m in plan.members.values():
                if m.id not in PARTIAL_COURSE_DAYS.get(d, plan.members):
                    continue
                assert any(d in t.days() for t in s.tasks if t.owner == m.id), (m.id, d)
            d += dt.timedelta(1)


@pytest.mark.parametrize("who", ["tejas", "Tejas", "@theo-73", "THEO-73"])
def test_member_lookup(plan, who) -> None:
    assert plan.member(who).id == "tejas"


def test_unknown_member(plan) -> None:
    with pytest.raises(SystemExit):
        plan.member("nobody")


def test_today_multi_day_task(plan) -> None:
    v = scrum.today_view(plan, "tejas", dt.date(2026, 11, 4), "writeskew/writeskew")
    assert [t["id"] for t in v["today"]] == ["S1-A-02"]
    assert v["today"][0]["day"] == (2, 2)
    # S0-A-01 is merged (fake), S1-A-01 status is unknown offline: listed, not overdue.
    assert "S0-A-01" not in [t["id"] for t in v["unverified"]]
    assert "S1-A-01" in [t["id"] for t in v["unverified"]]
    assert v["overdue"] == []


def test_today_kickoff_sunday(plan) -> None:
    v = scrum.today_view(plan, "javeria", dt.date(2026, 11, 1), "writeskew/writeskew")
    assert [t["id"] for t in v["today"]] == ["S0-E-01"]
    assert v["workday"] is True


def test_weekend_has_no_task(plan) -> None:
    v = scrum.today_view(plan, "pawan", dt.date(2026, 11, 14), "writeskew/writeskew")
    assert v["today"] == [] and v["workday"] is False
    assert v["next"][0]["id"] == "S3-B-01"


def test_course_day_is_a_workday(plan) -> None:
    v = scrum.today_view(plan, "tejas", dt.date(2026, 11, 21), "writeskew/writeskew")
    assert [t["id"] for t in v["today"]] == ["S3-A-05"] and v["workday"] is True
    assert v["today"][0]["pr_title"].endswith("[S3-A-05] SKEW-97")


def _today_ids(plan, day: dt.date) -> dict[str, list[str]]:
    return {
        who: [t["id"] for t in scrum.today_view(plan, who, day, "writeskew/writeskew")["today"]]
        for who in ("rafi", "tejas", "pawan", "javeria")
    }


def test_29_nov_is_a_course_day_for_two_members(plan) -> None:
    day = dt.date(2026, 11, 29)
    assert plan.is_workday(day)
    assert _today_ids(plan, day) == {
        "rafi": [],
        "tejas": ["S5-A-05"],
        "pawan": [],
        "javeria": ["S5-E-05"],
    }


def test_5_dec_keeps_two_course_tasks_for_after_the_rehearsal(plan) -> None:
    assert _today_ids(plan, dt.date(2026, 12, 5)) == {
        "rafi": ["S5-D-05"],
        "tejas": [],
        "pawan": ["S5-B-05"],
        "javeria": [],
    }


def test_branch_and_pr_title(plan) -> None:
    t = plan.tasks["S1-A-01"]
    assert t.branch("theo-73").startswith("theo-73/s1-a-01-")
    assert t.pr_title().endswith("[S1-A-01]")
    assert scrum.TASK_ID.search(t.pr_title())


def test_issue_body_has_closes_hint(plan) -> None:
    body = scrum.issue_body(plan, plan.tasks["S1-B-02"], {"S1-B-01": 12})
    assert "#12 (S1-B-01)" in body
    assert "Closes #" in body
    assert "## Acceptance criteria" in body
