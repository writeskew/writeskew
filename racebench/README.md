# RaceBench

Our benchmark. Owner: lane B (Pawan).

Each app has a **planted** version with known race bugs and a **clean** twin. The twin is identical except for the fix (a row lock, a conditional update, or a unique constraint). writeskew must report the planted bugs and **nothing** on the twin.

| App | Stack | Bugs planted | Status |
|---|---|---|---|
| `apps/bookshop` | FastAPI, SQLAlchemy 2 (sync), PostgreSQL | `POST /checkout` limit overrun | done (week 1 spike) |
| `apps/bookshop` | | `POST /signup` duplicate creation, `POST /wallet/deposit` lost update | S2-B-01 |
| `apps/couponshop` | FastAPI, SQLAlchemy 2 **async** | coupon limit overrun, payment retry duplication, lost update | S3-B-02 |
| `apps/ledger` | FastAPI, SQLAlchemy 2 (sync), repository pattern | one of each class, different code shapes | S4-B-01 |

`bugs.yaml` in each app lists every planted bug: route, class, read line, write line. `racebench/measure.py` (S4-B-02) compares a scan with it.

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

## The held-out set

The held-out apps live in a **private** repo (`writeskew/racebench-heldout`), written by Pawan only (S2-B-04, S4-B-03). Tejas and Rafi tune detection, so they must not open it before the S5 measurement (S5-B-01). Rafi is an org owner and can technically see it: don't.
