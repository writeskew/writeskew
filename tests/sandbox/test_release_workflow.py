"""Unit tests for clean-machine install check and release workflow (S4-B-04, S5-B-03)."""

from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_ci_workflow_install_check() -> None:
    ci_path = REPO_ROOT / ".github" / "workflows" / "ci.yml"
    assert ci_path.is_file(), f"ci.yml not found at {ci_path}"

    content = ci_path.read_text(encoding="utf-8")
    data = yaml.safe_load(content)

    jobs = data.get("jobs", {})
    assert "install-check" in jobs, "install-check job missing from ci.yml"

    job = jobs["install-check"]
    assert job.get("runs-on") == "ubuntu-latest"
    assert job.get("timeout-minutes") == 10

    steps = job.get("steps", [])
    step_runs = [s.get("run", "") for s in steps if "run" in s]
    step_uses = [s.get("uses", "") for s in steps if "uses" in s]

    # Checkout and setup-uv
    assert any("actions/checkout" in u for u in step_uses)
    assert any("astral-sh/setup-uv" in u for u in step_uses)

    # Wheel build
    assert any("uv build --wheel" in r for r in step_runs)

    # Clean machine installation and scan steps
    combined_runs = "\n".join(step_runs)
    assert "uv tool install" in combined_runs
    assert "writeskew doctor" in combined_runs
    assert "writeskew scan racebench/apps/bookshop/planted" in combined_runs
    assert "writeskew-findings.json" in combined_runs

    # 5-minute PRD budget enforcement
    assert "300" in combined_runs


def test_release_workflow_structure() -> None:
    release_path = REPO_ROOT / ".github" / "workflows" / "release.yml"
    assert release_path.is_file(), f"release.yml not found at {release_path}"

    content = release_path.read_text(encoding="utf-8")
    data = yaml.safe_load(content)

    assert data.get("name") == "release"

    # Triggers (YAML 1.1 parses unquoted 'on' as boolean True)
    triggers = data.get("on") or data.get(True) or {}
    assert "push" in triggers
    assert "v*" in triggers["push"].get("tags", [])
    assert "workflow_dispatch" in triggers

    dispatch_inputs = triggers["workflow_dispatch"].get("inputs", {})
    assert "target" in dispatch_inputs
    assert dispatch_inputs["target"].get("default") == "testpypi"
    assert "pypi" in dispatch_inputs["target"].get("options", [])
    assert "testpypi" in dispatch_inputs["target"].get("options", [])

    # Jobs
    jobs = data.get("jobs", {})
    assert "build" in jobs
    assert "publish-testpypi" in jobs
    assert "publish-pypi" in jobs

    # Build job
    build_job = jobs["build"]
    build_perms = build_job.get("permissions", {})
    assert build_perms.get("id-token") == "write"
    assert build_perms.get("attestations") == "write"

    build_steps = build_job.get("steps", [])
    build_step_uses = [s.get("uses", "") for s in build_steps if "uses" in s]
    build_step_runs = [s.get("run", "") for s in build_steps if "run" in s]
    combined_build_runs = "\n".join(build_step_runs)
    assert any("uv build" in r for r in build_step_runs)
    assert any("actions/attest-build-provenance" in u for u in build_step_uses)
    assert "src/writeskew/__init__.py" in combined_build_runs
    assert "sha256sum" in combined_build_runs
    assert "SHA256SUMS.txt" in combined_build_runs
    assert "gh attestation verify" in combined_build_runs

    # TestPyPI publish job (rc tags + manual testpypi dispatch)
    testpypi_job = jobs["publish-testpypi"]
    assert testpypi_job.get("needs") == "build"
    assert testpypi_job.get("environment", {}).get("name") == "testpypi"
    testpypi_if = testpypi_job.get("if", "")
    assert "contains(github.ref_name, 'rc')" in testpypi_if
    assert "!contains(github.ref_name, 'rc')" not in testpypi_if
    assert "github.event.inputs.target == 'testpypi'" in testpypi_if
    testpypi_perms = testpypi_job.get("permissions", {})
    assert testpypi_perms.get("id-token") == "write"

    testpypi_steps = testpypi_job.get("steps", [])
    testpypi_publish_step = next(
        (s for s in testpypi_steps if "pypa/gh-action-pypi-publish" in s.get("uses", "")), None
    )
    assert testpypi_publish_step is not None
    assert (
        testpypi_publish_step.get("with", {}).get("repository-url")
        == "https://test.pypi.org/legacy/"
    )
    assert testpypi_publish_step.get("with", {}).get("attestations") is True

    testpypi_gh_rel = next(
        (s for s in testpypi_steps if "softprops/action-gh-release" in s.get("uses", "")), None
    )
    assert testpypi_gh_rel is not None
    assert testpypi_gh_rel.get("with", {}).get("body_path") == "release-meta/release-body.md"
    assert testpypi_gh_rel.get("with", {}).get("generate_release_notes") is True

    # PyPI production publish job (non-rc v* tags + manual pypi dispatch)
    pypi_job = jobs["publish-pypi"]
    assert pypi_job.get("needs") == "build"
    assert pypi_job.get("environment", {}).get("name") == "pypi"
    pypi_if = pypi_job.get("if", "")
    assert "!contains(github.ref_name, 'rc')" in pypi_if
    assert "github.event.inputs.target == 'pypi'" in pypi_if
    pypi_perms = pypi_job.get("permissions", {})
    assert pypi_perms.get("id-token") == "write"

    pypi_steps = pypi_job.get("steps", [])
    pypi_publish_step = next(
        (s for s in pypi_steps if "pypa/gh-action-pypi-publish" in s.get("uses", "")), None
    )
    assert pypi_publish_step is not None
    assert pypi_publish_step.get("with", {}).get("attestations") is True

    pypi_gh_rel = next(
        (s for s in pypi_steps if "softprops/action-gh-release" in s.get("uses", "")), None
    )
    assert pypi_gh_rel is not None
    assert pypi_gh_rel.get("with", {}).get("body_path") == "release-meta/release-body.md"
    assert pypi_gh_rel.get("with", {}).get("generate_release_notes") is True
    assert pypi_gh_rel.get("with", {}).get("prerelease") is False


def test_github_setup_instructions() -> None:
    doc_path = REPO_ROOT / "scrum" / "github-setup.md"
    assert doc_path.is_file(), f"github-setup.md not found at {doc_path}"

    content = doc_path.read_text(encoding="utf-8")
    assert "## 8. Trusted publishing" in content
    assert "TestPyPI" in content
    assert "PyPI" in content
    assert "id-token: write" in content
    assert "release.yml" in content
    assert "writeskew==0.1.0rc1" in content
    # S5-B-03 tag protection rule
    assert "refs/tags/v*" in content
    assert "Mustaqeem-Rafi" in content
    assert "Pawanrudupa" in content


def test_release_runbook_exists_and_complete() -> None:
    doc_path = REPO_ROOT / "scrum" / "release.md"
    assert doc_path.is_file(), f"release.md not found at {doc_path}"

    content = doc_path.read_text(encoding="utf-8")
    assert "v0.1.0rc2" in content
    assert "v0.1.0" in content
    assert "pipx install" in content
    assert "SHA256SUMS.txt" in content
    assert "gh attestation verify" in content
    assert "Go / No-Go" in content
