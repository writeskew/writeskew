"""Minimal reproduction tests for discovery hunt fixes (#198, #199, S5-A-02)."""

from __future__ import annotations

import uuid
from typing import Any

from writeskew.core.models import (
    BugClass,
    CallSite,
    RequestTrace,
    Route,
    SqlEvent,
    SqlKind,
)
from writeskew.discovery.catalog import Catalog, ColumnInfo, TableCatalog, UniqueIndex
from writeskew.discovery.inputs import (
    build_body_from_schema,
    build_path_params,
)
from writeskew.discovery.openapi import routes_from_openapi
from writeskew.discovery.targets import find_targets


class _UuidFakeSandbox:
    """Fake sandbox holding UUID primary keys without supporting PostgreSQL min(uuid)."""

    def __init__(self, rows_by_table: dict[str, tuple[str, list[str]]]) -> None:
        self.rows_by_table = rows_by_table

    def connect(self) -> Any:
        rows = self.rows_by_table

        class MockCursor:
            def __enter__(self) -> MockCursor:
                return self

            def __exit__(self, *args: Any) -> None:
                pass

            def execute(self, query: Any, params: Any = None) -> None:
                self.last_query = str(query)
                self.last_params = params

            def fetchall(self) -> list[tuple[str]]:
                return [(tbl,) for tbl in rows]

            def fetchone(self) -> tuple[Any, ...] | None:
                q = getattr(self, "last_query", "")
                if "information_schema.tables" in q:
                    return None
                if "information_schema.table_constraints" in q:
                    tbl = self.last_params[0] if self.last_params else ""
                    if tbl in rows:
                        return (rows[tbl][0],)
                    return ("id",)
                if "SELECT min(" in q:
                    raise RuntimeError("function min(uuid) does not exist")
                for tbl, (_pk_col, pks) in rows.items():
                    if tbl in q:
                        return (uuid.UUID(pks[0]),) if pks else None
                return None

        class MockConn:
            def __enter__(self) -> MockConn:
                return self

            def __exit__(self, *args: Any) -> None:
                pass

            def cursor(self) -> MockCursor:
                return MockCursor()

        return MockConn()


def test_uuid_path_param_resolves_existing_db_row() -> None:
    """Issue #198: OpenAPI UUID path parameters must resolve existing DB keys when available."""
    existing_uuid = "a1111111-2222-3333-4444-555555555555"
    spec: dict[str, Any] = {
        "openapi": "3.1.0",
        "paths": {
            "/items/{item_id}": {
                "delete": {
                    "parameters": [
                        {
                            "name": "item_id",
                            "in": "path",
                            "required": True,
                            "schema": {"type": "string", "format": "uuid"},
                        }
                    ],
                    "responses": {"200": {"description": "Deleted"}},
                }
            },
            "/items/activate/{id}": {
                "patch": {
                    "parameters": [
                        {
                            "name": "id",
                            "in": "path",
                            "required": True,
                            "schema": {"type": "string", "format": "uuid"},
                        }
                    ],
                    "responses": {"200": {"description": "Activated"}},
                }
            },
        },
    }
    catalog = Catalog(
        tables={
            "items": TableCatalog(
                name="items",
                columns=[ColumnInfo(name="id", type_name="uuid", nullable=False)],
                primary_key=["id"],
                foreign_keys=[],
                unique_indexes=[UniqueIndex(name="items_pkey", columns=["id"])],
            )
        }
    )
    sandbox = _UuidFakeSandbox({"items": ("id", [existing_uuid])})
    routes = routes_from_openapi(spec)

    for r in routes:
        params = build_path_params(r, sandbox, catalog=catalog)
        param_name = "item_id" if "item_id" in params else "id"
        assert params[param_name] == existing_uuid


def test_uuid_body_fk_resolves_existing_db_row() -> None:
    """Issue #198: UUID foreign-key fields in JSON body query existing DB rows."""
    existing_uuid = "b2222222-3333-4444-5555-666666666666"
    schema = {
        "type": "object",
        "properties": {
            "item_id": {"type": "string", "format": "uuid"},
            "note": {"type": "string"},
        },
        "required": ["item_id", "note"],
    }
    catalog = Catalog(
        tables={
            "items": TableCatalog(
                name="items",
                columns=[ColumnInfo(name="id", type_name="uuid", nullable=False)],
                primary_key=["id"],
                foreign_keys=[],
                unique_indexes=[UniqueIndex(name="items_pkey", columns=["id"])],
            )
        }
    )
    sandbox = _UuidFakeSandbox({"items": ("id", [existing_uuid])})
    body = build_body_from_schema(schema, sandbox=sandbox, catalog=catalog)
    assert body["item_id"] == existing_uuid


def test_select_then_delete_toctou_detected_and_for_update_protected() -> None:
    """Issue #199: find_targets detects unprotected SELECT -> DELETE TOCTOU races."""
    route = Route(method="DELETE", path="/items/{item_id}", changes_data=True)
    catalog = Catalog(
        tables={
            "items": TableCatalog(
                name="items",
                columns=[
                    ColumnInfo(name="id", type_name="integer", nullable=False),
                    ColumnInfo(name="status", type_name="varchar", nullable=False),
                ],
                primary_key=["id"],
                foreign_keys=[],
                unique_indexes=[UniqueIndex(name="items_pkey", columns=["id"])],
            )
        }
    )

    vulnerable_trace = RequestTrace(
        request_id="del-vuln-1",
        route=route.key,
        status_code=200,
        events=[
            SqlEvent(
                ts_ns=100,
                pid=1,
                request_id="del-vuln-1",
                connection_id=10,
                txn_seq=1,
                kind=SqlKind.SELECT,
                statement="SELECT id, status FROM items WHERE id = %(id)s",
                parameters={"id": 1},
                tables=["items"],
                for_update=False,
                call_site=CallSite(file="app/items.py", line=19, function="delete_item"),
            ),
            SqlEvent(
                ts_ns=200,
                pid=1,
                request_id="del-vuln-1",
                connection_id=10,
                txn_seq=1,
                kind=SqlKind.DELETE,
                statement="DELETE FROM items WHERE id = %(id)s",
                parameters={"id": 1},
                tables=["items"],
                for_update=False,
                call_site=CallSite(file="app/items.py", line=24, function="delete_item"),
            ),
        ],
    )

    targets = find_targets([vulnerable_trace], [route], catalog)
    assert len(targets) == 1
    assert targets[0].table == "items"
    assert targets[0].likely_class == BugClass.LOST_UPDATE
    assert targets[0].read_site is not None and targets[0].read_site.line == 19
    assert targets[0].write_site is not None and targets[0].write_site.line == 24

    protected_trace = RequestTrace(
        request_id="del-safe-1",
        route=route.key,
        status_code=200,
        events=[
            vulnerable_trace.events[0].model_copy(
                update={
                    "statement": "SELECT id, status FROM items WHERE id = %(id)s FOR UPDATE",
                    "for_update": True,
                }
            ),
            vulnerable_trace.events[1],
        ],
    )
    assert find_targets([protected_trace], [route], catalog) == []
