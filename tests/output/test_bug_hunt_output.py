"""Bug hunt tests on 2 anonymized public FastAPI apps across discovery and Lane D output (S5-D-02).

Follows SECURITY.md:
- Local anonymized architectural patterns only; no remote servers contacted.
- No third-party project names or unpatched upstream bug details disclosed publicly.
"""

from __future__ import annotations

import ast
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from writeskew.core.models import (
    AppInfo,
    Boundary,
    BugClass,
    CallSite,
    Difference,
    EvidenceLevel,
    Finding,
    IdentityMode,
    NormalizedState,
    Rate,
    RequestTrace,
    Route,
    ScanReport,
    SqlEvent,
    SqlKind,
    Target,
    TimelineEvent,
)
from writeskew.discovery.catalog import Catalog, ColumnInfo, TableCatalog, UniqueIndex
from writeskew.discovery.openapi import routes_from_openapi
from writeskew.discovery.targets import find_targets
from writeskew.output import html_report, json_report, terminal, testgen


def _sql_event(
    *,
    order: int,
    kind: SqlKind,
    statement: str,
    tables: list[str],
    call_site: CallSite,
    for_update: bool = False,
) -> SqlEvent:
    return SqlEvent(
        ts_ns=order * 1_000_000,
        pid=101,
        request_id=f"req-{order}",
        connection_id=1,
        txn_seq=1,
        kind=kind,
        statement=statement,
        tables=tables,
        for_update=for_update,
        call_site=call_site,
    )


def _assert_lane_d_outputs(
    tmp_path: Path,
    *,
    app_name: str,
    routes: list[Route],
    findings: list[Finding],
    routes_changing_data: int,
) -> dict[str, str]:
    """Run terminal, HTML, JSON, and testgen pipelines and assert common invariants."""
    report = ScanReport(
        tool_version="0.0.1.dev0",
        app=AppInfo(name=app_name, stack="FastAPI, SQLAlchemy 2, PostgreSQL 16"),
        started_at=datetime(2026, 12, 2, 10, 0, tzinfo=UTC),
        duration_s=18.4,
        routes_total=len(routes),
        routes_changing_data=routes_changing_data,
        targets=len(findings),
        findings=findings,
    )

    summary = terminal.render(report)
    assert "Exit code 1." in summary
    for finding in findings:
        assert f"FAIL {finding.id} {finding.route}" in summary
        assert finding.bug_class.value.replace("_", " ") in summary

    html = html_report.render(report)
    assert not re.search(r"https?://", html)
    assert not re.search(r"<(link|iframe|img)\b", html)
    assert "@import" not in html
    for finding in findings:
        assert finding.id in html

    out_dir = tmp_path / ".writeskew"
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = json_report.write(report, out_dir)
    assert json_report.read(out_dir) == report
    assert json_path.name == json_report.FINDINGS_FILE

    route_by_key = {route.key: route for route in routes}
    generated_sources: dict[str, str] = {}
    for finding in findings:
        written = testgen.write_test(finding, tmp_path, route=route_by_key[finding.route])
        source = written.read_text(encoding="utf-8")
        ast.parse(source)
        assert "one_at_a_time(" in source
        assert "burst(" in source
        assert "same_result(" in source
        generated_sources[finding.id] = source
    return generated_sources


def _make_finding(
    *,
    finding_id: str,
    target: Target,
    boundary: list[Boundary],
    serial_metrics: dict[str, int | float | list[int]],
    burst_metrics: dict[str, int | float | list[int]],
    differences: list[Difference],
    headline: str,
    explanation: str,
) -> Finding:
    return Finding(
        id=finding_id,
        route=target.route.key,
        bug_class=target.likely_class,
        level=EvidenceLevel.REPRODUCED,
        rate=Rate(violations=2, bursts=2),
        n=20,
        smallest_n=2,
        identity=IdentityMode.MANY_USERS,
        boundary=boundary,
        serial=NormalizedState(metrics=serial_metrics),
        worst_burst=NormalizedState(metrics=burst_metrics),
        differences=differences,
        read_sql=target.read_sql,
        write_sql=target.write_sql,
        read_site=target.read_site,
        write_site=target.write_site,
        timeline=[
            TimelineEvent(
                t_ms=0.0,
                request=0,
                action="read",
                detail="reads boundary state",
                call_site=target.read_site,
            ),
            TimelineEvent(
                t_ms=0.8,
                request=1,
                action="read",
                detail="reads same stale state",
                call_site=target.read_site,
            ),
            TimelineEvent(
                t_ms=2.1,
                request=0,
                action="write",
                detail="writes update without lock",
                call_site=target.write_site,
            ),
        ],
        headline=headline,
        explanation=explanation,
    )


# ---------------------------------------------------------------------------
# App 3: Anonymized E-Commerce Promo / Coupon Redemption Service
# ---------------------------------------------------------------------------

APP3_PROMO_OPENAPI: dict[str, Any] = {
    "openapi": "3.1.0",
    "info": {"title": "Promo Redemption Service", "version": "1.0.0"},
    "paths": {
        "/api/v1/promos/{code}": {
            "get": {
                "operationId": "get_promo",
                "parameters": [
                    {"name": "code", "in": "path", "required": True, "schema": {"type": "string"}}
                ],
                "responses": {"200": {"description": "OK"}},
            }
        },
        "/api/v1/promos/{code}/redeem": {
            "post": {
                "operationId": "redeem_promo",
                "parameters": [
                    {"name": "code", "in": "path", "required": True, "schema": {"type": "string"}}
                ],
                "requestBody": {
                    "required": True,
                    "content": {
                        "application/json": {
                            "schema": {
                                "type": "object",
                                "properties": {"order_id": {"type": "integer"}},
                                "required": ["order_id"],
                            }
                        }
                    },
                },
                "responses": {"201": {"description": "Redeemed"}},
            }
        },
    },
}


def _app3_catalog() -> Catalog:
    return Catalog(
        tables={
            "promos": TableCatalog(
                name="promos",
                columns=[
                    ColumnInfo(name="id", type_name="integer", nullable=False),
                    ColumnInfo(name="code", type_name="text", nullable=False),
                    ColumnInfo(name="uses_count", type_name="integer", nullable=False),
                    ColumnInfo(name="max_uses", type_name="integer", nullable=False),
                ],
                primary_key=["id"],
                unique_indexes=[UniqueIndex(name="uq_promos_code", columns=("code",))],
            ),
            "promo_redemptions": TableCatalog(
                name="promo_redemptions",
                columns=[
                    ColumnInfo(name="id", type_name="integer", nullable=False),
                    ColumnInfo(name="promo_id", type_name="integer", nullable=False),
                    ColumnInfo(name="order_id", type_name="integer", nullable=False),
                ],
                primary_key=["id"],
            ),
        }
    )


def test_app3_promo_redemption_discovery_and_outputs(tmp_path: Path) -> None:
    routes = routes_from_openapi(APP3_PROMO_OPENAPI)
    assert [r.key for r in routes] == [
        "GET /api/v1/promos/{code}",
        "POST /api/v1/promos/{code}/redeem",
    ]
    routes[1].path_params = {"code": "SAVE20"}
    routes[1].example_body = {"order_id": 1}

    read_site = CallSite(file="app/promos.py", line=31, function="redeem_promo")
    write_site = CallSite(file="app/promos.py", line=39, function="redeem_promo")

    planted_trace = RequestTrace(
        request_id="app3-planted",
        route="POST /api/v1/promos/{code}/redeem",
        status_code=201,
        events=[
            _sql_event(
                order=1,
                kind=SqlKind.SELECT,
                statement="SELECT id, uses_count, max_uses FROM promos WHERE code = %(code)s",
                tables=["promos"],
                call_site=read_site,
            ),
            _sql_event(
                order=2,
                kind=SqlKind.UPDATE,
                statement="UPDATE promos SET uses_count = %(uses_count)s WHERE id = %(id)s",
                tables=["promos"],
                call_site=write_site,
            ),
            _sql_event(
                order=3,
                kind=SqlKind.INSERT,
                statement=(
                    "INSERT INTO promo_redemptions (promo_id, order_id) "
                    "VALUES (%(promo_id)s, %(order_id)s)"
                ),
                tables=["promo_redemptions"],
                call_site=write_site,
            ),
        ],
    )
    targets = find_targets([planted_trace], routes, _app3_catalog())
    assert len(targets) == 1
    assert targets[0].likely_class is BugClass.LIMIT_OVERRUN

    clean_trace = RequestTrace(
        request_id="app3-clean",
        route="POST /api/v1/promos/{code}/redeem",
        status_code=201,
        events=[
            _sql_event(
                order=1,
                kind=SqlKind.SELECT,
                statement=(
                    "SELECT id, uses_count, max_uses FROM promos WHERE code = %(code)s FOR UPDATE"
                ),
                tables=["promos"],
                call_site=read_site,
                for_update=True,
            ),
            _sql_event(
                order=2,
                kind=SqlKind.UPDATE,
                statement="UPDATE promos SET uses_count = %(uses_count)s WHERE id = %(id)s",
                tables=["promos"],
                call_site=write_site,
            ),
            _sql_event(
                order=3,
                kind=SqlKind.INSERT,
                statement=(
                    "INSERT INTO promo_redemptions (promo_id, order_id) "
                    "VALUES (%(promo_id)s, %(order_id)s)"
                ),
                tables=["promo_redemptions"],
                call_site=write_site,
            ),
        ],
    )
    assert find_targets([clean_trace], routes, _app3_catalog()) == []

    finding = _make_finding(
        finding_id="WS-001",
        target=targets[0],
        boundary=[
            Boundary(
                table="promos",
                where={"code": "SAVE20"},
                set={"uses_count": 9, "max_uses": 10},
                reason="1 redemption remaining before promo limit is reached.",
            )
        ],
        serial_metrics={"promo_redemptions.count": 1, "response.codes": [201, 409]},
        burst_metrics={"promo_redemptions.count": 5, "response.codes": [201]},
        differences=[Difference(metric="promo_redemptions.count", serial=1, burst=5)],
        headline=(
            "1 redemption left, 20 requests at once.\n"
            "One at a time: 1 row in promo_redemptions. At once: 5 rows."
        ),
        explanation="Lock the promo row with SELECT ... FOR UPDATE before incrementing uses_count.",
    )
    generated = _assert_lane_d_outputs(
        tmp_path,
        app_name="promo-service",
        routes=routes,
        findings=[finding],
        routes_changing_data=1,
    )
    assert "sandbox_db.seed(promos=" in generated["WS-001"]
    assert "promo_redemptions.count" in generated["WS-001"]


# ---------------------------------------------------------------------------
# App 4: Anonymized Subscription / Invoice Billing Service
# ---------------------------------------------------------------------------

APP4_BILLING_OPENAPI: dict[str, Any] = {
    "openapi": "3.1.0",
    "info": {"title": "Subscription Billing Service", "version": "1.0.0"},
    "paths": {
        "/api/v1/invoices/{invoice_id}/charge": {
            "post": {
                "operationId": "charge_invoice",
                "parameters": [
                    {
                        "name": "invoice_id",
                        "in": "path",
                        "required": True,
                        "schema": {"type": "integer"},
                    }
                ],
                "responses": {"201": {"description": "Charged"}},
            }
        },
        "/api/v1/orgs/{org_id}/members": {
            "post": {
                "operationId": "invite_member",
                "parameters": [
                    {
                        "name": "org_id",
                        "in": "path",
                        "required": True,
                        "schema": {"type": "integer"},
                    }
                ],
                "requestBody": {
                    "required": True,
                    "content": {
                        "application/json": {
                            "schema": {
                                "type": "object",
                                "properties": {"email": {"type": "string", "format": "email"}},
                                "required": ["email"],
                            }
                        }
                    },
                },
                "responses": {"201": {"description": "Invited"}},
            }
        },
    },
}


def _app4_catalog(*, protected: bool) -> Catalog:
    charge_unique = (
        [UniqueIndex(name="uq_charges_idempotency_key", columns=("idempotency_key",))]
        if protected
        else []
    )
    member_unique = (
        [UniqueIndex(name="uq_org_members_email", columns=("email",))] if protected else []
    )
    return Catalog(
        tables={
            "invoices": TableCatalog(
                name="invoices",
                columns=[
                    ColumnInfo(name="id", type_name="integer", nullable=False),
                    ColumnInfo(name="status", type_name="text", nullable=False),
                    ColumnInfo(name="amount_cents", type_name="integer", nullable=False),
                ],
                primary_key=["id"],
            ),
            "charges": TableCatalog(
                name="charges",
                columns=[
                    ColumnInfo(name="id", type_name="integer", nullable=False),
                    ColumnInfo(name="invoice_id", type_name="integer", nullable=False),
                    ColumnInfo(name="idempotency_key", type_name="text", nullable=False),
                    ColumnInfo(name="provider_ref", type_name="text", nullable=False),
                ],
                primary_key=["id"],
                unique_indexes=charge_unique,
            ),
            "org_members": TableCatalog(
                name="org_members",
                columns=[
                    ColumnInfo(name="id", type_name="integer", nullable=False),
                    ColumnInfo(name="org_id", type_name="integer", nullable=False),
                    ColumnInfo(name="email", type_name="text", nullable=False),
                ],
                primary_key=["id"],
                unique_indexes=member_unique,
            ),
        }
    )


def test_app4_billing_and_membership_discovery_and_outputs(tmp_path: Path) -> None:
    routes = routes_from_openapi(APP4_BILLING_OPENAPI)
    routes[0].path_params = {"invoice_id": 11}
    routes[1].path_params = {"org_id": 4}
    routes[1].example_body = {"email": "member@example.com"}
    charge_read = CallSite(file="app/billing.py", line=44, function="charge_invoice")
    charge_write = CallSite(file="app/billing.py", line=57, function="charge_invoice")
    member_read = CallSite(file="app/members.py", line=19, function="invite_member")
    member_write = CallSite(file="app/members.py", line=26, function="invite_member")

    planted_traces = [
        RequestTrace(
            request_id="app4-charge",
            route="POST /api/v1/invoices/{invoice_id}/charge",
            status_code=201,
            stub_calls=1,
            events=[
                _sql_event(
                    order=1,
                    kind=SqlKind.SELECT,
                    statement=(
                        "SELECT id FROM charges WHERE idempotency_key = %(idempotency_key)s"
                    ),
                    tables=["charges"],
                    call_site=charge_read,
                ),
                _sql_event(
                    order=2,
                    kind=SqlKind.INSERT,
                    statement=(
                        "INSERT INTO charges (invoice_id, idempotency_key, provider_ref) "
                        "VALUES (%(invoice_id)s, %(idempotency_key)s, %(provider_ref)s)"
                    ),
                    tables=["charges"],
                    call_site=charge_write,
                ),
            ],
        ),
        RequestTrace(
            request_id="app4-member",
            route="POST /api/v1/orgs/{org_id}/members",
            status_code=201,
            events=[
                _sql_event(
                    order=1,
                    kind=SqlKind.SELECT,
                    statement="SELECT id FROM org_members WHERE email = %(email)s",
                    tables=["org_members"],
                    call_site=member_read,
                ),
                _sql_event(
                    order=2,
                    kind=SqlKind.INSERT,
                    statement=(
                        "INSERT INTO org_members (org_id, email) VALUES (%(org_id)s, %(email)s)"
                    ),
                    tables=["org_members"],
                    call_site=member_write,
                ),
            ],
        ),
    ]

    targets = find_targets(planted_traces, routes, _app4_catalog(protected=False))
    by_route = {t.route.key: t for t in targets}
    assert by_route["POST /api/v1/invoices/{invoice_id}/charge"].likely_class is (
        BugClass.RETRY_DUPLICATION
    )
    assert by_route["POST /api/v1/orgs/{org_id}/members"].likely_class is (
        BugClass.DUPLICATE_CREATION
    )
    assert find_targets(planted_traces, routes, _app4_catalog(protected=True)) == []

    f_charge = _make_finding(
        finding_id="WS-001",
        target=by_route["POST /api/v1/invoices/{invoice_id}/charge"],
        boundary=[
            Boundary(
                table="invoices",
                where={"id": 11},
                set={"status": "open"},
                reason="Open invoice eligible for a single charge.",
            )
        ],
        serial_metrics={"stub.payments.calls": 1, "response.codes": [201, 409]},
        burst_metrics={"stub.payments.calls": 3, "response.codes": [201]},
        differences=[Difference(metric="stub.payments.calls", serial=1, burst=3)],
        headline=(
            "20 retries with the same Idempotency-Key.\n"
            "One at a time: 1 payment call. At once: 3 payment calls."
        ),
        explanation=(
            "Lock the invoice row and store the idempotency key before calling the provider."
        ),
    )
    f_member = _make_finding(
        finding_id="WS-002",
        target=by_route["POST /api/v1/orgs/{org_id}/members"],
        boundary=[
            Boundary(
                table="org_members",
                where={"email": "member@example.com"},
                set={},
                reason="Email does not exist before the burst.",
            )
        ],
        serial_metrics={"org_members.count": 1, "response.codes": [201, 409]},
        burst_metrics={"org_members.count": 2, "response.codes": [201]},
        differences=[Difference(metric="org_members.count", serial=1, burst=2)],
        headline=(
            "20 requests with the same email.\n"
            "One at a time: 1 row in org_members. At once: 2 rows."
        ),
        explanation=(
            "Add a unique constraint on org_members.email and handle IntegrityError as 409."
        ),
    )

    generated = _assert_lane_d_outputs(
        tmp_path,
        app_name="billing-service",
        routes=routes,
        findings=[f_charge, f_member],
        routes_changing_data=2,
    )
    assert "Idempotency-Key" in generated["WS-001"]
    assert "member@example.com" in generated["WS-002"]
