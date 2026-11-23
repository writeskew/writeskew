---
title: writeskew
description: Your tests send one request at a time. writeskew sends them together and shows what breaks.
hide:
  - navigation
  - toc
---

<div class="ws-hero" markdown>

# Your tests send one request at a time. writeskew sends them <span class="ws-at-once">at once</span>.

<p class="lead">writeskew finds the bugs that appear only when requests arrive at the same moment: the last book sold twice, one email with two accounts, a deposit that disappears. It proves each one against your real database, points to the two lines of code, and writes a failing test. It runs on your machine, in a sandbox.</p>

</div>

<div class="terminal" markdown>

```text
$ writeskew scan racebench/apps/bookshop/planted
writeskew 0.0.1.dev0   planted   FastAPI, SQLAlchemy 2, PostgreSQL
Mapped 6 routes. 4 change data. 3 read, then write, the same table.

FAIL WS-001 POST /checkout         limit overrun        Reproduced 10 of 10 bursts
     books.stock = 1, 2 requests at once.
     One at a time: 1 row in orders. At once: 2 rows.
     read   app/checkout.py:23
     write  app/checkout.py:37

FAIL WS-002 POST /signup           duplicate creation   Reproduced 10 of 10 bursts
FAIL WS-003 POST /wallet/deposit   lost update          Reproduced 9 of 10 bursts

0 routes passed. Exit code 1.
```

</div>

<small>A real scan of RaceBench's bookshop, which has three races planted on purpose (16 November 2026, shortened: the SQL is left out). On its clean twin, where each race is fixed, the same command finds nothing and exits 0.</small>

<div class="grid cards" markdown>

-   <span class="ws-step">01</span>

    **[Getting started](getting-started.md)**

    ---

    Install, check your machine with `writeskew doctor`, and scan the bookshop.

-   <span class="ws-step">02</span>

    **[How it works](how-it-works.md)**

    ---

    One at a time, then all at once. If the results differ, that is the bug.

-   <span class="ws-step">03</span>

    **[Reading a finding](reading-a-finding.md)**

    ---

    The timeline, the two lines of code, the evidence and the fix.

-   <span class="ws-step">04</span>

    **[Safety](safety.md)**

    ---

    writeskew changes data on purpose, so it only works inside its own sandbox.

</div>

!!! note "Status: pre-alpha"
    writeskew 0.1 is planned for **6 December 2026** and is not on PyPI yet. Until then, [Getting started](getting-started.md) installs it from the repository. v0.1 supports FastAPI, SQLAlchemy 2 (sync and async) and PostgreSQL 14 or later, with Docker Compose v2.
