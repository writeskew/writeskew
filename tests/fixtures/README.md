# Fixtures: the contract in example form

Every lane tests against these files, so no lane waits for another (see `src/writeskew/core/models.py`).

| File | Model | Made by | Used by |
|---|---|---|---|
| `openapi_bookshop.json` | raw OpenAPI 3.1 | the real planted bookshop | A (route mapping) |
| `trace_bookshop_checkout.jsonl` | `SqlEvent` per line | the real planted bookshop, one dry-run `POST /checkout` | A (targets), B (boundary seeding) |
| `trace_bookshop_checkout_clean.jsonl` | `SqlEvent` per line | the clean twin; the book read has `FOR UPDATE` | A (must NOT be a target) |
| `trace_bookshop_signup.jsonl` | `SqlEvent` per line | the real planted bookshop, one dry-run `POST /signup` | A (duplicate creation target) |
| `trace_bookshop_signup_clean.jsonl` | `SqlEvent` per line | the clean twin; unique index on `users.email` | A (must NOT be a target) |
| `trace_bookshop_wallet_deposit.jsonl` | `SqlEvent` per line | the real planted bookshop, one dry-run `POST /wallet/deposit` | A (lost update target) |
| `trace_bookshop_wallet_deposit_clean.jsonl` | `SqlEvent` per line | the clean twin; atomic update `balance = balance + :amount` | A (must NOT be a target) |
| `finding_ws001.json` | `Finding` | spike numbers; **illustrative timeline** | D (terminal, report, pytest), E (report UI) |
| `scan_report_bookshop.json` | `ScanReport` | same | D, E |

Regenerate:

```bash
# needs a local PostgreSQL with the bookshop databases (see spike/README.md)
uv run python tests/fixtures/make_bookshop_fixtures.py all
uv run python tests/fixtures/make_report_fixtures.py
```

Two things these traces already show (read them before task S1-A-04):

1. **The UPDATE's call site is `db.commit()` (line 37), not the assignment `book.stock = ...` (line 29).** The ORM flushes at commit. Pointing at line 37 is correct, but it doesn't help much. Task S3-A-03 maps flushed writes back to the line that set the attribute.
2. **`before_cursor_execute` does not see the value that the SELECT returned.** Boundary seeding (S1-B-04) reads the row's value from the database before the dry run, and compares it with the UPDATE parameter (12 → 11 means "each request takes 1", so the boundary is `stock = 1`).

If you change a model in `core/models.py`, regenerate these files in the same PR. `tests/test_contracts.py` fails if they no longer validate.
