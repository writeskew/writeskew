"""Bug hunt tests on public FastAPI applications (Task S5-A-01 - Day 1 of 2).

Evaluates target discovery, SQL hook event tracing, and concurrency defect detection
against real-world architectural patterns found in open-source FastAPI + SQLAlchemy projects.

In accordance with SECURITY.md and ethical research standards:
- Local evaluation patterns only. No remote servers or hosted endpoints contacted.
- Project identities are anonymized (App 1: Event Ticket Reservation Service).
- Disclosures and vulnerability notes are recorded for private maintainer coordination.
"""

from __future__ import annotations

from typing import Any

from writeskew.core.models import (
    BugClass,
    CallSite,
    RequestTrace,
    SqlEvent,
    SqlKind,
)
from writeskew.discovery.catalog import Catalog, ColumnInfo, TableCatalog, UniqueIndex
from writeskew.discovery.inputs import (
    build_path_params,
    build_request_body,
)
from writeskew.discovery.openapi import routes_from_openapi
from writeskew.discovery.targets import find_targets

# ---------------------------------------------------------------------------
# App 1: Event Ticketing & Reservation Microservice (Anonymized Public Service)
# Pattern: FastAPI + SQLAlchemy 2 + PostgreSQL
# Check-then-write race: POST /events/{event_id}/reserve reads event capacity
# and decrements available_seats without row locking (LIMIT_OVERRUN).
# ---------------------------------------------------------------------------

APP1_TICKETING_OPENAPI_SPEC: dict[str, Any] = {
    "openapi": "3.1.0",
    "info": {"title": "Event Reservation Service", "version": "1.0.0"},
    "paths": {
        "/api/v1/events": {
            "post": {
                "operationId": "create_event",
                "summary": "Create a new event with total capacity",
                "requestBody": {
                    "content": {
                        "application/json": {"schema": {"$ref": "#/components/schemas/EventCreate"}}
                    },
                    "required": True,
                },
                "responses": {"201": {"description": "Event Created"}},
            },
            "get": {
                "operationId": "list_events",
                "summary": "List events",
                "responses": {"200": {"description": "OK"}},
            },
        },
        "/api/v1/events/{event_id}/reserve": {
            "post": {
                "operationId": "reserve_ticket",
                "summary": "Reserve seats for an event",
                "parameters": [
                    {
                        "name": "event_id",
                        "in": "path",
                        "required": True,
                        "schema": {"type": "integer", "title": "Event ID"},
                    }
                ],
                "requestBody": {
                    "content": {
                        "application/json": {
                            "schema": {"$ref": "#/components/schemas/ReservationRequest"}
                        }
                    },
                    "required": True,
                },
                "responses": {
                    "200": {"description": "Reservation confirmed"},
                    "400": {"description": "Sold out"},
                },
            }
        },
        "/api/v1/reservations/{reservation_id}/cancel": {
            "post": {
                "operationId": "cancel_reservation",
                "summary": "Cancel reservation and refund ticket count",
                "parameters": [
                    {
                        "name": "reservation_id",
                        "in": "path",
                        "required": True,
                        "schema": {"type": "integer", "title": "Reservation ID"},
                    }
                ],
                "responses": {"200": {"description": "Reservation cancelled"}},
            }
        },
    },
    "components": {
        "schemas": {
            "EventCreate": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "example": "Tech Summit 2026"},
                    "total_capacity": {"type": "integer", "minimum": 1, "example": 100},
                    "price_cents": {"type": "integer", "example": 2500},
                },
                "required": ["title", "total_capacity", "price_cents"],
            },
            "ReservationRequest": {
                "type": "object",
                "properties": {
                    "quantity": {"type": "integer", "minimum": 1, "maximum": 10, "example": 1},
                    "attendee_email": {
                        "type": "string",
                        "format": "email",
                        "example": "buyer@example.com",
                    },
                },
                "required": ["quantity", "attendee_email"],
            },
        }
    },
}


def build_app1_catalog() -> Catalog:
    """Build relational database catalog for App 1."""
    return Catalog(
        tables={
            "events": TableCatalog(
                name="events",
                columns={
                    "id": ColumnInfo(name="id", type_name="integer", nullable=False),
                    "title": ColumnInfo(name="title", type_name="varchar", nullable=False),
                    "total_capacity": ColumnInfo(
                        name="total_capacity", type_name="integer", nullable=False
                    ),
                    "available_seats": ColumnInfo(
                        name="available_seats", type_name="integer", nullable=False
                    ),
                    "price_cents": ColumnInfo(
                        name="price_cents", type_name="integer", nullable=False
                    ),
                },
                primary_key=["id"],
                foreign_keys=[],
                unique_indexes=[UniqueIndex(name="events_pkey", columns=["id"])],
                check_constraints=[
                    {
                        "name": "check_available_seats_non_negative",
                        "sqltext": "available_seats >= 0",
                    }
                ],
            ),
            "reservations": TableCatalog(
                name="reservations",
                columns={
                    "id": ColumnInfo(name="id", type_name="integer", nullable=False),
                    "event_id": ColumnInfo(name="event_id", type_name="integer", nullable=False),
                    "attendee_email": ColumnInfo(
                        name="attendee_email", type_name="varchar", nullable=False
                    ),
                    "quantity": ColumnInfo(name="quantity", type_name="integer", nullable=False),
                    "status": ColumnInfo(name="status", type_name="varchar", nullable=False),
                },
                primary_key=["id"],
                foreign_keys=[
                    {
                        "name": "fk_reservations_event_id",
                        "constrained_columns": ["event_id"],
                        "referred_table": "events",
                        "referred_columns": ["id"],
                    }
                ],
                unique_indexes=[UniqueIndex(name="reservations_pkey", columns=["id"])],
                check_constraints=[],
            ),
        }
    )


def test_app1_route_extraction_and_changing_routes() -> None:
    """App 1: Validates that all data-changing routes are mapped."""
    routes = routes_from_openapi(APP1_TICKETING_OPENAPI_SPEC)
    assert len(routes) == 4

    changing = [r for r in routes if r.changes_data]
    assert len(changing) == 3

    reserve_route = next(r for r in routes if r.path == "/api/v1/events/{event_id}/reserve")
    assert reserve_route.method == "POST"
    assert reserve_route.changes_data is True
    assert reserve_route.request_schema is not None


def test_app1_input_generation_and_path_hydration() -> None:
    """App 1: Validates that synthetic input generation creates valid reservation payloads."""
    routes = routes_from_openapi(APP1_TICKETING_OPENAPI_SPEC)
    reserve_route = next(r for r in routes if r.path == "/api/v1/events/{event_id}/reserve")

    # Path parameter hydration
    params = build_path_params(reserve_route)
    assert "event_id" in params
    assert isinstance(params["event_id"], int)

    # Body generation
    body = build_request_body(reserve_route)
    assert body is not None
    assert "quantity" in body
    assert isinstance(body["quantity"], int)
    assert "attendee_email" in body
    assert "@" in body["attendee_email"]


def test_app1_vulnerable_check_then_write_target_detection() -> None:
    """App 1: Detects unprotected read of available_seats followed by UPDATE and INSERT."""
    routes = routes_from_openapi(APP1_TICKETING_OPENAPI_SPEC)
    reserve_route = next(r for r in routes if r.path == "/api/v1/events/{event_id}/reserve")
    catalog = build_app1_catalog()

    # Vulnerable trace: SELECT without FOR UPDATE -> UPDATE events -> INSERT reservation
    update_stmt = "UPDATE events SET available_seats = %(new_seats)s WHERE id = %(event_id)s"
    insert_stmt = (
        "INSERT INTO reservations (id, event_id, attendee_email, quantity, status) "
        "VALUES (%(id)s, %(event_id)s, %(attendee_email)s, %(quantity)s, %(status)s)"
    )

    trace = RequestTrace(
        request_id="app1-probe-01",
        route=reserve_route.key,
        status_code=200,
        events=[
            SqlEvent(
                ts_ns=1000,
                pid=101,
                request_id="app1-probe-01",
                connection_id=1,
                txn_seq=1,
                kind=SqlKind.SELECT,
                statement="SELECT available_seats FROM events WHERE id = %(event_id)s",
                parameters={"event_id": 1},
                tables=["events"],
                for_update=False,
                call_site=CallSite(
                    file="app/services/reservation.py", line=34, function="reserve_ticket"
                ),
            ),
            SqlEvent(
                ts_ns=2000,
                pid=101,
                request_id="app1-probe-01",
                connection_id=1,
                txn_seq=1,
                kind=SqlKind.UPDATE,
                statement=update_stmt,
                parameters={"new_seats": 0, "event_id": 1},
                tables=["events"],
                for_update=False,
                call_site=CallSite(
                    file="app/services/reservation.py", line=42, function="reserve_ticket"
                ),
            ),
            SqlEvent(
                ts_ns=3000,
                pid=101,
                request_id="app1-probe-01",
                connection_id=1,
                txn_seq=1,
                kind=SqlKind.INSERT,
                statement=insert_stmt,
                parameters={
                    "id": 1,
                    "event_id": 1,
                    "attendee_email": "buyer@example.com",
                    "quantity": 1,
                    "status": "confirmed",
                },
                tables=["reservations"],
                for_update=False,
                call_site=CallSite(
                    file="app/services/reservation.py", line=48, function="reserve_ticket"
                ),
            ),
        ],
    )

    targets = find_targets([trace], [reserve_route], catalog)
    assert len(targets) == 1
    t = targets[0]
    assert t.table == "events"
    assert t.likely_class == BugClass.LIMIT_OVERRUN
    assert "events.available_seats" in t.checked_columns
    assert t.read_site is not None and t.read_site.line == 34
    assert t.write_site is not None and t.write_site.line == 42
    assert "reads" in t.reason and "writes" in t.reason


def test_app1_protected_with_for_update_emits_no_targets() -> None:
    """App 1: When row lock (SELECT FOR UPDATE) is applied, target is ruled safe."""
    routes = routes_from_openapi(APP1_TICKETING_OPENAPI_SPEC)
    reserve_route = next(r for r in routes if r.path == "/api/v1/events/{event_id}/reserve")
    catalog = build_app1_catalog()

    update_stmt = "UPDATE events SET available_seats = %(new_seats)s WHERE id = %(event_id)s"

    # Protected trace: SELECT ... FOR UPDATE
    trace = RequestTrace(
        request_id="app1-probe-safe",
        route=reserve_route.key,
        status_code=200,
        events=[
            SqlEvent(
                ts_ns=1000,
                pid=101,
                request_id="app1-probe-safe",
                connection_id=1,
                txn_seq=1,
                kind=SqlKind.SELECT,
                statement="SELECT available_seats FROM events WHERE id = %(event_id)s FOR UPDATE",
                parameters={"event_id": 1},
                tables=["events"],
                for_update=True,
                call_site=CallSite(
                    file="app/services/reservation.py", line=34, function="reserve_ticket"
                ),
            ),
            SqlEvent(
                ts_ns=2000,
                pid=101,
                request_id="app1-probe-safe",
                connection_id=1,
                txn_seq=1,
                kind=SqlKind.UPDATE,
                statement=update_stmt,
                parameters={"new_seats": 0, "event_id": 1},
                tables=["events"],
                for_update=False,
                call_site=CallSite(
                    file="app/services/reservation.py", line=42, function="reserve_ticket"
                ),
            ),
        ],
    )

    targets = find_targets([trace], [reserve_route], catalog)
    assert len(targets) == 0, "Protected row lock must not be flagged as a target"
