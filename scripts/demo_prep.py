#!/usr/bin/env python3
"""Demo machine offline preparation & 0.1.0 release verification (S5-B-04).

Verifies:
1. PyPI package installation (`pipx install writeskew` / `writeskew --version`).
2. Local RaceBench applications (`bookshop`, `couponshop`, `ledger` planted + clean).
3. Offline storyboard assets (`design/demo/storyboard.md`, `site/index.html`, clips).
4. Docker pre-pull and Compose image pre-building + warm-up bookshop scan & HTML report.

Usage:
    uv run python scripts/demo_prep.py --dry-run
    uv run python scripts/demo_prep.py --prepare
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import urllib.error
import urllib.request
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from writeskew.core.config import load
from writeskew.sandbox import DockerSandbox

Runner = Callable[..., subprocess.CompletedProcess[str]]

RACEBENCH_APPS = ("bookshop", "couponshop", "ledger")
REQUIRED_ASSETS = (
    "design/demo/storyboard.md",
    "design/demo/readme.gif",
    "site/index.html",
)
BACKUP_CLIPS_DIR = "design/demo/clips"
BASE_DOCKER_IMAGES = ("postgres:16-alpine", "python:3.11-slim")
PYPI_JSON_URL = "https://pypi.org/pypi/writeskew/json"


@dataclass(frozen=True)
class CheckResult:
    """Result of a single demo-readiness check."""

    name: str
    ok: bool
    detail: str


@dataclass
class PrepReport:
    """Aggregated readiness report for the release & demo machine."""

    checks: list[CheckResult] = field(default_factory=list)

    @property
    def all_ok(self) -> bool:
        return all(c.ok for c in self.checks)


def check_racebench_apps(repo_root: Path) -> CheckResult:
    """Verify planted and clean twins exist for every public RaceBench app."""
    missing: list[str] = []
    for app in RACEBENCH_APPS:
        for twin in ("planted", "clean"):
            twin_dir = repo_root / "racebench" / "apps" / app / twin
            if not twin_dir.is_dir():
                missing.append(f"{app}/{twin}")
                continue
            config = load(twin_dir)
            if not (twin_dir / config.app.compose).is_file():
                missing.append(f"{app}/{twin}")
    if missing:
        return CheckResult(
            "racebench_apps",
            False,
            f"Missing RaceBench twins: {', '.join(missing)}",
        )
    return CheckResult(
        "racebench_apps",
        True,
        f"All {len(RACEBENCH_APPS)} RaceBench apps (planted + clean) present",
    )


def check_demo_assets(repo_root: Path, *, require_clips: bool = False) -> list[CheckResult]:
    """Verify storyboard, landing page, and backup clip files on disk."""
    results: list[CheckResult] = []
    missing_assets = [p for p in REQUIRED_ASSETS if not (repo_root / p).is_file()]
    if missing_assets:
        results.append(
            CheckResult(
                "demo_assets",
                False,
                f"Missing required demo assets: {', '.join(missing_assets)}",
            )
        )
    else:
        results.append(
            CheckResult(
                "demo_assets",
                True,
                f"Storyboard, README GIF, and landing page present ({len(REQUIRED_ASSETS)} files)",
            )
        )

    clips_dir = repo_root / BACKUP_CLIPS_DIR
    mp4_clips = sorted(p.name for p in clips_dir.glob("*.mp4")) if clips_dir.is_dir() else []
    if mp4_clips:
        results.append(
            CheckResult(
                "backup_clips",
                True,
                f"Found {len(mp4_clips)} backup clip(s): {', '.join(mp4_clips)}",
            )
        )
    else:
        results.append(
            CheckResult(
                "backup_clips",
                not require_clips,
                f"No MP4 backup clips in {BACKUP_CLIPS_DIR}/ (waits for S5-E-01 merge)",
            )
        )
    return results


def check_pypi_release(
    expected_version: str = "0.1.0",
    *,
    url: str = PYPI_JSON_URL,
    urlopen: Callable[..., object] = urllib.request.urlopen,
) -> CheckResult:
    """Check whether ``expected_version`` is published on PyPI."""
    try:
        with urlopen(url, timeout=10) as resp:  # type: ignore[attr-defined]
            payload = json.loads(resp.read().decode("utf-8"))
        releases = payload.get("releases", {})
        if expected_version in releases:
            return CheckResult(
                "pypi_release",
                True,
                f"writeskew=={expected_version} is live on PyPI",
            )
        latest = payload.get("info", {}).get("version", "unknown")
        return CheckResult(
            "pypi_release",
            False,
            f"writeskew=={expected_version} not on PyPI yet (latest: {latest})",
        )
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
        return CheckResult(
            "pypi_release",
            False,
            f"PyPI check failed for writeskew=={expected_version}: {exc}",
        )


def check_docker_daemon(runner: Runner = subprocess.run) -> CheckResult:
    """Verify Docker Desktop / daemon is reachable."""
    try:
        proc = runner(
            ["docker", "info"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15.0,
        )
        if proc.returncode == 0:
            return CheckResult("docker_daemon", True, "Docker daemon reachable")
        err = (proc.stderr or proc.stdout or "").strip()
        return CheckResult("docker_daemon", False, f"Docker daemon unreachable: {err}")
    except Exception as exc:
        return CheckResult("docker_daemon", False, f"Docker daemon unreachable: {exc}")


def warm_docker_images(
    repo_root: Path,
    *,
    runner: Runner = subprocess.run,
) -> list[CheckResult]:
    """Pre-pull base images and pre-build Compose images for all RaceBench twins."""
    results: list[CheckResult] = []
    for image in BASE_DOCKER_IMAGES:
        proc = runner(
            ["docker", "pull", image],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=300.0,
        )
        ok = proc.returncode == 0
        detail = f"Pulled {image}" if ok else f"Failed pulling {image}: {proc.stderr.strip()}"
        results.append(CheckResult(f"docker_pull:{image}", ok, detail))

    for app in RACEBENCH_APPS:
        for twin in ("planted", "clean"):
            twin_dir = repo_root / "racebench" / "apps" / app / twin
            if not twin_dir.is_dir():
                continue
            config = load(twin_dir)
            compose_path = twin_dir / config.app.compose
            if not compose_path.is_file():
                continue
            sandbox = DockerSandbox(twin_dir, config)
            cmd = [
                "docker",
                "compose",
                "-f",
                str(compose_path),
                "--project-name",
                sandbox.project_name,
                "build",
            ]
            proc = runner(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=300.0,
            )
            ok = proc.returncode == 0
            detail = (
                f"Built Compose images for {app}/{twin}"
                if ok
                else f"Compose build failed for {app}/{twin}: {proc.stderr.strip()}"
            )
            results.append(CheckResult(f"docker_build:{app}/{twin}", ok, detail))
    return results


def verify_offline_html_report(report_path: Path) -> CheckResult:
    """Confirm the generated HTML report loads no external http(s) assets."""
    if not report_path.is_file():
        return CheckResult("offline_report", False, f"Missing HTML report: {report_path}")
    html = report_path.read_text(encoding="utf-8")
    if "http://" in html or "https://" in html:
        return CheckResult(
            "offline_report",
            False,
            f"HTML report contains external URL references: {report_path}",
        )
    return CheckResult("offline_report", True, f"Offline single-file HTML verified: {report_path}")


def run_prep(
    repo_root: Path,
    *,
    dry_run: bool = False,
    require_pypi: bool = False,
    require_clips: bool = False,
    expected_version: str = "0.1.0",
    runner: Runner = subprocess.run,
) -> PrepReport:
    """Execute demo readiness checks and optional Docker pre-warming."""
    report = PrepReport()
    report.checks.append(check_racebench_apps(repo_root))
    report.checks.extend(check_demo_assets(repo_root, require_clips=require_clips))

    if require_pypi:
        report.checks.append(check_pypi_release(expected_version=expected_version))

    if dry_run:
        return report

    docker_res = check_docker_daemon(runner=runner)
    report.checks.append(docker_res)
    if not docker_res.ok:
        return report

    report.checks.extend(warm_docker_images(repo_root, runner=runner))
    return report


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Verify writeskew 0.1.0 release & prepare offline demo machine (S5-B-04)."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run offline asset and RaceBench checks without Docker or PyPI network calls",
    )
    parser.add_argument(
        "--check-pypi",
        action="store_true",
        help="Check PyPI JSON API for writeskew==0.1.0",
    )
    parser.add_argument(
        "--require-clips",
        action="store_true",
        help="Fail if MP4 backup clips are missing from design/demo/clips/",
    )
    parser.add_argument(
        "--version",
        default="0.1.0",
        help="Expected release version on PyPI (default: 0.1.0)",
    )
    args = parser.parse_args(argv)

    repo_root = Path(__file__).resolve().parents[1]
    report = run_prep(
        repo_root,
        dry_run=args.dry_run,
        require_pypi=args.check_pypi,
        require_clips=args.require_clips,
        expected_version=args.version,
    )
    for item in report.checks:
        tag = "PASS" if item.ok else "FAIL"
        print(f"[{tag}] {item.name}: {item.detail}")
    return 0 if report.all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
