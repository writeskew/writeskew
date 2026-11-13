"""Table-driven unit tests for better dry-run inputs (Lane A, S2-A-04)."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

import pytest

from writeskew.core.models import Route
from writeskew.discovery.inputs import (
    build_body_from_schema,
    build_path_params,
    build_request_body,
    generate_sample_value,
)


class FakeSandbox:
    """In-memory fake sandbox providing connection with mock tables and PK values."""

    def __init__(self, tables_and_pks: dict[str, tuple[str, int]] | None = None) -> None:
        self.tables_and_pks = tables_and_pks or {}

    def connect(self) -> Any:
        tables = self.tables_and_pks

        class MockCursor:
            def __enter__(self) -> MockCursor:
                return self

            def __exit__(self, *args: Any) -> None:
                pass

            def execute(self, query: Any, params: Any = None) -> None:
                self.last_query = str(query)
                self.last_params = params

            def fetchall(self) -> list[tuple[str]]:
                return [(tbl,) for tbl in tables]

            def fetchone(self) -> tuple[Any, ...] | None:
                if "information_schema.tables" in getattr(self, "last_query", ""):
                    if self.last_params:
                        tbl = self.last_params[0]
                        if tbl in tables:
                            return (tbl,)
                    return None

                if "information_schema.table_constraints" in getattr(self, "last_query", ""):
                    if self.last_params:
                        tbl = self.last_params[0]
                        if tbl in tables:
                            pk_col = tables[tbl][0]
                            return (pk_col,)
                    return ("id",)

                # SELECT min(col) FROM table
                for tbl, (_pk_col, min_val) in tables.items():
                    if tbl in getattr(self, "last_query", ""):
                        return (min_val,)
                return (1,)

        class MockConnection:
            def __enter__(self) -> MockConnection:
                return self

            def __exit__(self, *args: Any) -> None:
                pass

            def cursor(self) -> MockCursor:
                return MockCursor()

        return MockConnection()


# ---------------------------------------------------------------------------
# 1. Table-driven format keyword tests
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("prop_schema", "expected_check"),
    [
        (
            {"type": "string", "format": "email"},
            lambda v: "@" in v and v == "writeskew@example.com",
        ),
        (
            {"type": "string", "format": "uuid"},
            lambda v: str(uuid.UUID(v)) == v,
        ),
        (
            {"type": "string", "format": "date-time"},
            lambda v: "T" in v and v.endswith("Z"),
        ),
        (
            {"type": "string", "format": "date"},
            lambda v: len(v) == 10 and v.count("-") == 2,
        ),
        (
            {"type": "string", "format": "time"},
            lambda v: ":" in v,
        ),
        (
            {"type": "string", "format": "uri"},
            lambda v: v.startswith("https://"),
        ),
        (
            {"type": "string", "format": "hostname"},
            lambda v: "." in v and "example" in v,
        ),
        (
            {"type": "string", "format": "ipv4"},
            lambda v: v == "127.0.0.1",
        ),
        (
            {"type": "string", "format": "ipv6"},
            lambda v: v == "::1",
        ),
    ],
)
def test_format_keywords_table_driven(prop_schema: dict[str, Any], expected_check: Any) -> None:
    val = generate_sample_value(prop_schema, "field")
    assert expected_check(val), f"Format check failed for {prop_schema}: got {val!r}"


# ---------------------------------------------------------------------------
# 2. Table-driven length, numeric, pattern, enum & composition tests
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("prop_schema", "prop_name", "expected_check"),
    [
        # minLength
        (
            {"type": "string", "minLength": 25},
            "desc",
            lambda v: isinstance(v, str) and len(v) >= 25,
        ),
        # maxLength
        (
            {"type": "string", "maxLength": 5},
            "short_str",
            lambda v: isinstance(v, str) and len(v) <= 5,
        ),
        # minLength & maxLength bounded
        (
            {"type": "string", "minLength": 10, "maxLength": 15},
            "title",
            lambda v: isinstance(v, str) and 10 <= len(v) <= 15,
        ),
        # minimum integer
        (
            {"type": "integer", "minimum": 10},
            "count",
            lambda v: isinstance(v, int) and v >= 10,
        ),
        # exclusiveMinimum integer
        (
            {"type": "integer", "exclusiveMinimum": 10},
            "count",
            lambda v: isinstance(v, int) and v > 10,
        ),
        # maximum integer
        (
            {"type": "integer", "maximum": -5},
            "negative_val",
            lambda v: isinstance(v, int) and v <= -5,
        ),
        # multipleOf integer
        (
            {"type": "integer", "multipleOf": 5, "minimum": 1},
            "step_val",
            lambda v: isinstance(v, int) and v % 5 == 0,
        ),
        # number float
        (
            {"type": "number", "minimum": 3.5},
            "price",
            lambda v: isinstance(v, (int, float)) and v >= 3.5,
        ),
        # pattern digits only
        (
            {"type": "string", "pattern": r"^\d+$"},
            "code",
            lambda v: isinstance(v, str) and v.isdigit(),
        ),
        # pattern uppercase letters only
        (
            {"type": "string", "pattern": r"^[A-Z]+$"},
            "state_code",
            lambda v: isinstance(v, str) and v.isupper(),
        ),
        # enum
        (
            {"type": "string", "enum": ["published", "draft", "archived"]},
            "status",
            lambda v: v == "published",
        ),
        # example
        (
            {"type": "string", "example": "custom_example"},
            "any_field",
            lambda v: v == "custom_example",
        ),
        # examples list
        (
            {"type": "string", "examples": ["ex_one", "ex_two"]},
            "any_field",
            lambda v: v == "ex_one",
        ),
        # default
        (
            {"type": "integer", "default": 100},
            "limit",
            lambda v: v == 100,
        ),
        # anyOf
        (
            {"anyOf": [{"type": "string", "format": "email"}, {"type": "integer"}]},
            "contact",
            lambda v: "@" in v,
        ),
        # oneOf
        (
            {"oneOf": [{"type": "integer", "minimum": 20}, {"type": "string"}]},
            "threshold",
            lambda v: isinstance(v, int) and v >= 20,
        ),
        # allOf
        (
            {"allOf": [{"type": "string"}, {"minLength": 18}]},
            "bio",
            lambda v: isinstance(v, str) and len(v) >= 18,
        ),
        # email name heuristic
        (
            {"type": "string"},
            "user_email",
            lambda v: "@" in v and "example.com" in v,
        ),
        # boolean
        (
            {"type": "boolean"},
            "active",
            lambda v: v is False,
        ),
        # array
        (
            {"type": "array", "items": {"type": "string", "format": "uuid"}},
            "ids",
            lambda v: isinstance(v, list) and len(v) == 1 and str(uuid.UUID(v[0])) == v[0],
        ),
    ],
)
def test_keywords_table_driven(
    prop_schema: dict[str, Any], prop_name: str, expected_check: Any
) -> None:
    val = generate_sample_value(prop_schema, prop_name)
    assert expected_check(val), f"Keyword check failed for {prop_name}={prop_schema}: got {val!r}"


# ---------------------------------------------------------------------------
# 3. Nested object building
# ---------------------------------------------------------------------------


def test_nested_object_building() -> None:
    schema = {
        "type": "object",
        "properties": {
            "customer": {
                "type": "object",
                "properties": {
                    "email": {"type": "string", "format": "email"},
                    "address": {
                        "type": "object",
                        "properties": {
                            "postal_code": {"type": "string", "pattern": r"^\d+$"},
                        },
                        "required": ["postal_code"],
                    },
                },
                "required": ["email", "address"],
            },
            "quantity": {"type": "integer", "minimum": 2},
        },
        "required": ["customer", "quantity"],
    }
    body = build_body_from_schema(schema)
    assert body["customer"]["email"] == "writeskew@example.com"
    assert body["customer"]["address"]["postal_code"] == "12345"
    assert body["quantity"] >= 2


# ---------------------------------------------------------------------------
# 4. Path parameter FK heuristic
# ---------------------------------------------------------------------------


def test_path_parameters_heuristic() -> None:
    sandbox = FakeSandbox(
        tables_and_pks={
            "books": ("id", 3),
            "users": ("id", 7),
        }
    )

    # Route with explicit param naming: /books/{book_id}
    route1 = Route(method="GET", path="/books/{book_id}", changes_data=False)
    params1 = build_path_params(route1, sandbox)
    assert params1 == {"book_id": 3}

    # Route with preceding segment heuristic: /books/{id}
    route2 = Route(method="GET", path="/books/{id}", changes_data=False)
    params2 = build_path_params(route2, sandbox)
    assert params2 == {"id": 3}

    # Unknown table falls back to 1
    route3 = Route(method="GET", path="/widgets/{widget_id}", changes_data=False)
    params3 = build_path_params(route3, sandbox)
    assert params3 == {"widget_id": 1}


# ---------------------------------------------------------------------------
# 5. Deterministic identical copies test
# ---------------------------------------------------------------------------


def test_identical_copies_produced_across_calls() -> None:
    route = Route(
        method="POST",
        path="/signup",
        changes_data=True,
        request_schema={
            "type": "object",
            "properties": {
                "email": {"type": "string", "format": "email"},
                "token": {"type": "string", "format": "uuid"},
                "created_at": {"type": "string", "format": "date-time"},
            },
            "required": ["email", "token", "created_at"],
        },
    )

    copy1 = build_request_body(route)
    copy2 = build_request_body(route)
    copy3 = build_request_body(route)

    assert copy1 == copy2 == copy3
    assert copy1["email"] == "writeskew@example.com"
    assert copy1["token"] == "00000000-0000-0000-0000-000000000001"
    assert copy1["created_at"] == "2026-11-13T00:00:00Z"


# ---------------------------------------------------------------------------
# 6. Bookshop: all 4 changing routes get 2xx in the dry run
# ---------------------------------------------------------------------------


def test_bookshop_all_4_changing_routes_schema_inputs_and_2xx() -> None:
    """AC: Bookshop: all 4 changing routes get valid inputs and 2xx status in the dry run."""
    import sys

    # Import bookshop planted FastAPI app
    app_dir = Path(__file__).parents[2] / "racebench" / "apps" / "bookshop" / "planted"
    if str(app_dir) not in sys.path:
        sys.path.insert(0, str(app_dir))

    from app.db import Base, get_db
    from app.main import app
    from app.models import Book, User, Wallet
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from writeskew.discovery.openapi import routes_from_openapi

    sqlite_engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(sqlite_engine)
    TestingSession = sessionmaker(sqlite_engine, expire_on_commit=False)

    with TestingSession() as s:
        s.add(Book(id=1, title="Test Book", price_paise=1000, stock=10))
        s.add(User(id=1, name="User 1", email="user1@example.com"))
        s.commit()
        s.add(Wallet(user_id=1, balance=5000))
        s.commit()

    def override_get_db() -> Any:
        with TestingSession() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    try:
        client = TestClient(app)
        routes = routes_from_openapi(app.openapi())
        changing_routes = [r for r in routes if r.changes_data]

        assert len(changing_routes) == 4, (
            f"Expected 4 changing routes, found {len(changing_routes)}"
        )

        fake_sandbox = FakeSandbox(
            tables_and_pks={
                "books": ("id", 1),
                "users": ("id", 1),
                "wallets": ("user_id", 1),
            }
        )

        auth_headers = {"Authorization": "Bearer user-1"}
        succeeded = 0

        for route in changing_routes:
            body = build_request_body(route, fake_sandbox)
            path_params = build_path_params(route, fake_sandbox)
            route_path = route.path
            for param, val in path_params.items():
                route_path = route_path.replace(f"{{{param}}}", str(val))

            headers = dict(auth_headers)
            if body is not None:
                headers["Content-Type"] = "application/json"
                resp = client.request(route.method, route_path, json=body, headers=headers)
            else:
                resp = client.request(route.method, route_path, headers=headers)

            assert 200 <= resp.status_code < 300, (
                f"Route {route.method} {route_path} failed with {resp.status_code}: {resp.text}"
            )
            succeeded += 1

        assert succeeded == 4
    finally:
        app.dependency_overrides.clear()
        sqlite_engine.dispose()
