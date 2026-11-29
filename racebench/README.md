# RaceBench

Our benchmark. Owner: lane B (Pawan).

Each app has a **planted** version with known race bugs and a **clean** twin. The twin is identical except for the fix (a row lock, a conditional update, or a unique constraint). writeskew must report the planted bugs and **nothing** on the twin.

| App | Stack | Bugs planted | Status |
|---|---|---|---|
| `apps/bookshop` | FastAPI, SQLAlchemy 2 (sync), PostgreSQL | `POST /checkout` limit overrun | done (week 1 spike) |
| `apps/bookshop` | | `POST /signup` duplicate creation, `POST /wallet/deposit` lost update | S2-B-01 |
| `apps/couponshop` | FastAPI, SQLAlchemy 2 **async** | coupon limit overrun, payment retry duplication, lost update | S3-B-02 |
| `apps/ledger` | FastAPI, SQLAlchemy 2 (sync), repository pattern | 6 bugs across all 4 classes, different code shapes | S4-B-01 |

`bugs.yaml` in each app lists every planted bug: route, class, read line, write line. `racebench/measure.py` (S4-B-02) compares a scan with it.

### Bug classes across public RaceBench

| Class | Bookshop | Couponshop | Ledger | Total |
|---|---|---|---|---|
| `limit_overrun` | 1 (`POST /checkout`) | 1 (`POST /coupons/redeem`) | 1 (`POST /withdrawals`) | **3** |
| `duplicate_creation` | 1 (`POST /signup`) | 0 | 2 (`POST /accounts`, `POST /invoices`) | **3** |
| `lost_update` | 1 (`POST /wallet/deposit`) | 1 (`POST /points/add`) | 1 (`POST /transfers`) | **3** |
| `retry_duplication` | 0 | 1 (`POST /payments`) | 2 (`POST /payouts`, `POST /notifications`) | **3** |
| **Total** | **3** | **3** | **6** | **12** |

## Bookshop (`apps/bookshop`)

The bookshop benchmark covers three race bug classes and a nondeterministic false-alarm trap:

- `POST /checkout`: **limit overrun**. Sells a book copy if stock > 0. Planted twin reads without locking, clean twin locks the row with `SELECT ... FOR UPDATE`.
- `POST /signup`: **duplicate creation**. Registers a new user with `{email, name}`. Planted twin checks if email exists and inserts without a database unique constraint; clean twin enforces uniqueness on `users.email` and catches `IntegrityError` -> 409.
- `POST /wallet/deposit`: **lost update**. Adds funds to a user's wallet. Planted twin performs read-modify-write in Python; clean twin uses an atomic SQL update (`balance = balance + :amount`).
- `POST /lottery`: **nondeterminism trap**. Inserts a draw row with a random prize (0 or 10). Code is byte-identical in both twins; it is not a race condition and must not be reported as a bug.

### `bugs.yaml` format

```yaml
bugs:
  - route: "POST /checkout"
    class: "limit_overrun"
    read: "app/checkout.py:23"
    write: "app/checkout.py:37"
  - route: "POST /signup"
    class: "duplicate_creation"
    read: "app/signup.py:21"
    write: "app/signup.py:25"
  - route: "POST /wallet/deposit"
    class: "lost_update"
    read: "app/wallet.py:22"
    write: "app/wallet.py:27"
```

In `racebench/apps/bookshop/clean/bugs.yaml`, the list is empty (`bugs: []`).

### Running the burst check

Prove that planted bugs reproduce and clean twins stay clean with `burst_check.py`:

```bash
uv run python racebench/apps/bookshop/burst_check.py planted
uv run python racebench/apps/bookshop/burst_check.py clean
```

## Couponshop (`apps/couponshop`)

A fully async FastAPI + SQLAlchemy 2 (`asyncpg`) app featuring different code shapes and the retry duplication bug class. No auth required.

- `POST /coupons/redeem`: **limit overrun**. Reads `coupons.used` boolean flag. Planted twin reads without locking, creates a redemption row, and updates `used = true` in separate statements. Clean twin performs an atomic conditional update (`UPDATE coupons SET used = true WHERE code = :c AND used = false`) and only creates a redemption if 1 row was changed.
- `POST /payments`: **retry duplication**. Takes an `Idempotency-Key` header. Planted twin checks if the key exists via `SELECT`; if absent, it calls the payment provider stub (`https://api.stripe.com/v1/charges` via `httpx.AsyncClient`), then inserts the key. Clean twin inserts the key first with `INSERT ... ON CONFLICT (key) DO NOTHING`; only the winning request proceeds to charge the provider stub, preventing retry duplication.
- `POST /points/add`: **lost update**. Route contains no SQL and delegates to service layer (`app/services/points.py`). Planted twin reads `accounts.points`, computes the sum in Python, and updates `points = new`. Clean twin uses an atomic SQL expression (`UPDATE accounts SET points = points + :p WHERE id = 1 RETURNING points`).

### Running the burst check

Prove that planted bugs reproduce and clean twins stay clean with `burst_check.py`:

```bash
uv run python racebench/apps/couponshop/burst_check.py planted
uv run python racebench/apps/couponshop/burst_check.py clean
```

## Ledger (`apps/ledger`)

A synchronous FastAPI + SQLAlchemy 2 (`psycopg`) app featuring 6 planted bugs covering all 4 bug classes and diverse real-world architectural patterns (repository class, raw `text()` SQL, dependency row loading, background-free account transfer, and third-party stubs). No auth required.

- `POST /withdrawals`: **limit overrun**. FastAPI dependency (`get_account_for_withdrawal`) loads the account row and the route updates the balance using computed values without locking. Clean twin locks the row with `SELECT ... FOR UPDATE` in the dependency.
- `POST /accounts`: **duplicate creation**. Uses repository class pattern (`AccountRepository.find_by_account_number()` then `create()`). Planted twin lacks a database unique constraint on `accounts.account_number`; clean twin enforces uniqueness and catches `IntegrityError` -> 409.
- `POST /invoices`: **duplicate creation**. Uses raw `text()` SQL queries inside the route. Planted twin checks if the reference exists and inserts without a unique constraint; clean twin enforces a unique index on `invoices.reference` and handles conflicts -> 409.
- `POST /transfers`: **lost update**. Transfers funds between two accounts using `session.execute(update(...))` with Python-computed balances on two distinct rows simultaneously. Planted twin overwrites concurrent transfers; clean twin locks both rows in sorted ID order (`with_for_update().order_by(Account.id)`).
- `POST /payouts`: **retry duplication**. Takes an `Idempotency-Key` header and calls the Stripe provider stub (`https://api.stripe.com/v1/charges`). Planted twin checks key existence, calls the stub, then inserts the key (2 stub charges); clean twin inserts the key first under a unique constraint and only calls the provider if inserted (1 stub charge).
- `POST /notifications`: **retry duplication**. Takes an `Idempotency-Key` header and calls the SendGrid email provider stub (`https://api.sendgrid.com/v3/mail/send`). Planted twin checks then calls the stub (2 stub emails); clean twin inserts the key first under a unique constraint (1 stub email).

### Running the burst check

Prove that planted bugs reproduce and clean twins stay clean with `burst_check.py`:

```bash
uv run python racebench/apps/ledger/burst_check.py planted
uv run python racebench/apps/ledger/burst_check.py clean
```

## The held-out set

The held-out apps live in a **private** repo (`writeskew/racebench-heldout`), written by Pawan only (S2-B-04, S4-B-03). Tejas and Rafi tune detection, so they must not open it before the S5 measurement (S5-B-01). Rafi is an org owner and can technically see it: don't.

Held-out measurement report (frozen SHA `ef3eb79`, without revealing held-out code): [`results/2026-11-30-heldout.md`](results/2026-11-30-heldout.md) — **75.0%** overall recall (`6/8`: `lost_update` `100.0%`, `retry_duplication` `100.0%`, `limit_overrun` `50.0%`, `duplicate_creation` `50.0%`), **0** false alarms, **100.0%** attribution (`6/6`), **100.0%** stability, **33.2s** mean scan time.
