# What writeskew can't see yet

writeskew v0.1 proves check-then-write races inside **one FastAPI service talking to one PostgreSQL database through SQLAlchemy 2**. Being explicit about what lies outside that scope helps you trust what a clean scan does — and does not — prove.

## Known limits in v0.1

| Limit | What happens today | Workaround / Outlook |
|---|---|---|
| **Message queues and background jobs** | HTTP requests return before a worker runs, so `writeskew` only sees the HTTP handler and misses races inside Celery, RQ, Dramatiq, or `BackgroundTasks` workers. | Keep critical balance or uniqueness checks inside synchronous request transactions or guard worker updates atomically in SQL (`UPDATE ... WHERE` / `ON CONFLICT`). Planned for v0.2. |
| **More than one database** | Snapshot, restore, catalog inspection, and serial-equivalence checks run against a single guarded sandbox PostgreSQL DSN, so writes split across two databases or read replicas are not normalized or rolled back together. | Test each service against its own primary database in isolation, or test read-after-write replica lag separately. |
| **Raw driver calls without SQLAlchemy** | The in-app SQL hook attaches to SQLAlchemy `Engine` and `Session` events, so queries executed directly on raw `asyncpg` or `psycopg` connections produce zero `SqlEvent` lines and are skipped by discovery. | Route database queries through SQLAlchemy 2 (`Session`, `AsyncSession`, or `Engine` with `text()`). Direct DBAPI driver hooks are planned for v0.2. |
| **Stored procedures and database triggers** | PostgreSQL functions, PL/pgSQL procedures, and triggers run inside the database engine, so the hook sees only the outer `CALL` or trigger statement and cannot attribute inner reads or writes to application source lines. | Inspect the stored procedure SQL directly for `FOR UPDATE` or atomic `UPDATE ... WHERE` guards; line-level trigger tracing is out of scope for v0.1. |
| **`SERIALIZABLE` isolation applications** | Because PostgreSQL detects write skew under `SERIALIZABLE` isolation and raises serialization errors (`40001`), target discovery treats `SERIALIZABLE` transactions as safe by construction (Protection 6) and will not flag them unless retry/error-handling behavior leaks duplicates. | Ensure your application retries `40001` serialization failures idempotently; writeskew reports clean when `SERIALIZABLE` protects the check-then-write window. |
| **Timing-based and scheduled races** | v0.1 proves concurrency bugs by releasing synchronized last-byte HTTP bursts on data-changing routes (`POST`, `PUT`, `PATCH`, `DELETE`), so it does not detect races triggered by `cron` schedules, TTL expirations, or arbitrary wall-clock delays. | Expose the state transition behind a test route or wait for timing-aware workflow support scheduled in v0.2 (see [Roadmap](ROADMAP.md)). |

## Other conditions that skip a route

- **Authentication or required setup state:** If a route returns `401`/`403` during the dry run without matching `[auth]` credentials, or returns `422`/`404` when required preconditions are missing, `writeskew scan` logs it under `skipped` instead of guessing unsafe requests. See [Compatibility](compatibility.md) for supported frameworks and configuration tips.
- **Nondeterministic handlers:** Any route whose two sequential one-at-a-time baseline runs disagree (`FR-14`, such as random lottery endpoints or time-dependent responses) is placed in `nondeterministic` and never reported as a race bug.
