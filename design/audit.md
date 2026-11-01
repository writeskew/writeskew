# Design audit: what the brand keeps

Task S0-E-01. Owner: Javeria (lane E). Read with [the design brief](../docs/design/brief.md) and [the brand](brand.md).

## Setup

`make setup` and `make check` pass on my machine (2 November 2026): ruff clean, 77 files formatted, 23 unit tests passed, 90 scrum tasks OK.

## What the report should not show

The report template receives exactly [`finding_ws001.json`](../tests/fixtures/finding_ws001.json). Most fields should appear in some form. The ones below should **not** be shown as they are, either because they say nothing to a reader or because they say the wrong thing.

| Field | Value in the fixture | Do not show it because | Show instead |
|---|---|---|---|
| `bug_class` | `limit_overrun` | An enum is a code word. "Limit overrun" is jargon on its own. | "Oversell: more sold than there was", with the class name as a small label. |
| `identity` | `many-users` | It reads like a flag, and the hyphen hides the meaning. | "20 different signed-in buyers", in the setup notes. |
| `boundary[].where`, `boundary[].set` | `{"id": 7}`, `{"stock": 1}` | Raw dicts look like a debug dump. | One sentence: "We set book 7 to 1 copy in stock", then `boundary[].reason`. |
| `serial.metrics`, `worst_burst.metrics` (as a whole) | 5 metrics each | Two of the five did not change. Listing all five buries the three that did. | Only the metrics in `differences`. The unchanged ones go in a closed "Everything we measured" section. |
| `books.stock.sum` | 17 one at a time, 17 at once | It is the sum over **every** book, not book 7, so "17" next to "1 copy" looks like an error. It is also unchanged, which a reader takes as "stock is fine". | The `explanation` already says the stock column hides the bug. Let that sentence carry it. |
| `response.codes` | `[201, 409]` both times | It is the **set** of codes, so it is the same in both runs, while 13 more buyers got 201 Created at once. Shown as is, it says "no difference" exactly where there is one. | Counts per code from the timeline or the run, for example "14 × 201 Created, 6 × 409 Conflict", once lane C records them. Until then, leave it out. |
| Metric keys | `orders.total_paise.sum` | Dotted keys are internal names. | Plain labels: "Orders", "Copies sold", "Money taken". |
| Paise values | `59900`, `838600` | Nobody reads money in paise. | Rupees with grouping: "₹599 → ₹8,386". |
| `orders.qty.sum` when it equals `orders.count` | 1 and 14, same as the count | Two rows with the same numbers look like a repeat. | Show "Copies sold" only when it differs from "Orders" (a buyer took more than one copy). |
| `timeline[].request` | `0`, `1` | A 0-based index is a programmer's count. | "Buyer A", "Buyer B", … with their lane colour **and** the name (brief, principle 2). |
| `timeline[].call_site` on every event | the same two lines, repeated | It repeats `read_site` and `write_site` in every row and pushes the story off screen. | Only on hover or focus of an event, and once in the "Where in the code" section. |
| `timeline[]` with `action: "commit"` as its own row | 2 rows | The commit is the end of the write, not a separate step, to a reader. | The end of the buyer's bar. The race window runs from the read to the commit. |
| `level` as the raw value | `reproduced` | A lowercase enum. On its own it does not say how sure we are. | "Reproduced" as a label, with the evidence next to it: "9 of 10 bursts" (brief, principle 4). |

Fields to show, with one caution each:

- `write_site` is line 37, the `db.commit()`: the ORM flushes the UPDATE at commit (see [`tests/fixtures/README.md`](../tests/fixtures/README.md)). Label it "saved at line 37", not "writes at line 37", until task S3-A-03 maps it back to the line that set the attribute.
- `timeline` in this fixture is **illustrative** (0 to 3.3 ms, 2 buyers). The real race captured for the brand ([`brand/gen/data/race.json`](brand/gen/data/race.json)) had 18 buyers read `stock = 1` within 9 ms and commit between 124 and 167 ms. The timeline must work for 2 lanes and for 20, and for windows from microseconds to a few hundred milliseconds. It should say how many buyers it shows: "Showing 2 of the 14 buyers who got an order".
- `smallest_n` (2) is strong evidence: "it fails with as few as 2 buyers". Show it when it is present; hide the line when it is null.
- `read_sql` and `write_sql` keep their `%(pk_1)s` placeholders. Show them as they are, in a code block, with one gloss line: "`%(…)s` is a value filled in at run time".
- `test_path` should come with the command to run it: `uv run pytest tests/writeskew/test_ws_001_checkout.py`.

## References

Links only; no images from these are committed. Each one is here for one thing writeskew should learn from it.

- [Bartosz Ciechanowski](https://ciechanow.ski/): explains a mechanism by letting you move it. The model for the draggable race window: one control, and the picture answers at once.
- [Jepsen analyses](https://jepsen.io/analyses): concurrency bugs reported from evidence. Every claim points to a history you can check. The model for "evidence, never confidence".
- [Perfetto UI](https://ui.perfetto.dev/): many tracks on one time axis, with zoom from nanoseconds to seconds. The model for a timeline that must hold 2 buyers or 20.
- [Up and Down the Ladder of Abstraction](https://worrydream.com/LadderOfAbstraction/) (Bret Victor): move from one concrete run to the pattern across all runs. The model for going from "buyer A and buyer B" to "9 of 10 bursts".
- [Parable of the Polygons](https://ncase.me/polygons/) (Vi Hart and Nicky Case): a simulation you play before you are told the lesson. The model for "ten buyers, one book".
- [Stencil riso colour library](https://www.stencil.wiki/colors): the riso ink plates behind the brand's magenta and orange, and how they overprint. The model for the tokens' overprint rule.
