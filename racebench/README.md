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

## The held-out set

The held-out apps live in a **private** repo (`writeskew/racebench-heldout`), written by Pawan only (S2-B-04, S4-B-03). Tejas and Rafi tune detection, so they must not open it before the S5 measurement (S5-B-01). Rafi is an org owner and can technically see it: don't.
