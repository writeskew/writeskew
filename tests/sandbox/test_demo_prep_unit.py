"""Unit tests for the S5-B-04 release & demo-machine prep helper (scripts/demo_prep.py)."""

from __future__ import annotations

import io
import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import demo_prep  # noqa: E402


def test_repo_racebench_and_demo_assets_present() -> None:
    rb = demo_prep.check_racebench_apps(REPO_ROOT)
    assert rb.ok, rb.detail

    assets = demo_prep.check_demo_assets(REPO_ROOT, require_clips=False)
    demo_asset_check = next(c for c in assets if c.name == "demo_assets")
    assert demo_asset_check.ok, demo_asset_check.detail


def test_dry_run_passes_on_repo() -> None:
    report = demo_prep.run_prep(REPO_ROOT, dry_run=True, require_pypi=False, require_clips=False)
    assert report.all_ok, [(c.name, c.detail) for c in report.checks if not c.ok]


def test_require_clips_fails_when_clips_absent(tmp_path: Path) -> None:
    for rel in demo_prep.REQUIRED_ASSETS:
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("ok", encoding="utf-8")

    res = demo_prep.check_demo_assets(tmp_path, require_clips=True)
    clip_check = next(c for c in res if c.name == "backup_clips")
    assert not clip_check.ok


def test_check_pypi_release_found_and_not_found() -> None:
    class _FakeResp:
        def __init__(self, body: dict[str, object]) -> None:
            self._buf = io.BytesIO(json.dumps(body).encode("utf-8"))

        def __enter__(self) -> _FakeResp:
            return self

        def __exit__(self, *_args: object) -> None:
            return None

        def read(self) -> bytes:
            return self._buf.read()

    live = demo_prep.check_pypi_release(
        "0.1.0",
        urlopen=lambda *_a, **_kw: _FakeResp(
            {"releases": {"0.1.0": []}, "info": {"version": "0.1.0"}}
        ),
    )
    assert live.ok

    missing = demo_prep.check_pypi_release(
        "0.1.0",
        urlopen=lambda *_a, **_kw: _FakeResp({"releases": {}, "info": {"version": "0.1.0rc2"}}),
    )
    assert not missing.ok
    assert "0.1.0rc2" in missing.detail


def test_verify_offline_html_report(tmp_path: Path) -> None:
    clean_html = tmp_path / "clean.html"
    clean_html.write_text("<html><body><h1>writeskew</h1></body></html>", encoding="utf-8")
    assert demo_prep.verify_offline_html_report(clean_html).ok

    external_html = tmp_path / "external.html"
    external_html.write_text(
        '<script src="https://cdn.example.com/x.js"></script>', encoding="utf-8"
    )
    assert not demo_prep.verify_offline_html_report(external_html).ok


def test_warm_docker_images_uses_mock_runner(tmp_path: Path) -> None:
    app_dir = tmp_path / "racebench" / "apps" / "bookshop" / "planted"
    app_dir.mkdir(parents=True)
    (app_dir / "writeskew.toml").write_text(
        '[app]\ncompose = "docker-compose.yml"\nservice = "api"\n',
        encoding="utf-8",
    )
    (app_dir / "docker-compose.yml").write_text(
        "services:\n  api:\n    image: python:3.11-slim\n",
        encoding="utf-8",
    )

    calls: list[list[str]] = []

    def fake_runner(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(list(cmd))
        return subprocess.CompletedProcess(cmd, 0, stdout="ok", stderr="")

    results = demo_prep.warm_docker_images(tmp_path, runner=fake_runner)
    assert all(r.ok for r in results), results
    assert any(c[:2] == ["docker", "pull"] for c in calls)
    assert any("compose" in c and "build" in c for c in calls)
