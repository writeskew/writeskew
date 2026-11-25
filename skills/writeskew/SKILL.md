---
name: writeskew
description: Find and verify race conditions (check-then-write bugs) in FastAPI + SQLAlchemy 2 + PostgreSQL apps using writeskew's MCP tools.
---

# writeskew — Check and Fix Race Conditions

Use writeskew whenever you add or edit FastAPI endpoints or database handlers that mutate state, or when asked to check an app for race conditions. Every scan and verification burst runs inside an isolated Docker Compose sandbox against real PostgreSQL.

## When to run

- **After changing or writing any handler that writes data** (`POST`, `PUT`, `PATCH`, `DELETE`), before finishing your task.
- **When auditing an app for concurrency bugs.** Pass `routes=["METHOD /path"]` to scope a re-scan to the routes you touched, or omit `routes` to scan the whole app.

## The agent loop (always end with `writeskew_verify`)

Follow these four steps in order and do not declare a fix done until `writeskew_verify` returns `"fix_verified":true`:

1. **Scan (`writeskew_scan`)**
   - Call `writeskew_scan(path=".")` for a full scan (~20–90 s), or `writeskew_scan(path=".", routes=["POST /checkout"])` for specific routes (~10–15 s).
   - Or call `writeskew_list_findings()` (<0.1 s) if `.writeskew/writeskew-findings.json` already exists from a recent scan.
2. **Inspect (`writeskew_get_finding`)**
   - Call `writeskew_get_finding(id="WS-001")` (<0.1 s) for each `reproduced` finding (and inspect `suspected` findings if they touch money, stock, or uniqueness).
   - Read `read_site`, `write_site`, `differences`, `timeline`, `fix`, and `fix_example`.
3. **Apply the fix**
   - Fix the root cause in the app code using the class-specific guidance below and Lane E's fix advice in `fix` / `fix_example`.
4. **Verify (`writeskew_verify`) — mandatory**
   - Always run `writeskew_verify(id="WS-001")` (~15–45 s) after editing the code. It re-discovers the route (handling shifted line numbers) and runs **50 synchronized bursts** against real PostgreSQL.
   - Only stop when `writeskew_verify` returns `"level":"fix_verified"` (`"fix_verified":true`, `"rate":"0 of 50 bursts"`). If it returns `"level":"reproduced"`, inspect the remaining difference and refine the fix.

## How to read evidence levels

| Level | Meaning | Action |
|---|---|---|
| `reproduced` | Burst result differed from the one-at-a-time baseline in >= 2 bursts (fails the build). | Inspect with `writeskew_get_finding`, fix the code, and prove it with `writeskew_verify`. |
| `suspected` | SQL trace reads then writes the same table without a lock, atomic update, or unique constraint (<= 1 burst violation; never fails the build). | Review the code path; protect it if the route handles critical state. |
| `fix_verified` | 0 violations across 50 bursts after a fix. | Finding is closed. |

## How to fix each bug class

Detailed explanations and examples live in Lane E's templates under [`src/writeskew/output/explain/`](../../src/writeskew/output/explain/README.md) and [Reading a finding](../../docs/reading-a-finding.md):

- **`limit_overrun`** ([template](../../src/writeskew/output/explain/limit_overrun.md)):
  - **Lock the row when reading it:** add `FOR UPDATE` (`db.get(Book, book_id, with_for_update=True)` or `select(Row).where(...).with_for_update()`), so a second request waits until the first saves and sees the updated value.
  - **Or check the limit inside the save:** `UPDATE table SET stock = stock - :qty WHERE id = :id AND stock >= :qty` and return `409 Conflict` when no row is updated.
- **`duplicate_creation`** ([template](../../src/writeskew/output/explain/duplicate_creation.md)):
  - **Enforce uniqueness in the database:** add a `UniqueConstraint` / `unique=True` on the column (and in the migration / schema setup), then catch `IntegrityError`, roll back, and return `409 Conflict` (or use PostgreSQL `INSERT ... ON CONFLICT DO NOTHING`).
  - **Do not use a row lock (`FOR UPDATE`) here:** there is no existing row to lock before the first request saves.
- **`lost_update`** ([template](../../src/writeskew/output/explain/lost_update.md)):
  - **Compute the update in SQL inside the save:** write `UPDATE wallets SET balance = balance + :amount WHERE user_id = :uid` (or `row.balance = Wallet.balance + amount` in SQLAlchemy) instead of adding in Python.
  - **Or lock the row on read** (`FOR UPDATE`), or add a SQLAlchemy `version_id_col` optimistic lock and retry on conflict.
- **`retry_duplication`** ([template](../../src/writeskew/output/explain/retry_duplication.md)):
  - **Save the `Idempotency-Key` first inside a unique constraint** (`session.execute(insert(IdempotencyKey).values(key=key))`) *before* charging a card or doing side-effecting work, and return the stored response on conflict.
  - **Do not save the key after the work:** concurrent retries will both finish the work before either saves the key.
