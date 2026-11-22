# Reading a finding

`writeskew report` writes one HTML file with every finding in it. Each finding answers four questions, in this order: **what broke**, **how sure** writeskew is, **where** in your code, and **how to fix it**.

The picture is a real finding: WS-001 from the bookshop scan in [Getting started](getting-started.md), with numbers added on the left.

![WS-001 in the HTML report, with numbered markers 1 to 8 on its parts: the headline, the evidence card, the setup card, where the bug is, what changed, the race on one time axis, why it happens, and how to fix it.](assets/images/reading-a-finding-light.png#only-light){ loading=lazy }
![WS-001 in the HTML report, with numbered markers 1 to 8 on its parts: the headline, the evidence card, the setup card, where the bug is, what changed, the race on one time axis, why it happens, and how to fix it.](assets/images/reading-a-finding-dark.png#only-dark){ loading=lazy }

<small>From the report of a real scan of `racebench/apps/bookshop/planted`, 23 November 2026.</small>

## The parts, one by one

**1. The headline.** The finding's ID, the route, and the kind of bug (here *oversell*: more sold than there was). Under it, the damage in one line: "One at a time: 1 row in orders. At once: 2 rows." The broken number is marked.

**2. The evidence.** How often the data broke: "2 of 2 bursts". A burst is a set of copies of the request, sent at the same moment. *Reproduced* means the data broke in at least 2 bursts, and it fails your build. The card also says how few buyers it takes: here 2 at once are enough.

**3. The setup.** What writeskew did to the data before every run, so you can do the same in a test. Here: the book's `stock` was set to 1, and 2 requests came from one user.

**4. Where the bug is.** The read (line 23, "reads the stock") and the save (line 29, "saves the new stock"), with the SQL each one sent. The shaded band between them is the **race window**: the time between a request's read and its save, where a second request still sees the old value.

**5. What changed.** The same requests, from the same starting data, sent one at a time and then all at once. Every count that differs is listed: here 1 order against 2, and ₹499 against ₹998. Open *Everything we measured* for the full list.

**6. The race, on one time axis.** One bar per buyer, from its read to its save. The hatched part is where the bug happens: both buyers have read, neither has saved. Select a read or a write to see its line of code.

**7. Why it happens.** The same story in words, with the numbers and the two line numbers from this finding.

**8. How to fix it.** The usual fixes, the best one first, with the SQL or the SQLAlchemy change. Fix it, then run `writeskew verify WS-001`: 0 broken bursts out of 50 gives **Fix verified**.

!!! note "`writeskew verify` is not built yet"
    It is planned for v0.1 (task S4-C-01). Until then, run the scan again after your fix: the finding should be gone.

## How sure is it?

writeskew never shows a confidence score. It shows what happened.

| Evidence | It means | Fails the build |
|---|---|---|
| **Reproduced** | The data broke in at least 2 bursts. The rate says how often. | Yes |
| **Suspected** | The code reads, then writes, with nothing to protect it, but no burst broke the data. Worth a look. | No |
| **Fix verified** | After a change, 50 bursts and the data never broke. | No |

A race depends on timing, so a real bug can sometimes hold for a burst. That is why writeskew sends several bursts and shows the count.

## The four kinds of bug, and their fixes

The fixes below are the same words the report uses. They are filled in for the RaceBench bookshop: change the table, column and line to yours.

### Limit overrun: more is taken than there is

Two requests both read that one copy is left, and both take it. *Bookshop:* `POST /checkout` sells the last copy twice.

<!-- explain-fix: limit_overrun table=books column=stock read_line=23 -->

### Duplicate creation: one thing is created twice

Two requests both look for a row, find none, and both create it. *Bookshop:* `POST /signup` makes more than one account with the same email: 53 rows in `users` at once, against 51 one at a time.

<!-- explain-fix: duplicate_creation metric_table=users metric_column=email -->

### Lost update: one save erases another

Two requests both read a balance, both add to it in Python, and the second save writes over the first. *Bookshop:* 20 deposits at once to `POST /wallet/deposit`, and most are lost: the balances add up to 5002, against 5020 one at a time.

<!-- explain-fix: lost_update metric_table=wallets metric_column=balance read_line=22 -->

### Retry duplication: a retried request runs twice

A client sends the same request again because the first one was slow, and both copies do the work. *Couponshop* (RaceBench): a retried `POST /payments` charges the card twice.

<!-- explain-fix: retry_duplication -->

## The terminal and the JSON

The same finding is in the terminal (`writeskew show WS-001`, see [Getting started](getting-started.md#4-look-at-one-finding-in-the-terminal)) and in `.writeskew/writeskew-findings.json`, for scripts and CI.
