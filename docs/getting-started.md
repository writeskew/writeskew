# Getting started

You will install writeskew, check your machine, and watch it find three real race bugs in a small bookshop app. Then you will open the report. It takes about ten minutes the first time, most of it Docker building images.

Every command on this page was run on a Mac (Apple M5, 10 CPUs) with Docker Desktop 29.7.2 on 23 November 2026. The output shown is what it printed, shortened where it says so.

## What you need

| | |
|---|---|
| **Docker** with Compose v2, and running | [Docker Desktop](https://docs.docker.com/get-started/get-docker/) on macOS and Windows, or Docker Engine on Linux. Check with `docker compose version`. |
| **uv** | It installs writeskew and the right Python for you. [Install uv](https://docs.astral.sh/uv/getting-started/installation/), then check with `uv --version`. |
| **Git** | To download writeskew. |
| **macOS, Linux, or Windows with WSL2** | On Windows, run every command inside WSL2. |

You do not need Python, PostgreSQL, an account or an API key: uv brings Python, and writeskew starts PostgreSQL in its own sandbox.

## 1. Install

writeskew is not on PyPI yet (version 0.1 is planned for 6 December 2026), so install it from the repository:

```bash
git clone https://github.com/writeskew/writeskew
cd writeskew
uv sync
uv run writeskew --version
```

The last command prints `writeskew 0.0.1.dev0`. Every command below runs from this `writeskew` folder, and starts with `uv run`.

## 2. Check your machine

```bash
uv run writeskew doctor racebench/apps/bookshop/planted
```

`doctor` starts the bookshop in writeskew's sandbox and checks that it is safe and able to find a race:

```text
writeskew doctor  ws-planted-42a1ff
  PASS  Docker daemon reachable
  PASS  Docker Compose v2 (5.5.0)
  PASS  egress blocked: the sandbox got out 0 ways; the control container got out (proof the probe works)
  PASS  requests overlap (up to 4 at the same time) [4/4 across 1 burst on /books/3]
  PASS  info: app server runs 5 worker processes (not used for the verdict)
```

<small>Shortened: two lines of probe details are left out.</small>

The **first run takes a few minutes** (2 minutes 49 seconds here), because Docker builds the bookshop's images. Later runs reuse them.

What the checks mean:

- **egress blocked**: the app in the sandbox cannot reach the internet. A control container *can*, which proves the test itself works.
- **requests overlap**: your machine really runs several requests at the same moment. Without that, no race can show.

!!! warning "If a check says FAIL"
    **Docker daemon reachable** fails when Docker is not running: start Docker Desktop, wait until it says it is running, and try again. For any other FAIL, do not scan: the line says what failed. Ask in a [GitHub issue](https://github.com/writeskew/writeskew/issues) and paste the output.

## 3. Scan the bookshop

The bookshop is a small FastAPI shop with three race bugs planted on purpose. It is part of [RaceBench](racebench.md).

```bash
uv run writeskew scan racebench/apps/bookshop/planted
```

<div class="terminal" markdown>

```text
writeskew 0.0.1.dev0   planted   FastAPI, SQLAlchemy 2, PostgreSQL
Mapped 6 routes. 4 change data. 3 read, then write, the same table.

FAIL WS-001 POST /checkout         limit overrun   Reproduced 2 of 2 bursts
     books.stock = 1, 20 requests at once.
     One at a time: 1 row in orders. At once: 2 rows.
     read   app/checkout.py:23   SELECT books.id AS books_id, ... FROM books WHERE books.id = ...
     write  app/checkout.py:29   UPDATE books SET stock=%(stock)s::INTEGER WHERE books.id = ...

FAIL WS-002 POST /signup           duplicate creation   Reproduced 2 of 2 bursts
     20 requests at once.
     One at a time: 51 rows in users. At once: 53 rows.
     read   app/signup.py:21   SELECT id FROM users WHERE email = %(email)s
     write  app/signup.py:25   INSERT INTO users (name, email) VALUES (%(name)s, %(email)s) ...

FAIL WS-003 POST /wallet/deposit   lost update   Reproduced 2 of 2 bursts
     20 requests at once.
     One at a time: wallets.balance.sum = 5020. At once: 5002.
     read   app/wallet.py:22   SELECT balance FROM wallets WHERE user_id = %(uid)s
     write  app/wallet.py:27   UPDATE wallets SET balance = %(bal)s WHERE user_id = %(uid)s

0 routes passed. Exit code 1.
```

</div>

<small>The scan took 15 seconds. Shortened: the long SQL lines are cut with "...".</small>

How to read one finding, WS-001:

- **FAIL WS-001 POST /checkout**: the route with the bug. **limit overrun** is the kind of bug: more was sold than there was.
- **Reproduced 2 of 2 bursts**: writeskew sent the requests at once and the data broke both times. It stops after 2 broken bursts, because that is proof enough.
- **books.stock = 1**: it set the stock to 1 copy before each run, to put the data at its limit.
- **One at a time: 1 row in orders. At once: 2 rows.** The same requests, sent one by one, made 1 order. Sent at the same moment, they made 2 orders for the 1 copy.
- **read** and **write**: the two lines of code. Between them is the race window, where a second request still sees the old stock.

The numbers can differ a little on your machine: a race depends on timing.

The scan exits with **code 1**, because it reproduced a bug. In CI, that fails the build.

## 4. Look at one finding in the terminal

```bash
uv run writeskew show WS-001 racebench/apps/bookshop/planted
```

```text
Timeline:
t          buyer A                                     | buyer B
---------  --------------------------------------------+--------------------------------------------
0.00 ms    reads stock = 1 (app/checkout.py:23)        |
0.90 ms                                                | reads stock = 1 (app/checkout.py:23)
1.70 ms    writes stock = 0, adds order 1              |
2.20 ms                                                | writes stock = 0, adds order 2
3.53 ms    commits                                     |
4.23 ms    201 Created                                 |
5.92 ms                                                | commits
6.62 ms                                                | 201 Created
```

<small>Shortened: the finding's summary and its list of differences come first.</small>

Buyer B reads the stock 0.9 ms after buyer A, before A saves. Both see 1 copy, so both buy it.

## 5. Open the report

```bash
uv run writeskew report racebench/apps/bookshop/planted
```

It prints the path of one HTML file, `racebench/apps/bookshop/planted/.writeskew/writeskew-report.html`. Open that file in your browser. Add `--open` to the command to open it for you.

The report is a single file: it works offline, and you can attach it to a CI run or send it to a teammate. [Reading a finding](reading-a-finding.md) explains every part of it.

writeskew keeps its results in a `.writeskew/` folder next to the app. You can delete that folder at any time.

## 6. See what a pass looks like

The bookshop has a clean twin: the same app with all three bugs fixed.

```bash
uv run writeskew scan racebench/apps/bookshop/clean
```

```text
writeskew 0.0.1.dev0   clean   FastAPI, SQLAlchemy 2, PostgreSQL
Mapped 6 routes. 4 change data. 0 read, then write, the same table.

0 routes passed. Exit code 0.
```

No findings, and exit **code 0**. The checkout fix is one line, a row lock on the read at line 23: compare `app/checkout.py` in `racebench/apps/bookshop/planted` and `racebench/apps/bookshop/clean`.

## Next

- [How it works](how-it-works.md): why "one at a time, then all at once" finds these bugs.
- [Reading a finding](reading-a-finding.md): the report, part by part, and how to fix each kind of bug.
- [Safety](safety.md): what the sandbox guarantees. Scan only local copies of code you have the right to run.
- **Your own app.** Version 0.1 supports FastAPI with SQLAlchemy 2 (sync or async) and PostgreSQL 14 or later, started with Docker Compose. The [CLI reference](cli.md) lists the options for `scan`.
