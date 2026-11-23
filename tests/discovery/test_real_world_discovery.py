"""Tests for discovery on real-world FastAPI applications (Task S4-A-01).

Validates discovery pipeline (route extraction, input generation, path parameter resolution,
and target identification) against schemas and patterns from two popular public repositories:
1. Full-Stack FastAPI Template (fastapi/full-stack-fastapi-template)
2. FastAPI RealWorld Example App (nsidnev/fastapi-realworld-example-app)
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
# App 1: Full-Stack FastAPI Template (fastapi/full-stack-fastapi-template)
# ---------------------------------------------------------------------------

FULL_STACK_FASTAPI_SPEC: dict[str, Any] = {
    "openapi": "3.1.0",
    "info": {"title": "Full Stack FastAPI Project", "version": "0.1.0"},
    "paths": {
        "/api/v1/login/access-token": {
            "post": {
                "operationId": "login_access_token",
                "summary": "OAuth2 compatible token login, get an access token for future requests",
                "requestBody": {
                    "content": {
                        "application/x-www-form-urlencoded": {
                            "schema": {
                                "$ref": (
                                    "#/components/schemas/"
                                    "Body_login_login_access_token_api_v1_login_access_token_post"
                                )
                            }
                        }
                    },
                    "required": True,
                },
                "responses": {"200": {"description": "Successful Response"}},
            }
        },
        "/api/v1/users/": {
            "get": {
                "operationId": "read_users",
                "summary": "Retrieve users",
                "responses": {"200": {"description": "Successful Response"}},
            },
            "post": {
                "operationId": "create_user",
                "summary": "Create new user",
                "requestBody": {
                    "content": {
                        "application/json": {"schema": {"$ref": "#/components/schemas/UserCreate"}}
                    },
                    "required": True,
                },
                "responses": {"200": {"description": "Successful Response"}},
            },
        },
        "/api/v1/users/{user_id}": {
            "patch": {
                "operationId": "update_user",
                "summary": "Update a user",
                "parameters": [
                    {
                        "name": "user_id",
                        "in": "path",
                        "required": True,
                        "schema": {"type": "string", "format": "uuid", "title": "User Id"},
                    }
                ],
                "requestBody": {
                    "content": {
                        "application/json": {"schema": {"$ref": "#/components/schemas/UserUpdate"}}
                    }
                },
                "responses": {"200": {"description": "Successful Response"}},
            },
            "delete": {
                "operationId": "delete_user",
                "summary": "Delete a user",
                "parameters": [
                    {
                        "name": "user_id",
                        "in": "path",
                        "required": True,
                        "schema": {"type": "string", "format": "uuid", "title": "User Id"},
                    }
                ],
                "responses": {"200": {"description": "Successful Response"}},
            },
        },
        "/api/v1/items/": {
            "post": {
                "operationId": "create_item",
                "summary": "Create an item",
                "requestBody": {
                    "content": {
                        "application/json": {"schema": {"$ref": "#/components/schemas/ItemCreate"}}
                    },
                    "required": True,
                },
                "responses": {"200": {"description": "Successful Response"}},
            }
        },
        "/api/v1/items/{id}": {
            "put": {
                "operationId": "update_item",
                "summary": "Update an item",
                "parameters": [
                    {
                        "name": "id",
                        "in": "path",
                        "required": True,
                        "schema": {"type": "string", "format": "uuid", "title": "Id"},
                    }
                ],
                "requestBody": {
                    "content": {
                        "application/json": {"schema": {"$ref": "#/components/schemas/ItemUpdate"}}
                    }
                },
                "responses": {"200": {"description": "Successful Response"}},
            }
        },
    },
    "components": {
        "schemas": {
            "Body_login_login_access_token_api_v1_login_access_token_post": {
                "properties": {
                    "grant_type": {
                        "type": "string",
                        "pattern": "password",
                        "title": "Grant Type",
                    },
                    "username": {"type": "string", "title": "Username"},
                    "password": {"type": "string", "title": "Password"},
                    "scope": {"type": "string", "default": "", "title": "Scope"},
                    "client_id": {"type": "string", "title": "Client Id"},
                    "client_secret": {"type": "string", "title": "Client Secret"},
                },
                "type": "object",
                "required": ["username", "password"],
                "title": "Body_login_login_access_token",
            },
            "UserBase": {
                "properties": {
                    "email": {"type": "string", "format": "email", "title": "Email"},
                    "is_active": {"type": "boolean", "default": True, "title": "Is Active"},
                    "is_superuser": {"type": "boolean", "default": False, "title": "Is Superuser"},
                    "full_name": {"type": "string", "title": "Full Name"},
                },
                "type": "object",
                "required": ["email"],
                "title": "UserBase",
            },
            "UserCreate": {
                "allOf": [
                    {"$ref": "#/components/schemas/UserBase"},
                    {
                        "type": "object",
                        "properties": {
                            "password": {"type": "string", "minLength": 8, "title": "Password"}
                        },
                        "required": ["password"],
                    },
                ],
                "title": "UserCreate",
            },
            "UserUpdate": {
                "properties": {
                    "email": {"type": "string", "format": "email", "title": "Email"},
                    "password": {"type": "string", "title": "Password"},
                    "full_name": {"type": "string", "title": "Full Name"},
                },
                "type": "object",
                "title": "UserUpdate",
            },
            "ItemCreate": {
                "properties": {
                    "title": {"type": "string", "minLength": 1, "maxLength": 255, "title": "Title"},
                    "description": {"type": "string", "title": "Description"},
                },
                "type": "object",
                "required": ["title"],
                "title": "ItemCreate",
            },
            "ItemUpdate": {
                "properties": {
                    "title": {"type": "string", "title": "Title"},
                    "description": {"type": "string", "title": "Description"},
                },
                "type": "object",
                "title": "ItemUpdate",
            },
        }
    },
}


def test_full_stack_fastapi_route_extraction() -> None:
    """AC 1: Full-Stack FastAPI routes are extracted without crash."""
    routes = routes_from_openapi(FULL_STACK_FASTAPI_SPEC)
    assert len(routes) == 7

    changing = [r for r in routes if r.changes_data]
    assert len(changing) == 6

    # Verify form-urlencoded route parsed its schema
    login_route = next(r for r in routes if r.path == "/api/v1/login/access-token")
    assert login_route.method == "POST"
    assert login_route.request_schema is not None
    assert "username" in login_route.request_schema.get("properties", {})


def test_full_stack_fastapi_allof_inheritance_input_generation() -> None:
    """AC 1: allOf schema inheritance produces complete payload with email and password."""
    routes = routes_from_openapi(FULL_STACK_FASTAPI_SPEC)
    user_create_route = next(r for r in routes if r.path == "/api/v1/users/" and r.method == "POST")

    body = build_request_body(user_create_route)
    assert body is not None
    assert "email" in body
    assert "@" in body["email"]
    assert "password" in body
    assert len(body["password"]) >= 8


def test_full_stack_fastapi_uuid_path_params_resolution() -> None:
    """AC 1: UUID path parameters are resolved to valid strings, not schema dictionaries."""
    routes = routes_from_openapi(FULL_STACK_FASTAPI_SPEC)
    user_update_route = next(r for r in routes if r.path == "/api/v1/users/{user_id}")

    params = build_path_params(user_update_route)
    assert "user_id" in params
    user_id_val = params["user_id"]
    assert isinstance(user_id_val, str)
    assert "-" in user_id_val  # Valid UUID format, not dict or int
    assert not isinstance(user_id_val, dict)


def test_full_stack_fastapi_target_detection() -> None:
    """AC 1: Target analysis correctly detects check-then-write on User registration."""
    routes = routes_from_openapi(FULL_STACK_FASTAPI_SPEC)
    user_route = next(r for r in routes if r.path == "/api/v1/users/" and r.method == "POST")

    # Trace without unique constraint: SELECT then INSERT
    trace = RequestTrace(
        request_id="dry-user-1",
        route=user_route.key,
        status_code=200,
        events=[
            SqlEvent(
                ts_ns=1000,
                pid=100,
                connection_id=1,
                txn_seq=1,
                statement='SELECT "user".id FROM "user" WHERE "user".email = :email',
                kind=SqlKind.SELECT,
                tables=["user"],
                parameters={"email": "writeskew@example.com"},
                call_site=CallSite(file="crud.py", line=42, function="create_user"),
            ),
            SqlEvent(
                ts_ns=2000,
                pid=100,
                connection_id=1,
                txn_seq=1,
                statement='INSERT INTO "user" (email, hashed_password) VALUES (:email, :pwd)',
                kind=SqlKind.INSERT,
                tables=["user"],
                parameters={"email": "writeskew@example.com", "pwd": "hash"},
                call_site=CallSite(file="crud.py", line=48, function="create_user"),
            ),
        ],
    )

    # 1. Without unique index: flagged as DUPLICATE_CREATION
    targets = find_targets([trace], [user_route], catalog=None)
    assert len(targets) == 1
    assert targets[0].likely_class == BugClass.DUPLICATE_CREATION

    # 2. With unique constraint in catalog: protected, 0 targets
    cat = Catalog(
        tables={
            "user": TableCatalog(
                name="user",
                columns=[ColumnInfo("id", "uuid"), ColumnInfo("email", "text")],
                primary_key=["id"],
                unique_indexes=[UniqueIndex("ix_user_email", ("email",))],
            )
        }
    )
    protected_targets = find_targets([trace], [user_route], catalog=cat)
    assert len(protected_targets) == 0


# ---------------------------------------------------------------------------
# App 2: FastAPI RealWorld Example App (nsidnev/fastapi-realworld-example-app)
# ---------------------------------------------------------------------------

REALWORLD_FASTAPI_SPEC: dict[str, Any] = {
    "openapi": "3.0.2",
    "info": {"title": "Conduit RealWorld API", "version": "1.0.0"},
    "paths": {
        "/api/users": {
            "post": {
                "operationId": "register_user",
                "summary": "Register a new user",
                "requestBody": {
                    "content": {
                        "application/json": {"schema": {"$ref": "#/components/schemas/NewUser"}}
                    },
                    "required": True,
                },
                "responses": {"201": {"description": "Created"}},
            }
        },
        "/api/articles": {
            "post": {
                "operationId": "create_article",
                "summary": "Create an article",
                "requestBody": {
                    "content": {
                        "application/json": {"schema": {"$ref": "#/components/schemas/NewArticle"}}
                    },
                    "required": True,
                },
                "responses": {"201": {"description": "Created"}},
            }
        },
        "/api/articles/{slug}/comments": {
            "post": {
                "operationId": "create_comment",
                "summary": "Create a comment for an article",
                "parameters": [
                    {
                        "name": "slug",
                        "in": "path",
                        "required": True,
                        "schema": {"type": "string", "title": "Article Slug"},
                    }
                ],
                "requestBody": {
                    "content": {
                        "application/json": {"schema": {"$ref": "#/components/schemas/NewComment"}}
                    },
                    "required": True,
                },
                "responses": {"200": {"description": "OK"}},
            }
        },
        "/api/articles/{slug}/favorite": {
            "post": {
                "operationId": "favorite_article",
                "summary": "Favorite an article",
                "parameters": [
                    {
                        "name": "slug",
                        "in": "path",
                        "required": True,
                        "schema": {"type": "string", "title": "Article Slug"},
                    }
                ],
                "responses": {"200": {"description": "OK"}},
            }
        },
        "/api/profiles/{username}/follow": {
            "post": {
                "operationId": "follow_user",
                "summary": "Follow a user",
                "parameters": [
                    {
                        "name": "username",
                        "in": "path",
                        "required": True,
                        "schema": {"type": "string", "title": "Username"},
                    }
                ],
                "responses": {"200": {"description": "OK"}},
            }
        },
    },
    "components": {
        "schemas": {
            "NewUser": {
                "type": "object",
                "properties": {
                    "user": {
                        "type": "object",
                        "properties": {
                            "username": {"type": "string"},
                            "email": {"type": "string", "format": "email"},
                            "password": {"type": "string", "minLength": 6},
                        },
                        "required": ["username", "email", "password"],
                    }
                },
                "required": ["user"],
            },
            "NewArticle": {
                "type": "object",
                "properties": {
                    "article": {
                        "type": "object",
                        "properties": {
                            "title": {"type": "string"},
                            "description": {"type": "string"},
                            "body": {"type": "string"},
                            "tagList": {"type": "array", "items": {"type": "string"}},
                        },
                        "required": ["title", "description", "body"],
                    }
                },
                "required": ["article"],
            },
            "NewComment": {
                "type": "object",
                "properties": {
                    "comment": {
                        "type": "object",
                        "properties": {
                            "body": {"type": "string"},
                        },
                        "required": ["body"],
                    }
                },
                "required": ["comment"],
            },
        }
    },
}


def test_realworld_route_extraction_and_nested_payload() -> None:
    """AC 1: Conduit RealWorld routes and nested request payloads are parsed cleanly."""
    routes = routes_from_openapi(REALWORLD_FASTAPI_SPEC)
    assert len(routes) == 5

    user_route = next(r for r in routes if r.path == "/api/users")
    body = build_request_body(user_route)
    assert body is not None
    assert "user" in body
    assert isinstance(body["user"], dict)
    assert "username" in body["user"]
    assert "email" in body["user"]
    assert "password" in body["user"]


def test_realworld_slug_and_username_path_params() -> None:
    """AC 1: Slug and username path parameters resolve to string literals without crash."""
    routes = routes_from_openapi(REALWORLD_FASTAPI_SPEC)
    comment_route = next(r for r in routes if "{slug}" in r.path)
    follow_route = next(r for r in routes if "{username}" in r.path)

    params_comment = build_path_params(comment_route)
    assert "slug" in params_comment
    assert isinstance(params_comment["slug"], str)
    assert not isinstance(params_comment["slug"], dict)

    params_follow = build_path_params(follow_route)
    assert "username" in params_follow
    assert isinstance(params_follow["username"], str)
    assert not isinstance(params_follow["username"], dict)


def test_realworld_favorite_target_detection() -> None:
    """AC 1: Favorite endpoint check-then-write pattern is identified without crash."""
    routes = routes_from_openapi(REALWORLD_FASTAPI_SPEC)
    fav_route = next(r for r in routes if "/favorite" in r.path)

    trace = RequestTrace(
        request_id="dry-fav-1",
        route=fav_route.key,
        status_code=200,
        events=[
            SqlEvent(
                ts_ns=1000,
                pid=100,
                connection_id=1,
                txn_seq=1,
                statement="SELECT id FROM favorites WHERE user_id = :uid AND article_id = :aid",
                kind=SqlKind.SELECT,
                tables=["favorites"],
                parameters={"uid": 1, "aid": 10},
                call_site=CallSite(file="crud_favorites.py", line=25, function="favorite"),
            ),
            SqlEvent(
                ts_ns=2000,
                pid=100,
                connection_id=1,
                txn_seq=1,
                statement="INSERT INTO favorites (user_id, article_id) VALUES (:uid, :aid)",
                kind=SqlKind.INSERT,
                tables=["favorites"],
                parameters={"uid": 1, "aid": 10},
                call_site=CallSite(file="crud_favorites.py", line=30, function="favorite"),
            ),
        ],
    )

    targets = find_targets([trace], [fav_route], catalog=None)
    assert len(targets) == 1
    assert targets[0].table == "favorites"
    assert targets[0].likely_class == BugClass.DUPLICATE_CREATION
