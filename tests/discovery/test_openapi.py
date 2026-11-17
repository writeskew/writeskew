"""Unit tests for OpenAPI 3.x route mapping (Lane A, S1-A-01)."""

from __future__ import annotations

import io
import json
import urllib.request
from pathlib import Path
from typing import Any

import pytest

from writeskew.core.models import Route
from writeskew.discovery.openapi import fetch_openapi, routes_from_openapi

FIXTURES = Path(__file__).parents[1] / "fixtures"


@pytest.fixture
def bookshop_spec() -> dict[str, Any]:
    with open(FIXTURES / "openapi_bookshop.json", encoding="utf-8") as f:
        return json.load(f)


def test_routes_from_bookshop_fixture(bookshop_spec: dict[str, Any]) -> None:
    routes = routes_from_openapi(bookshop_spec)

    # 1. Exactly 3 routes, all valid Route objects
    assert len(routes) == 3
    assert all(isinstance(r, Route) for r in routes)

    routes_by_key = {r.key: r for r in routes}
    assert set(routes_by_key.keys()) == {
        "POST /checkout",
        "GET /health",
        "GET /books/{book_id}",
    }

    # 2. Exactly 1 changes data
    data_changing = [r for r in routes if r.changes_data]
    assert len(data_changing) == 1
    checkout = data_changing[0]
    assert checkout.key == "POST /checkout"
    assert checkout.method == "POST"
    assert checkout.path == "/checkout"
    assert checkout.operation_id == "checkout_checkout_post"
    assert checkout.needs_auth is True

    # 3. Request schema resolved: has book_id and qty
    assert checkout.request_schema is not None
    props = checkout.request_schema.get("properties", {})
    assert "book_id" in props
    assert props["book_id"]["type"] == "integer"
    assert "qty" in props
    assert props["qty"]["type"] == "integer"
    assert props["qty"]["default"] == 1
    assert checkout.request_schema.get("required") == ["book_id"]

    # 4. Path parameter route (GET /books/{book_id})
    get_book = routes_by_key["GET /books/{book_id}"]
    assert get_book.changes_data is False
    assert get_book.needs_auth is False
    assert "book_id" in get_book.path_params
    assert get_book.path_params["book_id"]["type"] == "integer"

    # 5. Health route (GET /health)
    health = routes_by_key["GET /health"]
    assert health.changes_data is False
    assert health.needs_auth is False
    assert health.request_schema is None
    assert health.path_params == {}


def test_put_with_path_parameter() -> None:
    spec: dict[str, Any] = {
        "openapi": "3.1.0",
        "info": {"title": "test", "version": "1.0"},
        "paths": {
            "/users/{user_id}/status": {
                "put": {
                    "operationId": "update_user_status",
                    "parameters": [
                        {
                            "name": "user_id",
                            "in": "path",
                            "required": True,
                            "schema": {"type": "string", "format": "uuid"},
                        }
                    ],
                    "requestBody": {
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "properties": {"status": {"type": "string"}},
                                    "required": ["status"],
                                }
                            }
                        }
                    },
                }
            }
        },
    }
    routes = routes_from_openapi(spec)
    assert len(routes) == 1
    r = routes[0]
    assert r.method == "PUT"
    assert r.path == "/users/{user_id}/status"
    assert r.changes_data is True
    assert "user_id" in r.path_params
    assert r.path_params["user_id"]["format"] == "uuid"
    assert r.request_schema is not None
    assert "status" in r.request_schema["properties"]


def test_schema_with_example_body() -> None:
    example_payload = {"name": "The Great Gatsby", "price": 499}
    spec: dict[str, Any] = {
        "openapi": "3.1.0",
        "info": {"title": "test", "version": "1.0"},
        "paths": {
            "/books": {
                "post": {
                    "operationId": "create_book",
                    "requestBody": {
                        "content": {
                            "application/json": {
                                "schema": {
                                    "$ref": "#/components/schemas/NewBook",
                                }
                            }
                        }
                    },
                }
            }
        },
        "components": {
            "schemas": {
                "NewBook": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string"},
                        "price": {"type": "integer"},
                    },
                    "example": example_payload,
                }
            }
        },
    }
    routes = routes_from_openapi(spec)
    assert len(routes) == 1
    r = routes[0]
    assert r.changes_data is True
    assert r.example_body == example_payload


def test_media_type_level_examples() -> None:
    spec: dict[str, Any] = {
        "openapi": "3.1.0",
        "paths": {
            "/items": {
                "post": {
                    "requestBody": {
                        "content": {
                            "application/json": {
                                "schema": {"type": "object"},
                                "examples": {
                                    "primary": {"value": {"item_id": 42}},
                                    "secondary": {"value": {"item_id": 99}},
                                },
                            }
                        }
                    }
                }
            }
        },
    }
    routes = routes_from_openapi(spec)
    assert len(routes) == 1
    assert routes[0].example_body == {"item_id": 42}


def test_missing_ref_raises_clear_error() -> None:
    spec: dict[str, Any] = {
        "openapi": "3.1.0",
        "paths": {
            "/checkout": {
                "post": {
                    "requestBody": {
                        "content": {
                            "application/json": {
                                "schema": {"$ref": "#/components/schemas/MissingSchema"}
                            }
                        }
                    }
                }
            }
        },
        "components": {"schemas": {}},
    }
    with pytest.raises(KeyError, match=r"#/components/schemas/MissingSchema"):
        routes_from_openapi(spec)


def test_non_local_ref_raises_value_error() -> None:
    spec: dict[str, Any] = {
        "openapi": "3.1.0",
        "paths": {
            "/checkout": {
                "post": {
                    "requestBody": {
                        "content": {
                            "application/json": {
                                "schema": {"$ref": "https://example.com/schema.json"}
                            }
                        }
                    }
                }
            }
        },
    }
    with pytest.raises(ValueError, match="Only local \\$ref is supported"):
        routes_from_openapi(spec)


def test_nested_ref_resolution() -> None:
    spec: dict[str, Any] = {
        "openapi": "3.1.0",
        "paths": {
            "/order": {
                "post": {
                    "requestBody": {
                        "content": {
                            "application/json": {"schema": {"$ref": "#/components/schemas/Order"}}
                        }
                    }
                }
            }
        },
        "components": {
            "schemas": {
                "Address": {
                    "type": "object",
                    "properties": {"city": {"type": "string"}},
                },
                "Order": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "integer"},
                        "shipping": {"$ref": "#/components/schemas/Address"},
                    },
                },
            }
        },
    }
    routes = routes_from_openapi(spec)
    assert len(routes) == 1
    schema = routes[0].request_schema
    assert schema is not None
    assert schema["properties"]["shipping"]["properties"]["city"]["type"] == "string"


def test_document_and_operation_security() -> None:
    spec: dict[str, Any] = {
        "openapi": "3.1.0",
        "security": [{"OAuth2": ["read"]}],
        "paths": {
            "/protected": {"get": {"operationId": "get_protected"}},
            "/public": {
                "get": {
                    "operationId": "get_public",
                    "security": [],  # explicitly public
                }
            },
            "/custom_auth": {
                "post": {
                    "operationId": "post_custom",
                    "security": [{"ApiKey": []}],
                }
            },
        },
    }
    routes = routes_from_openapi(spec)
    routes_by_path = {r.path: r for r in routes}
    assert routes_by_path["/protected"].needs_auth is True
    assert routes_by_path["/public"].needs_auth is False
    assert routes_by_path["/custom_auth"].needs_auth is True


def test_fetch_openapi_calls_base_url(monkeypatch: pytest.MonkeyPatch) -> None:
    captured_urls: list[str] = []

    class FakeResponse:
        def __init__(self, data: bytes) -> None:
            self._data = data
            self.headers = io.BytesIO()  # dummy
            self.headers.get_content_charset = lambda: "utf-8"  # type: ignore[attr-defined]

        def read(self) -> bytes:
            return self._data

        def __enter__(self) -> FakeResponse:
            return self

        def __exit__(self, *args: Any) -> None:
            pass

    def fake_urlopen(req: urllib.request.Request, timeout: float = 5.0) -> FakeResponse:
        captured_urls.append(req.full_url)
        return FakeResponse(json.dumps({"openapi": "3.1.0", "paths": {}}).encode("utf-8"))

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    doc = fetch_openapi("http://localhost:8000")
    assert doc == {"openapi": "3.1.0", "paths": {}}
    assert captured_urls == ["http://localhost:8000/openapi.json"]


def test_openapi_idempotency_key_header_parameter() -> None:
    """AC: OpenAPI declaring Idempotency-Key header sets Route.headers with ws-<uuid4>."""
    spec = {
        "openapi": "3.1.0",
        "paths": {
            "/payments": {
                "post": {
                    "operationId": "create_payment",
                    "parameters": [
                        {
                            "name": "Idempotency-Key",
                            "in": "header",
                            "required": True,
                            "schema": {"type": "string"},
                        }
                    ],
                    "requestBody": {
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "properties": {"amount": {"type": "integer"}},
                                }
                            }
                        }
                    },
                    "responses": {"200": {"description": "OK"}},
                }
            }
        },
    }
    routes = routes_from_openapi(spec)
    assert len(routes) == 1
    route = routes[0]
    assert route.path == "/payments"
    assert "Idempotency-Key" in route.headers
    assert route.headers["Idempotency-Key"].startswith("ws-")
