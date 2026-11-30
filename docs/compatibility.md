# Compatibility

writeskew is designed to detect and prove race conditions in transactional web applications. For version **0.1.0**, the detection engine, in-app SQL hook, and sandbox driver focus deeply on the standard Python asynchronous and synchronous API stack: **FastAPI + SQLAlchemy 2 + PostgreSQL in Docker Compose**.

This document outlines supported technologies, known caveats, and features planned for subsequent releases.

---

## Supported Stack (v0.1)

| Layer | Supported in v0.1 | Status & Notes |
|---|---|---|
| **Web Framework** | **FastAPI** (0.100+) | Full support. OpenAPI 3.0 and 3.1 specifications; route mapping; request body generation; nested Pydantic models; UUID/string path parameter resolution from live DB rows. |
| **Database** | **PostgreSQL** (14, 15, 16) | Full support. Catalog metadata introspection (`pg_catalog`); table copy snapshots (`ws_snap_*`); check constraints; unique & partial indexes; UUID and integer primary keys. |
| **ORM / Query Layer** | **SQLAlchemy** (2.0+) | Full support. Both synchronous (`Session`) and asynchronous (`AsyncSession`) engines. SQL event tracing (including unhashable ORM models defining `__eq__`), `SELECT`→`UPDATE`/`INSERT`/`DELETE` check-then-write detection, and call site attribution. |
| **Data Models** | **SQLModel** (0.0.14+) | Full support. Built on SQLAlchemy 2 and Pydantic; schema inheritance (`allOf`) supported. |
| **Raw SQL** | **SQLAlchemy `text()`** | Full support. Parameterized raw SQL executed through SQLAlchemy connections is traced and classified by kind. |
| **Migrations** | **Alembic** | Full support. writeskew inspects the live database catalog; it does not require importing Python ORM `Base.metadata`. |
| **Drivers** | **psycopg** 3, **asyncpg** | Full support. Connectors supported out of the box in the Docker sandbox. |
| **Container Engine** | **Docker Compose** (v2) | Required. Sandbox isolation, custom bridge networks, and volume mounts for the SQL trace hook. |

---

## Out of Scope for v0.1

The following frameworks, databases, and ORMs are **not supported** in writeskew v0.1:

- **Other Databases:** MySQL, MariaDB, SQLite, Oracle, Microsoft SQL Server.
  *(SQLite is explicitly not supported because its file-level lock serialization conceals the multi-connection race conditions writeskew is built to prove).*
- **Other ORMs:** Tortoise ORM, Peewee, Piccolo, Gino, Prisma Client Python, Django ORM.
  *(These ORMs do not use SQLAlchemy event hooks for query interception).*
- **Other Web Frameworks:** Django, Flask, Litestar, Tornado, Sanic.
  *(FastAPI is our v0.1 focus due to its native OpenAPI schema generation and async ecosystem dominance).*

---

## Application Requirements

To run `writeskew scan` on an application, the target project must meet the following criteria:

1. **Docker Compose Setup:** The project must have a `docker-compose.yml` (or Compose configuration) that launches the application server and its PostgreSQL database on a local container network.
2. **OpenAPI Schema Available:** The application must expose its OpenAPI specification at `/openapi.json` (or a configured route).
3. **Mountable Codebase:** The application container must mount or allow mounting writeskew's read-only SQL hook (`/writeskew/hook.py`).
4. **Real Concurrency ($\ge 4$ Workers):** The server must run with at least 4 concurrent worker processes or threads (e.g. `uvicorn --workers 4` or Gunicorn with `UvicornWorker`). Use `writeskew doctor` to verify worker concurrency before scanning.

---

## Real-World Applications Tested

During Sprint 4 (`S4-A-01`), writeskew's discovery pipeline was benchmarked against two popular public open-source FastAPI repositories:

### 1. Full-Stack FastAPI Template (`fastapi/full-stack-fastapi-template`)
- **Architecture:** FastAPI, SQLModel, PostgreSQL, Alembic, Docker Compose.
- **Route Extraction:** All 7 endpoints successfully mapped (including login, user registration, user update/delete, and item management).
- **Form-Encoded Bodies:** Successfully parses `application/x-www-form-urlencoded` schemas for OAuth2 password login (`/api/v1/login/access-token`).
- **Pydantic Inheritance:** Handles root `allOf` schema composition (e.g., `UserCreate` inheriting `UserBase` fields while requiring a raw `password`).
- **UUID Path Parameters:** Safely resolves UUID string formats (`/api/v1/users/{user_id}`) to valid sample IDs without type coercion failures.

### 2. FastAPI RealWorld Example App (`nsidnev/fastapi-realworld-example-app`)
- **Architecture:** FastAPI, SQLAlchemy 2, PostgreSQL, Docker Compose.
- **Route Extraction:** All Conduit endpoints mapped (users, articles, comments, favorites, profiles).
- **Nested Payload Wrappers:** Properly generates nested object payloads (e.g., `{"user": {"username": "...", "email": "...", "password": "..."}}`).
- **String Slugs:** Correctly handles non-numeric path parameters (`/api/articles/{slug}`) and username paths.

---

## Responsible Disclosure

!!! danger "Never Post Unpatched Race Conditions in Public"
    If writeskew discovers a previously unknown concurrency bug in an open-source project or public template, **do not** post reproduction scripts, traces, or findings in public GitHub issues, PRs, or discussion forums.
    
    Follow the team disclosure policy:
    1. Document the finding privately in the internal disclosure tracker (`writeskew/disclosures`).
    2. Notify the project maintainer via their private security contact or GitHub Security Advisory.
    3. Allow a 90-day embargo period for the maintainer to release a fix before public disclosure.
