# Explanations: the words for each bug class

Task S1-E-03 (FR-21). Owner: Javeria (lane E). These templates explain a finding to a junior developer who has never heard of a race condition. The tool fills them in from a `Finding`; the report and the terminal show the result.

| Bug class | Template | Plain name |
|---|---|---|
| `limit_overrun` | [`limit_overrun.md`](limit_overrun.md) | More is taken than there is |
| `duplicate_creation` | [`duplicate_creation.md`](duplicate_creation.md) | One thing is created twice |
| `lost_update` | [`lost_update.md`](lost_update.md) | One save erases another |
| `retry_duplication` | [`retry_duplication.md`](retry_duplication.md) | A retried request runs twice |

## Writing rules

1. **Short sentences, one idea each.** At most 22 words. Read it aloud: if a sentence needs a breath in the middle, split it.
2. **Active voice.** "Request A reads the stock", not "the stock is read".
3. **Present tense.** The bug is still there: "both read", not "both read before" or "both had read".
4. **Approved terms only** for the race itself: *read*, *write*, *save*, *copy*, *request* (or *buyer* in hand-written examples), *race window*. Say "at once" or "at the same moment".
5. **Every technical term is explained once**, in the template that uses it, the first time it appears. Each template must make sense on its own: the report shows one at a time.
6. **Numbers, lines and names come from the finding**, never from the writer. No "about", no "probably", no confidence words: the evidence is the rate.
7. **Code is code.** Table, column and metric names, SQL and Python go in backticks. Normal text never carries a value without saying what it is.
8. **Say what does not work, when people will try it.** A row lock cannot stop a duplicate insert. Saving an idempotency key after the work does not stop a retry.

### Words to avoid

| Avoid | Say |
|---|---|
| concurrent, concurrency, simultaneous, parallel | at once, at the same moment |
| race condition (in the text) | the race window, or say what happened |
| TOCTOU, check-then-act, write skew, anomaly | read, then save |
| atomic, atomically | in one step, inside the save |
| mutex, semaphore, thread | a row lock (explained) |
| isolation level, serializable, MVCC | do not mention: the fixes below do not need them |
| transaction, commit (in the text) | save |
| insert, persist, flush (in the text) | save (code may still say `INSERT` or `flush()`) |
| idempotent | the same on every retry |

### Glossary: the terms the templates explain

| Term | The one-line explanation the templates use |
|---|---|
| race window | The gap between a request's read and its save, where other requests still see the old value. |
| row lock (`FOR UPDATE`) | Makes the next request wait until the first one saves. |
| unique constraint | A rule in the database: no two rows may have the same value. |
| idempotency key | An ID the client sends with a request, the same on every retry. |
| version column | Counts the saves of a row, so a save can notice that the row changed since it was read. |

## Template format

Each template is Markdown with a title and four sections, in this order. [`__init__.py`](__init__.py) cuts them apart and fills them in.

| Section | Holds | Limit |
|---|---|---|
| `# <Class name>: <plain name>` | The title | One line |
| `## What happened` | The story of two requests, then the numbers | 3 sentences |
| `## Why` | The race window, with the two line numbers | 2 sentences |
| `## How to fix` | The usual fixes as a list, the best one first; each starts with a bold instruction | |
| `## Fix example` | One line of SQLAlchemy, then one or two sentences that explain it | One code line |

```python
from writeskew.output.explain import explanation, render

finding.explanation = explanation(finding)  # "what happened" + "why", one paragraph
parts = render(finding)  # {"title", "what", "why", "fix", "example"} for the report
```

`render()` raises `ValueError` when a template needs a placeholder that the finding cannot fill (for example, a limit overrun with no `boundary`), so a missing value never prints as `{column}`.

## Placeholders

Every `{placeholder}` maps to a field of `Finding` in [`core/models.py`](../../core/models.py). Lists such as `response.codes` print as `201, 409`. `tests/test_explain.py` checks that every placeholder a template uses is in this table and in `PLACEHOLDERS`.

| Placeholder | `Finding` field | WS-001 value |
|---|---|---|
| `{id}` | `id` | `WS-001` |
| `{route}` | `route` | `POST /checkout` |
| `{n}` | `n` | `20` |
| `{rate}` | `rate` (as text) | `9 of 10 bursts` |
| `{smallest_n}` | `smallest_n` (left out when null) | `2` |
| `{table}` | `boundary[0].table` | `books` |
| `{column}` | `boundary[0].set`, the first key | `stock` |
| `{limit}` | `boundary[0].set`, the first value | `1` |
| `{file}` | `read_site.file` (or `write_site.file`) | `app/checkout.py` |
| `{read_line}` | `read_site.line` | `23` |
| `{write_line}` | `write_site.line` | `37` |
| `{metric}` | `differences[0].metric` | `orders.count` |
| `{metric_table}` | `differences[0].metric`, the part before the first dot (not for `response.` or `stub.`) | `orders` |
| `{metric_column}` | `differences[0].metric`, the middle of `<table>.<column>.sum` or `.dupes` | none for WS-001 |
| `{serial}` | `differences[0].serial` | `1` |
| `{burst}` | `differences[0].burst` | `14` |

`{n}` is the size of the small detection bursts. `{serial}` and `{burst}` usually come from the larger impact burst, so never put `{n}` in the same sentence as them.

What each template needs:

| Template | Placeholders |
|---|---|
| `limit_overrun` | `table`, `column`, `limit`, `metric`, `serial`, `burst`, `read_line`, `write_line` |
| `duplicate_creation` | `metric`, `metric_table`, `metric_column` (a `.dupes` metric), `serial`, `burst`, `read_line`, `write_line` |
| `lost_update` | `metric`, `metric_table`, `metric_column` (a `.sum` metric), `serial`, `burst`, `read_line`, `write_line` |
| `retry_duplication` | `metric`, `serial`, `burst`, `read_line`, `write_line` |

## Filled by hand: WS-001

The limit-overrun template filled with [`finding_ws001.json`](../../../../tests/fixtures/finding_ws001.json), next to the fixture's `explanation`:

| | Text |
|---|---|
| **Template, filled** | Request A and request B both read `books.stock = 1` before either one saves. Each one sees enough, so each one goes ahead. When they arrive together, `orders.count` ends at 14, not 1. Between the read at line 23 and the save at line 37, other requests still see the old `stock`. That gap is the race window, and every request in it passes the check. |
| **Fixture today** | Buyer A and buyer B both read stock = 1 before either one saved. Each one saw enough stock, so each one created an order. One copy was sold twice. Stock still shows 0, so the stock column hides the bug: only the order count shows it. |

What each does better:

- **The fixture** tells a better story about the bookshop: "buyer", "copy" and "order" are the shop's words, and "the stock column hides the bug" is a real insight. The tool cannot write it: it does not know that rows in `books` are copies, and it would need a rule for "a checked column that did not change".
- **The template** is what the tool will print for every app. It is in the present tense, it names the two lines, it explains the race window, and it carries the numbers.

**Recommendation (a fixture change, so Rafi decides):** set the fixture's `explanation` to the filled template text above, so that lane D's terminal and report tests and lane E's report design show what a real scan prints. Keep the bookshop wording for the landing page and the demo, where we write by hand. This PR does not change the fixture.

## Fix examples: technical check

The one-line fixes were written against SQLAlchemy 2 and PostgreSQL 16 behaviour in READ COMMITTED (PostgreSQL's default):

| Template | Fix example | Why it works |
|---|---|---|
| `limit_overrun` | `.with_for_update()` on the `select()` | The second `SELECT … FOR UPDATE` blocks until the first request commits, then returns the committed row (stock 0). |
| `duplicate_creation` | `__table_args__ = (UniqueConstraint("<column>"),)` | The second `INSERT` waits for the first to commit, then fails with a unique violation (`IntegrityError`). |
| `lost_update` | `row.<column> = Row.<column> + amount` | Assigning a SQL expression makes the flush emit `SET <column> = <column> + :amount`. The second `UPDATE` waits for the row lock, then re-reads the row before it adds. |
| `retry_duplication` | `session.execute(insert(IdempotencyKey).values(key=key))` | `session.execute()` sends the `INSERT` at once, before any work. A second copy with the same key blocks on the unique index, then fails once the first copy commits. |

**Tejas reviews these** before merge (acceptance criterion).
