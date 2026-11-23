"""The WBS and Gantt (task S3-E-04) stay in step with scrum/sprints/."""

from __future__ import annotations

import importlib.util
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLANNING = ROOT / "course" / "planning"


def diagrams():  # type: ignore[no-untyped-def]
    spec = importlib.util.spec_from_file_location("diagrams", PLANNING / "diagrams.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["diagrams"] = module  # dataclasses look their module up here
    spec.loader.exec_module(module)
    return module


def test_every_planned_task_is_in_exactly_one_work_package() -> None:
    d = diagrams()
    _, tasks = d.load_plan()
    d.check_coverage(tasks)  # raises SystemExit with the offending task IDs


def test_wbs_has_three_levels() -> None:
    d = diagrams()
    assert len(d.BRANCHES) == 6  # lanes A to E, and the course deliverables
    assert all(b.packages for b in d.BRANCHES)


def test_committed_files_are_what_the_script_builds() -> None:
    # Someone changed the sprint plan or the script without running it again:
    #   uv run python course/planning/diagrams.py --png
    for name, (_, text) in diagrams().build().items():
        assert (PLANNING / name).read_text() == text, name


def test_drawio_files_open() -> None:
    for name in ("wbs.drawio", "gantt.drawio"):
        root = ET.parse(PLANNING / name).getroot()
        assert root.tag == "mxfile"
        assert root.find("./diagram/mxGraphModel/root") is not None
        assert (PLANNING / name.replace(".drawio", ".png")).is_file()
