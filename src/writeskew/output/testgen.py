"""Generate failing pytest regression tests for findings (FR-24, S3-D-01)."""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path
from typing import Any

from writeskew import __version__
from writeskew.core.models import BugClass, Finding, HttpRequest, Route
from writeskew.pipeline import _concrete_path
from writeskew.testing import _parse_request

__all__ = ["render_test", "route_slug", "test_path_for", "write_test"]


def route_slug(route_key: str) -> str:
    """Turn a route key like ``'POST /wallet/deposit'`` into ``'wallet_deposit'``."""
    path = route_key.strip().split()[-1] if route_key.strip() else ""
    stripped = re.sub(r"\{[^}]*\}", "", path)
    tokens = re.findall(r"[a-zA-Z0-9]+", stripped.lower())
    return "_".join(tokens) if tokens else "root"


def test_path_for(finding: Finding) -> str:
    """Return the relative pytest file path for ``finding``."""
    fid = finding.id.lower().replace("-", "_")
    return f"tests/writeskew/test_{fid}_{route_slug(finding.route)}.py"


test_path_for.__test__ = False  # imported into test modules; not a pytest test case


def _seed_call(finding: Finding) -> str:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for boundary in finding.boundary:
        if boundary.set:
            grouped[boundary.table].append({**boundary.where, **boundary.set})
    if not grouped:
        return "sandbox_db.seed()"
    args = ", ".join(f"{table}={rows!r}" for table, rows in grouped.items())
    return f"sandbox_db.seed({args})"


def _infer_body(finding: Finding) -> dict[str, Any] | None:
    route_lower = finding.route.lower()
    metrics = [diff.metric for diff in finding.differences]

    if finding.bug_class == BugClass.LOST_UPDATE:
        if "points" in route_lower or any(".points." in m for m in metrics):
            return {"points": 25}
        if (
            "deposit" in route_lower
            or "wallet" in route_lower
            or any(".balance." in m for m in metrics)
        ):
            return {"amount": 50}

    if finding.bug_class == BugClass.DUPLICATE_CREATION:
        for boundary in finding.boundary:
            if "email" in boundary.where:
                return {"email": boundary.where["email"], "name": "writeskew"}
        if "signup" in route_lower or any(m.startswith("users.") for m in metrics):
            return {"email": "ws-generated@example.com", "name": "writeskew"}

    if finding.bug_class == BugClass.RETRY_DUPLICATION and (
        "payment" in route_lower or "stub.payments.calls" in metrics
    ):
        return {"amount": 1000, "currency": "usd"}

    for boundary in finding.boundary:
        if "code" in boundary.where:
            return {"code": boundary.where["code"]}
        if "id" in boundary.where:
            singular = boundary.table[:-1] if boundary.table.endswith("s") else boundary.table
            body: dict[str, Any] = {f"{singular}_id": boundary.where["id"]}
            if finding.bug_class == BugClass.LIMIT_OVERRUN and any(
                diff.metric.endswith(".qty.sum") for diff in finding.differences
            ):
                body["qty"] = 1
            return body
    return None


def _request_tuple(
    finding: Finding,
    request: HttpRequest | tuple[Any, ...] | None,
    route: Route | None,
) -> tuple[Any, ...]:
    if request is not None:
        method, path, body, headers = _parse_request(request)
        if headers:
            return (method, path, body, headers)
        if body is not None:
            return (method, path, body)
        return (method, path)

    if route is not None:
        path = _concrete_path(route)
        headers = dict(route.headers)
        if finding.bug_class == BugClass.RETRY_DUPLICATION and not any(
            k.lower() == "idempotency-key" for k in headers
        ):
            headers["Idempotency-Key"] = (
                f"ws-retry-{route.method.lower()}-{route_slug(finding.route)}"
            )
        if headers:
            return (route.method.upper(), path, route.example_body, headers)
        if route.example_body is not None:
            return (route.method.upper(), path, route.example_body)
        return (route.method.upper(), path)

    parts = finding.route.strip().split(None, 1)
    method = parts[0].upper() if len(parts) == 2 else "POST"
    path = parts[1] if len(parts) == 2 else finding.route.strip()
    body = _infer_body(finding)
    if finding.bug_class == BugClass.RETRY_DUPLICATION:
        headers = {"Idempotency-Key": f"ws-retry-{method.lower()}-{route_slug(finding.route)}"}
        return (method, path, body, headers)
    return (method, path, body) if body is not None else (method, path)


def render_test(
    finding: Finding,
    *,
    request: HttpRequest | tuple[Any, ...] | None = None,
    route: Route | None = None,
    attempts: int = 10,
    n: int | None = None,
) -> str:
    """Render the pytest regression test file source for ``finding``."""
    rel_path = test_path_for(finding)
    fid = finding.id.lower().replace("-", "_")
    func_name = f"test_{fid}_{route_slug(finding.route)}"
    seed_line = _seed_call(finding)
    req_tuple = _request_tuple(finding, request, route)
    n_val = finding.n if n is None else n
    compare_metrics = [diff.metric for diff in finding.differences] or ["response.codes"]

    lines = [
        f"# {rel_path}, generated by writeskew {__version__}",
        f'"""Timing-based regression test for {finding.id} ({finding.route}, '
        f"{finding.bug_class.value}).",
        "",
        "Repeats the burst across attempts because triggering a race window depends on timing,",
        "and prints the reproduction rate on failure.",
        '"""',
        "",
        "from writeskew.testing import burst, one_at_a_time, same_result",
        "",
        "",
        f"def {func_name}(app_client, sandbox_db):",
        f'    """Timing-based race check for {finding.route}: '
        'prints the reproduction rate on failure."""',
        f"    {seed_line}",
        f"    request = {req_tuple!r}",
        f"    serial = one_at_a_time(app_client, request, n={n_val}, db=sandbox_db)",
        f"    together = burst(app_client, request, n={n_val}, db=sandbox_db, attempts={attempts})",
        f"    assert same_result(serial, together, compare={compare_metrics!r})",
        "",
    ]
    return "\n".join(lines)


def write_test(
    finding: Finding,
    app_dir: Path,
    *,
    request: HttpRequest | tuple[Any, ...] | None = None,
    route: Route | None = None,
    attempts: int = 10,
    n: int | None = None,
) -> Path:
    """Write the generated pytest file under ``app_dir`` and return its path."""
    target = Path(app_dir) / test_path_for(finding)
    target.parent.mkdir(parents=True, exist_ok=True)
    content = render_test(finding, request=request, route=route, attempts=attempts, n=n)
    target.write_text(content, encoding="utf-8")
    return target
