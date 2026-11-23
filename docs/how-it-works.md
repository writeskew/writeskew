# How it works

A race bug hides between two steps: a request **reads** a value, decides, and later **saves**. If a second request reads the same value in that gap, both decide on old data. Your tests never see it, because they send one request at a time.

writeskew sends the same requests both ways and compares the results.

## The idea in one sentence

A correct app gives a result that **some one-at-a-time order could also give**. If sending the requests at once gives any other result, the app has a race bug, and the difference shows what broke.

You do not write a scenario or say what "correct" means. The one-at-a-time run is the answer key.

## The six steps

1. **Map the app.** writeskew reads the OpenAPI schema and the SQLAlchemy models. It runs each route that changes data once and records every SQL statement, with the line of code that sent it.
2. **Pick targets.** A target is a route that reads a table and later writes the same table, with nothing to stop a second request in between: no row lock, no update in one step, no unique rule.
3. **Put the data at its limit.** Stock 1, a coupon used 0 times, a balance equal to one withdrawal. A race shows most clearly at a limit.
4. **One at a time, then all at once.** writeskew sends N copies of the request one after another and records the result. It restores the database. Then it sends the same N copies in one burst, all arriving at the same moment.
5. **Compare.** It counts and sums every table, every response code and every call to a fake payment or email service. Any count that differs between the two runs is a finding.
6. **Prove, point, keep.** It repeats the burst and reports how often the data broke, for example "Reproduced 9 of 10 bursts". It shows the read line and the write line. It writes a pytest test that fails now and passes after the fix.

## The four kinds of bug

| Kind | In plain words | Example |
|---|---|---|
| Limit overrun | More is taken than there is | The last copy of a book is sold twice |
| Duplicate creation | One thing is created twice | Two accounts with one email |
| Lost update | One save erases another | Two deposits, but the balance grows by one |
| Retry duplication | A retried request runs twice | A retried payment charges the card twice |

All four are found by the same check. [Reading a finding](reading-a-finding.md) shows how each one looks in the report, and how to fix it.

## How sure is a finding?

A race depends on timing, so one burst can miss. writeskew repeats each burst and shows the count, never a confidence score.

| Evidence | What it means |
|---|---|
| **Reproduced** | The data broke in at least 2 bursts. The rate says how often, for example 9 of 10. This fails your build. |
| **Suspected** | The code reads, then writes, with no protection, but bursts did not break the data. Worth a look; it never fails your build. |
| **Fix verified** | After a fix, `writeskew verify` ran 50 bursts and the data never broke. |

## Where it runs

Everything runs on your machine, inside a Docker sandbox that writeskew controls. No LLM is needed, and nothing leaves your machine. See [Safety](safety.md).

For the code's structure and the seams between its parts, see [Architecture](architecture.md).
