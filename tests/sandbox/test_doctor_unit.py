"""Unit tests for `writeskew doctor` (Lane B, FR-7, FR-8).

No Docker daemon needed. Uses injected runners to verify every decision path:
Docker availability, Compose versions, egress permutations, and worker counts.
"""

from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path

from writeskew.sandbox.compose import DockerSandbox
from writeskew.sandbox.doctor import (
    ConcurrencyResult,
    DoctorResult,
    DoctorStatus,
    RequestEvent,
    check_compose,
    check_concurrency,
    check_docker,
    check_egress,
    check_workers,
    concurrency_scan_warning,
    find_candidate_routes,
    max_in_progress,
    parse_request_events,
    run_doctor,
    verdict,
)


def _make_fake_runner(responses: dict[tuple[str, ...], subprocess.CompletedProcess[str]]):
    """Create a runner that matches command prefixes and returns pre-cooked responses."""

    def runner(cmd: list[str], *args, **kwargs) -> subprocess.CompletedProcess[str]:
        # Exact match
        t_cmd = tuple(cmd)
        if t_cmd in responses:
            return responses[t_cmd]
        # Match by first N elements
        for key, resp in responses.items():
            if len(key) <= len(cmd) and tuple(cmd[: len(key)]) == key:
                return resp
        # Default fallback: return empty success
        return subprocess.CompletedProcess(cmd, returncode=0, stdout="", stderr="")

    return runner


def test_egress_probe_stdlib_purity() -> None:
    """AC: egress_probe.py must use standard library modules only."""
    probe_path = (
        Path(__file__).resolve().parents[2] / "src" / "writeskew" / "sandbox" / "egress_probe.py"
    )
    tree = ast.parse(probe_path.read_text(encoding="utf-8"))
    imported_modules: set[str] = set()

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported_modules.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported_modules.add(node.module.split(".")[0])

    # sys.stdlib_module_names is available in Python >= 3.10
    stdlib_names = sys.stdlib_module_names
    for mod in imported_modules:
        if mod == "__future__":
            continue
        assert mod in stdlib_names, f"Non-stdlib import found in egress_probe: {mod}"


def test_check_docker_success() -> None:
    runner = _make_fake_runner(
        {("docker", "info"): subprocess.CompletedProcess(["docker", "info"], 0, stdout="OK")}
    )
    res = check_docker(runner=runner)
    assert res.name == "docker"
    assert res.status == DoctorStatus.PASS
    assert "reachable" in res.detail


def test_check_docker_failure() -> None:
    runner = _make_fake_runner(
        {
            ("docker", "info"): subprocess.CompletedProcess(
                ["docker", "info"], 1, stderr="Cannot connect"
            )
        }
    )
    res = check_docker(runner=runner)
    assert res.name == "docker"
    assert res.status == DoctorStatus.FAIL
    assert "not reachable" in res.detail


def test_check_docker_exception() -> None:
    def failing_runner(*args, **kwargs):
        raise OSError("Executable not found")

    res = check_docker(runner=failing_runner)
    assert res.status == DoctorStatus.FAIL
    assert "Executable not found" in res.detail


def test_check_compose_v2_short() -> None:
    runner = _make_fake_runner(
        {
            ("docker", "compose", "version", "--short"): subprocess.CompletedProcess(
                ["docker", "compose"], 0, stdout="5.5.1"
            )
        }
    )
    res = check_compose(runner=runner)
    assert res.status == DoctorStatus.PASS
    assert res.detail == "Docker Compose v2 (5.5.1)"


def test_check_compose_v2_long() -> None:
    runner = _make_fake_runner(
        {
            ("docker", "compose", "version", "--short"): subprocess.CompletedProcess(
                ["docker", "compose"], 1, stdout="", stderr="unknown flag: --short"
            ),
            ("docker", "compose", "version"): subprocess.CompletedProcess(
                ["docker", "compose"], 0, stdout="Docker Compose version v2.29.1"
            ),
        }
    )
    res = check_compose(runner=runner)
    assert res.status == DoctorStatus.PASS
    assert res.detail == "Docker Compose v2 (2.29.1)"


def test_check_compose_v1_rejected() -> None:
    runner = _make_fake_runner(
        {
            ("docker", "compose", "version", "--short"): subprocess.CompletedProcess(
                ["docker", "compose"], 0, stdout="1.29.2"
            )
        }
    )
    res = check_compose(runner=runner)
    assert res.status == DoctorStatus.FAIL
    assert "required" in res.detail
    assert "1.29.2" in res.detail


def test_check_compose_missing() -> None:
    runner = _make_fake_runner(
        {
            ("docker", "compose", "version", "--short"): subprocess.CompletedProcess(
                ["docker", "compose"], 1, stderr="docker: unknown command"
            ),
            ("docker", "compose", "version"): subprocess.CompletedProcess(
                ["docker", "compose"], 1, stderr="docker: unknown command"
            ),
        }
    )
    res = check_compose(runner=runner)
    assert res.status == DoctorStatus.FAIL
    assert "missing" in res.detail


def test_check_workers_pass(tmp_path: Path) -> None:
    app_dir = Path("racebench/apps/bookshop/planted").resolve()
    sb = DockerSandbox(app_dir)
    runner = _make_fake_runner(
        {
            (*sb._base_compose_cmd(), "exec"): subprocess.CompletedProcess(
                ["docker", "compose", "exec"], 0, stdout="5\n"
            )
        }
    )
    res = check_workers(sb, runner=runner)
    assert res.name == "workers"
    assert res.status == DoctorStatus.PASS
    assert res.detail == "info: app server runs 5 worker processes (not used for the verdict)"


def test_check_workers_few_still_passes(tmp_path: Path) -> None:
    """AC: Worker count is demoted to informational and always reports PASS."""
    app_dir = Path("racebench/apps/bookshop/planted").resolve()
    sb = DockerSandbox(app_dir)
    runner = _make_fake_runner(
        {
            (*sb._base_compose_cmd(), "exec"): subprocess.CompletedProcess(
                ["docker", "compose", "exec"], 0, stdout="3\n"
            )
        }
    )
    res = check_workers(sb, runner=runner)
    assert res.status == DoctorStatus.PASS
    assert res.detail == "info: app server runs 3 worker processes (not used for the verdict)"


def test_check_workers_unknown_still_passes(tmp_path: Path) -> None:
    """AC: Unknown worker count reports PASS as informational."""
    app_dir = Path("racebench/apps/bookshop/planted").resolve()
    sb = DockerSandbox(app_dir)
    runner = _make_fake_runner(
        {
            (*sb._base_compose_cmd(), "exec"): subprocess.CompletedProcess(
                ["docker", "compose", "exec"], 1, stdout="", stderr="No such container"
            )
        }
    )
    res = check_workers(sb, runner=runner)
    assert res.status == DoctorStatus.PASS
    assert res.detail == "info: worker count unknown"


def test_check_egress_pass(tmp_path: Path) -> None:
    app_dir = Path("racebench/apps/bookshop/planted").resolve()
    sb = DockerSandbox(app_dir)

    sandbox_json = '{"reached": [], "blocked": {"dns example.com": "gaierror"}}'
    control_json = '{"reached": ["dns example.com", "tcp 1.1.1.1:443"], "blocked": {}}'

    runner = _make_fake_runner(
        {
            (*sb._base_compose_cmd(), "run"): subprocess.CompletedProcess(
                ["docker", "compose", "run"], 0, stdout=sandbox_json
            ),
            (*sb._base_compose_cmd(), "images"): subprocess.CompletedProcess(
                ["docker", "compose", "images"], 0, stdout="img123\n"
            ),
            ("docker", "run"): subprocess.CompletedProcess(
                ["docker", "run"], 1, stdout=control_json
            ),
        }
    )

    res = check_egress(sb, runner=runner)
    assert res.name == "egress"
    assert res.status == DoctorStatus.PASS
    assert "egress blocked" in res.detail
    assert len(res.sublines) == 2
    assert "sandbox" in res.sublines[0]
    assert "control" in res.sublines[1]


def test_check_egress_fail_sandbox_leaked(tmp_path: Path) -> None:
    app_dir = Path("racebench/apps/bookshop/planted").resolve()
    sb = DockerSandbox(app_dir)

    sandbox_json = '{"reached": ["dns example.com"], "blocked": {}}'
    control_json = '{"reached": ["dns example.com"], "blocked": {}}'

    runner = _make_fake_runner(
        {
            (*sb._base_compose_cmd(), "run"): subprocess.CompletedProcess(
                ["docker", "compose", "run"], 1, stdout=sandbox_json
            ),
            (*sb._base_compose_cmd(), "images"): subprocess.CompletedProcess(
                ["docker", "compose", "images"], 0, stdout="img123\n"
            ),
            ("docker", "run"): subprocess.CompletedProcess(
                ["docker", "run"], 1, stdout=control_json
            ),
        }
    )

    res = check_egress(sb, runner=runner)
    assert res.status == DoctorStatus.FAIL
    assert "egress NOT blocked" in res.detail


def test_check_egress_not_proven_host_offline(tmp_path: Path) -> None:
    """AC: Offline host gives NOT_PROVEN, never PASS."""
    app_dir = Path("racebench/apps/bookshop/planted").resolve()
    sb = DockerSandbox(app_dir)

    sandbox_json = '{"reached": [], "blocked": {"dns example.com": "gaierror"}}'
    control_json = '{"reached": [], "blocked": {"dns example.com": "gaierror"}}'

    runner = _make_fake_runner(
        {
            (*sb._base_compose_cmd(), "run"): subprocess.CompletedProcess(
                ["docker", "compose", "run"], 0, stdout=sandbox_json
            ),
            (*sb._base_compose_cmd(), "images"): subprocess.CompletedProcess(
                ["docker", "compose", "images"], 0, stdout="img123\n"
            ),
            ("docker", "run"): subprocess.CompletedProcess(
                ["docker", "run"], 0, stdout=control_json
            ),
        }
    )

    res = check_egress(sb, runner=runner)
    assert res.status == DoctorStatus.NOT_PROVEN
    assert "host has no internet, block not proven" in res.detail


def test_run_doctor_orchestrator_all_pass(monkeypatch) -> None:
    app_dir = Path("racebench/apps/bookshop/planted").resolve()
    sb = DockerSandbox(app_dir)

    sandbox_json = '{"reached": [], "blocked": {}}'
    control_json = '{"reached": ["dns example.com"], "blocked": {}}'

    up_called = False
    down_called = False

    def fake_up():
        nonlocal up_called
        up_called = True

    def fake_down():
        nonlocal down_called
        down_called = True

    monkeypatch.setattr(DockerSandbox, "up", lambda self: fake_up())
    monkeypatch.setattr(DockerSandbox, "down", lambda self: fake_down())

    runner = _make_fake_runner(
        {
            ("docker", "info"): subprocess.CompletedProcess(["docker", "info"], 0, stdout="OK"),
            ("docker", "compose", "version", "--short"): subprocess.CompletedProcess(
                ["docker", "compose"], 0, stdout="5.5.1"
            ),
            (*sb._base_compose_cmd(), "ps", "--services", "--filter", "status=running"): (
                subprocess.CompletedProcess(["docker", "compose", "ps"], 0, stdout="")
            ),
            (*sb._base_compose_cmd(), "run"): subprocess.CompletedProcess(
                ["docker", "compose", "run"], 0, stdout=sandbox_json
            ),
            (*sb._base_compose_cmd(), "images"): subprocess.CompletedProcess(
                ["docker", "compose", "images"], 0, stdout="img123\n"
            ),
            ("docker", "run"): subprocess.CompletedProcess(
                ["docker", "run"], 1, stdout=control_json
            ),
            (*sb._base_compose_cmd(), "exec"): subprocess.CompletedProcess(
                ["docker", "compose", "exec"], 0, stdout="4\n"
            ),
        }
    )

    monkeypatch.setattr(
        "writeskew.sandbox.doctor.measure_concurrency",
        lambda *a, **kw: ConcurrencyResult(
            max_overlap=4,
            bursts=1,
            route="/books/1",
            status=DoctorStatus.PASS,
            message="max observed concurrency was 4 (target >= 3)",
        ),
    )

    results = run_doctor(app_dir, runner=runner)
    assert len(results) == 5
    assert [r.name for r in results] == ["docker", "compose", "egress", "concurrency", "workers"]
    assert [r.status for r in results] == [DoctorStatus.PASS] * 5
    assert up_called
    assert down_called


def test_doctor_result_tuple_unpacking() -> None:
    res = DoctorResult("docker", DoctorStatus.PASS, "Reachable", sublines=["sub1", "sub2"])
    name, status, detail = res
    assert name == "docker"
    assert status == DoctorStatus.PASS
    assert detail == "Reachable"
    assert len(res) == 3
    assert res.sublines == ("sub1", "sub2")
    assert res == ("docker", DoctorStatus.PASS, "Reachable")


# ---------------------------------------------------------------------------
# S3-B-03 Concurrency unit tests
# ---------------------------------------------------------------------------


def test_max_in_progress_empty() -> None:
    """AC: Empty event list yields 0 concurrency."""
    assert max_in_progress([]) == 0


def test_max_in_progress_single_request() -> None:
    """AC: Single request yields concurrency 1."""
    events = [
        RequestEvent(request_id="r1", event_type="start", ts_ns=100),
        RequestEvent(request_id="r1", event_type="end", ts_ns=200),
    ]
    assert max_in_progress(events) == 1


def test_max_in_progress_sequential_requests_tied_timestamps() -> None:
    """AC: Sequential requests where R1 ends at T and R2 starts at T do not overlap.

    Ties must process END points before START points.
    """
    events = [
        RequestEvent(request_id="r1", event_type="start", ts_ns=100),
        RequestEvent(request_id="r1", event_type="end", ts_ns=200),
        RequestEvent(request_id="r2", event_type="start", ts_ns=200),
        RequestEvent(request_id="r2", event_type="end", ts_ns=300),
    ]
    assert max_in_progress(events) == 1


def test_max_in_progress_overlapping_two() -> None:
    """AC: Two overlapping intervals yield concurrency 2."""
    events = [
        RequestEvent(request_id="r1", event_type="start", ts_ns=100),
        RequestEvent(request_id="r2", event_type="start", ts_ns=150),
        RequestEvent(request_id="r1", event_type="end", ts_ns=250),
        RequestEvent(request_id="r2", event_type="end", ts_ns=300),
    ]
    assert max_in_progress(events) == 2


def test_max_in_progress_concurrency_four() -> None:
    """AC: Four overlapping intervals yield concurrency 4."""
    events = [
        RequestEvent(request_id="r1", event_type="start", ts_ns=100),
        RequestEvent(request_id="r2", event_type="start", ts_ns=110),
        RequestEvent(request_id="r3", event_type="start", ts_ns=120),
        RequestEvent(request_id="r4", event_type="start", ts_ns=130),
        RequestEvent(request_id="r1", event_type="end", ts_ns=200),
        RequestEvent(request_id="r2", event_type="end", ts_ns=210),
        RequestEvent(request_id="r3", event_type="end", ts_ns=220),
        RequestEvent(request_id="r4", event_type="end", ts_ns=230),
    ]
    assert max_in_progress(events) == 4


def test_max_in_progress_unmatched_start_lasts_until_last_timestamp() -> None:
    """AC: Unmatched start event counts as active until the last timestamp seen."""
    events = [
        RequestEvent(request_id="r1", event_type="start", ts_ns=100),  # no end
        RequestEvent(request_id="r2", event_type="start", ts_ns=150),
        RequestEvent(request_id="r2", event_type="end", ts_ns=200),
    ]
    assert max_in_progress(events) == 2


def test_parse_request_events_filters_correctly() -> None:
    """AC: parse_request_events filters out non-start/end and invalid lines."""
    raw_lines = [
        '{"statement": "-- request start", "request_id": "req-1", "ts_ns": 1000}',
        '{"statement": "SELECT 1 FROM books", "request_id": "req-1", "ts_ns": 1050}',
        '{"statement": "-- request end", "request_id": "req-1", "ts_ns": 2000}',
        '{"statement": "-- request start", "ts_ns": 3000}',  # missing request_id
        "this is not valid json",
        '{"statement": "COMMIT", "request_id": "req-1", "ts_ns": 2010}',
    ]
    events = parse_request_events(raw_lines)
    assert len(events) == 2
    assert events[0] == RequestEvent(request_id="req-1", event_type="start", ts_ns=1000)
    assert events[1] == RequestEvent(request_id="req-1", event_type="end", ts_ns=2000)


def test_verdict_thresholds() -> None:
    """AC: Check verdict rules for FAIL, WARN, PASS and NOT_PROVEN."""
    # NOT_PROVEN for 0
    v0, d0 = verdict(0)
    assert v0 == DoctorStatus.NOT_PROVEN
    assert "no concurrent requests measured" in d0

    # FAIL for 1 (exact required wording)
    v1, d1 = verdict(1)
    assert v1 == DoctorStatus.FAIL
    assert (
        d1
        == "your server handled one request at a time; races that production would show are hidden"
    )

    # WARN for 2 (exact required wording)
    v2, d2 = verdict(2)
    assert v2 == DoctorStatus.WARN
    assert d2 == "your server overlapped at most 2 requests; some races may be hidden"

    # PASS for 3 and 4
    v3, d3 = verdict(3)
    assert v3 == DoctorStatus.PASS
    assert d3 == "requests overlap (up to 3 at the same time)"

    v4, d4 = verdict(4)
    assert v4 == DoctorStatus.PASS
    assert d4 == "requests overlap (up to 4 at the same time)"


def test_concurrency_scan_warning_helper() -> None:
    """AC: concurrency_scan_warning returns the banner on FAIL or WARN, None otherwise."""
    fail_res = ConcurrencyResult(
        max_overlap=1, bursts=1, route="/books/1", status=DoctorStatus.FAIL, message="fail"
    )
    warn_res = ConcurrencyResult(
        max_overlap=2, bursts=1, route="/books/1", status=DoctorStatus.WARN, message="warn"
    )
    pass_res = ConcurrencyResult(
        max_overlap=4, bursts=1, route="/books/1", status=DoctorStatus.PASS, message="pass"
    )
    not_proven_res = ConcurrencyResult(
        max_overlap=0, bursts=0, route=None, status=DoctorStatus.NOT_PROVEN, message=""
    )

    w_fail = concurrency_scan_warning(fail_res)
    assert w_fail is not None
    assert (
        w_fail
        == "your server handled one request at a time; races that production would show are hidden"
    )

    w_warn = concurrency_scan_warning(warn_res)
    assert w_warn is not None
    assert w_warn == "your server overlapped at most 2 requests; some races may be hidden"

    assert concurrency_scan_warning(pass_res) is None
    assert concurrency_scan_warning(not_proven_res) is None


def test_find_candidate_routes_openapi() -> None:
    """AC: Candidate routes prefer GET without params, then GET with filled params."""
    schema = {
        "paths": {
            "/users": {"post": {}},
            "/health": {"get": {}},
            "/books/{book_id}": {
                "get": {
                    "parameters": [
                        {
                            "name": "book_id",
                            "in": "path",
                            "required": True,
                            "schema": {"type": "integer", "default": 42},
                        }
                    ]
                }
            },
            "/items/{id}": {
                "get": {
                    "parameters": [
                        {
                            "name": "id",
                            "in": "path",
                            "required": True,
                            "schema": {"type": "integer"},
                        }
                    ]
                }
            },
        }
    }
    candidates = find_candidate_routes(schema)
    assert "/health" in candidates
    assert "/books/42" in candidates or "/books/1" in candidates
    assert "/items/1" in candidates


def test_check_concurrency_no_openapi_not_proven(tmp_path: Path) -> None:
    """AC: Sandbox without openapi.json reports NOT_PROVEN."""
    app_dir = tmp_path / "app_no_openapi"
    app_dir.mkdir()
    sb = DockerSandbox(app_dir)
    res = check_concurrency(sb)
    assert res.name == "concurrency"
    assert res.status == DoctorStatus.NOT_PROVEN
    assert "could not fetch /openapi.json from driver" in res.detail
