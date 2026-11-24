"""Unit tests for writeskew GitHub Action (S4-B-90 / FR-27)."""

from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_action_yml_exists_and_valid() -> None:
    action_path = REPO_ROOT / "action.yml"
    assert action_path.is_file(), f"action.yml not found at {action_path}"

    content = action_path.read_text(encoding="utf-8")
    data = yaml.safe_load(content)

    assert data.get("name") == "writeskew"
    assert "race condition" in data.get("description", "").lower()
    assert data.get("author") == "writeskew"

    branding = data.get("branding", {})
    assert branding.get("icon") in ("zap", "alert-triangle", "shield", "check-circle")
    assert branding.get("color") in ("orange", "yellow")


def test_action_inputs_and_defaults() -> None:
    action_path = REPO_ROOT / "action.yml"
    content = action_path.read_text(encoding="utf-8")
    data = yaml.safe_load(content)

    inputs = data.get("inputs", {})
    assert "path" in inputs, "path input missing"
    assert inputs["path"].get("default") == "."

    assert "changed" in inputs, "changed input missing"
    assert str(inputs["changed"].get("default")).lower() == "true"

    assert "flags" in inputs, "flags input missing"
    assert inputs["flags"].get("default") == ""

    assert "upload-artifact" in inputs, "upload-artifact input missing"
    assert str(inputs["upload-artifact"].get("default")).lower() == "true"

    assert "artifact-name" in inputs, "artifact-name input missing"
    assert inputs["artifact-name"].get("default") == "writeskew-report"

    assert "fail-on-findings" in inputs, "fail-on-findings input missing"
    assert str(inputs["fail-on-findings"].get("default")).lower() == "true"

    assert "package" in inputs, "package input missing"


def test_action_outputs() -> None:
    action_path = REPO_ROOT / "action.yml"
    content = action_path.read_text(encoding="utf-8")
    data = yaml.safe_load(content)

    outputs = data.get("outputs", {})
    assert "exit-code" in outputs
    assert "report-path" in outputs
    assert "findings-count" in outputs


def test_action_runs_composite_steps() -> None:
    action_path = REPO_ROOT / "action.yml"
    content = action_path.read_text(encoding="utf-8")
    data = yaml.safe_load(content)

    runs = data.get("runs", {})
    assert runs.get("using") == "composite"

    steps = runs.get("steps", [])
    step_names = [s.get("name", "") for s in steps]
    step_uses = [s.get("uses", "") for s in steps if "uses" in s]
    step_runs = [s.get("run", "") for s in steps if "run" in s]

    # Required steps
    assert any("install" in name for name in step_names)
    assert any("scan" in name for name in step_names)
    assert any("report" in name for name in step_names)
    assert any("upload" in name for name in step_names)
    assert any("check" in name for name in step_names)

    # Uses upload-artifact@v4
    assert any("actions/upload-artifact@v4" in u for u in step_uses)

    # Verify shell scripts
    combined_runs = "\n".join(step_runs)
    assert "writeskew scan" in combined_runs
    assert "--changed" in combined_runs
    assert "writeskew report" in combined_runs
    assert "writeskew-report.html" in combined_runs
    assert "writeskew-findings.json" in combined_runs
    assert "GITHUB_OUTPUT" in combined_runs


def test_ci_workflow_action_check() -> None:
    ci_path = REPO_ROOT / ".github" / "workflows" / "ci.yml"
    content = ci_path.read_text(encoding="utf-8")
    data = yaml.safe_load(content)

    jobs = data.get("jobs", {})
    assert "action-check" in jobs, "action-check job missing from ci.yml"

    job = jobs["action-check"]
    assert job.get("runs-on") == "ubuntu-latest"

    steps = job.get("steps", [])
    step_uses = [s.get("uses", "") for s in steps if "uses" in s]

    # Uses local action ./
    assert any(u == "./" for u in step_uses)
