# Report mock: the design of the HTML report, with real data

Tasks S1-E-02 (structure), S2-E-01 (visual design) and S2-E-02 (the timeline). Owner: Javeria (lane E). Built on [`tests/fixtures/scan_report_bookshop.json`](../../tests/fixtures/scan_report_bookshop.json), with the field rules from the [design audit](../audit.md#what-the-report-should-not-show).

Open [`index.html`](index.html) from disk. It is one file. It makes no network request, and it works offline and inside a CI artifact.

## Information architecture

The report answers five questions in this order: **Did it fail? What broke? Where is it in the code? How sure are we? What do I do now?** The answer to "where" sits next to the headline, so a developer finds the bug's file and line without scrolling.

```
1. Summary bar        writeskew · app · stack · started · duration
                      verdict: "1 race reproduced. writeskew exits with 1: the build fails."
                      the funnel: 3 routes → 1 changes data → 1 target → 1 finding
2. Findings list      one row per finding: id · route · class · evidence · file:line
3. One finding        (the "case file", repeated per finding)
   3.1 Head           WS-001 · POST /checkout · Oversell (limit_overrun)
   3.2 Headline       "1 copy in stock, 20 buyers at once. / One at a time: 1 order. / At once: 14 orders."
   3.3 Where          app/checkout.py, in checkout(): line 23 reads, line 37 saves,
                      the race window hatched between them, with the SQL of each line
   3.4 What changed   the difference table: what we counted · one at a time · at once · change
                      a tally of the orders, one cell each, the extra ones broken
                      "Everything we measured" (closed): all five metrics, as recorded
   3.5 Evidence rail  Reproduced stamp · 9 of 10 bursts as ten cells · smallest burst: 2
                      the setup: books id 7 set to stock 1, and why · 20 different users
   3.6 Timeline       buyers on one time axis, the overlap hatched; full width (see below)
   3.7 Why            the explanation (FR-21)
   3.8 How to fix     two usual fixes, aimed at line 23 and line 37
   3.9 The test       generated pytest path and the command to run it
4. Passed routes      the list, or why it is empty
5. Nondeterministic   the list, or why it is empty
6. Footer             tool and contract version, "no network requests"
```

On a wide screen (≥ 960 px) the evidence rail (3.5) sits to the right of 3.2 to 3.4 and stays in view while you read them. The timeline then takes the full width. On narrower screens it follows 3.4, so the order is still headline, then where, then what changed, then how sure.

### Why this order

- **Where comes before the evidence.** The brief's 10-second test asks "where is the bug". The headline says what broke, and the code location is right under it. The evidence (9 of 10) says how sure we are, and sits next to the claim it supports.
- **The where block is a gutter, not a stack trace.** Line 23 and line 37 are drawn as two rows of a file, and the space between them is hatched in the failure colour and labelled "race window". The bug is the distance between those two lines, so the picture shows that distance.
- **Evidence is counted, not scored.** Ten cells, cut like the brand mark's cell: the 9 bursts that broke the data have the wedge through their top edge, and the one that held is intact. The words "9 of 10 bursts" are always next to the cells, so the picture never carries the meaning alone. The cells are a tally sorted by outcome: the fixture records how many bursts broke, not which ones.

## Where every field comes from

Every value on the page that comes from the fixture carries a `data-src` attribute with its path. [`check.py`](check.py) reads the page, looks up each path in the fixture and fails if the text on the page differs. It also fails if the pasted tokens differ from [`design/tokens.css`](../tokens.css), or if the file points at anything outside itself.

```bash
uv run python design/report-mock/check.py
```

| On the page | Fixture field | Shown as |
|---|---|---|
| App, stack | `app.name`, `app.stack` | As is |
| Started | `started_at` | `22 Oct 2026, 10:28 UTC` |
| Duration | `duration_s` | `41.7 s` |
| Tool and contract | `tool_version`, `contract_version` | As is, in the slug and footer |
| The funnel | `routes_total`, `routes_changing_data`, `targets`, `len(findings)` | Four counts |
| Read-only routes | `routes_total − routes_changing_data` | "2 routes only read data" |
| Exit status | `ScanReport.exit_code` (1 when a finding is Reproduced) | "exits with 1" |
| Finding id, route | `id`, `route` | As is |
| Class | `bug_class` | "Oversell", with `limit_overrun` as a small code label |
| Evidence | `level`, `rate.violations`, `rate.bursts` | Reproduced stamp, "9 of 10 bursts", ten cells |
| Burst size, identity | `n`, `identity` | "20 requests at once", "20 different users" |
| Smallest burst | `smallest_n` | "breaks with as few as 2" (hidden when null) |
| Headline | `headline` | Split at its sentences; "14 orders" underlined with the race hatch |
| Where | `read_site`, `write_site`, `read_sql`, `write_sql` | File, function, two line numbers; `file:line` with a copy button; the SQL as is, folded by default |
| Setup | `boundary[0].table`, `.where`, `.set`, `.reason` | One sentence and the reason |
| What changed | `differences[]` | Plain names (the rule below); money from paise to rupees; the change is `burst − serial` |
| The order tally | `differences[0]` | One cell per order; `serial` whole, `burst − serial` broken |
| Everything we measured | `serial.metrics`, `worst_burst.metrics` | Raw keys and values, closed by default |
| Timeline | `timeline[]`, `n` | Made by `timeline.py` from these fields; see "The timeline" |
| Why | `explanation` | As is |
| The test | `test_path` | In the command `uv run pytest <path>` |
| Passed, nondeterministic | `passed`, `nondeterministic` | Count, and a sentence when empty |

The stamps are drawn on the mark's cell: Reproduced has the wedge through its top edge, Suspected is a dashed cell with a dot, and Fix verified is a whole cell with a tick. The word is always beside the shape. A scan that fails also breaks the verdict cell at the top of the page; a scan with exit 0 keeps it whole and has no wedge.

The "How to fix" text is copy, not data: it is the limit-overrun fix from task S1-E-03, aimed at the two lines in `read_site` and `write_site`. Its first SQL example is the fixture's `read_sql` with `FOR UPDATE` added.

### Fields left out, and why

From the [audit](../audit.md#what-the-report-should-not-show): `orders.qty.sum` is left out of the comparison because it equals `orders.count` here (it would read as a repeated row), and `books.stock.sum` and `response.codes` are left out because they did not change. All three are still listed under "Everything we measured". `response.codes` is shown as the set it is, with a note, because a set of codes cannot show that 13 more buyers got 201 Created. `timeline[].call_site` is not repeated per event: the where block shows both lines once.

## Plain words for metric names

The difference table never shows a raw metric name. The names come from `NormalizedState`, so the rule is a pattern per name. The template applies the first row that matches:

| Metric | Plain words | Example |
|---|---|---|
| `<table>.count` | "{table} created" | `orders.count` → Orders created |
| `<table>.<column>_paise.sum` | "money in {table}", shown in rupees | `orders.total_paise.sum` → Money in orders |
| `<table>.<column>.sum` | "total {column} in {table}" | `books.stock.sum` → Total stock in books |
| `<table>.<column>.dupes` | "duplicate {column} values in {table}" | `users.email.dupes` → Duplicate email values in users |
| `response.codes` | "response codes returned" | |
| `stub.<name>.calls` | "calls to {name}" | `stub.payment.calls` → Calls to payment |
| anything else | the raw name, in monospace | Never guess a meaning |

Underscores become spaces, and the first letter is upper case. A `.sum` row is left out of the table when both of its values equal the `.count` row of the same table, because it would read as the same row twice (it stays under "Everything we measured"). The change is always `+` or `−` with the same unit as the row.

## The timeline

[`timeline.py`](timeline.py) makes the figure from `Finding.timeline`, so no position is typed by hand. `check.py` fails if the page differs from what it makes. The events are **one ordered list, in time order**: a screen reader reads them in that order, and CSS places the same list on lanes (wide screens and paper) or as rows (phones).

| In the picture | From | Rule |
|---|---|---|
| Lane name and ink | `request` | The lowest request is Buyer A, then B, C. Inks repeat A, B, A tint, B tint |
| A buyer's bar: their race window | `t_ms` of `read` and `commit` | From the read to the save. Without a commit, it ends at the last write |
| The hatched band: where the bug happens | every buyer's window | The time when at least two windows are open at once |
| Marks | `action` | Read is a dot, write a square, save a tick that ends the bar, response a ring. Shape, not only colour |
| Label | `detail` | As is. `commit` is always shown as "saved", the approved word |
| Code line | `call_site` | Only on hover, focus or tap, on events that have one. Escape hides it |
| Caption | The number of lanes. Not `n`: that is the size of the detection bursts, and the timeline is from the impact burst | "Showing 2 buyers from the burst" |
| Axis | the last `t_ms` | About four round values from 0, so it fits microseconds and hundreds of milliseconds |

A label takes a free slot above or below its bar. If neither is free it is not drawn on the lane, and the words stay in the list for screen readers and on the phone layout. Times to scale need width, so the phone layout lists the same events in order and is not to scale. The timeline has no animation, so there is nothing to turn off for `prefers-reduced-motion`.

There is no Stock or Orders row: `Finding` has no database state per step, and reading it out of `detail` would tie the picture to one bug class. Each lane's own words carry it ("adds order 2").

`shots/timeline-5-buyers-*.png` use **invented times**, to test the layout with five buyers. They are not a result.

## Accessibility (S4-E-03)

Audited on 26 Nov 2026 with axe-core 4.13 (WCAG 2.1 A and AA, plus best practice), a keyboard-only walk, and reflow at 320, 360 and 640 px (640 px is 1280 px at 200% zoom). It covered the six real RaceBench scans, a combined report with 10 findings and a long-names stress report. All pass. Rules that keep it that way, each with a test in `tests/output/test_template.py`:

- **No `aria-label` on a plain `div` or `span`.** Screen readers ignore it. Use visually hidden text instead (the gutter says "Line 23").
- **Region names are unique.** Each section of a finding is labelled by the finding id and its title ("WS-002 Where the bug is"), so ten findings make ten different regions.
- **`ev` belongs to the timeline.** On wide screens and on paper the timeline places every `.ev` absolutely, so no other element may use that class.
- **Long routes, paths and names wrap**, so the page never scrolls sideways.
- **A clean scan says "0 races found"** and lists what was checked, instead of an empty table.

## Printing

The report prints on A4 in one column: the summary on the first page, then each finding from the top of a new page. It always prints as light ink on white, also when the screen is dark, and it still works with "print backgrounds" off: the verdict cell becomes an outline, and the drawn marks (burst cells, order tally, race hatch) are kept with `print-color-adjust: exact`. Buttons are hidden and every fold opens, so the SQL and "Everything we measured" are on paper. Tables, code blocks and cards do not break across a page.

## Fonts

Atkinson Hyperlegible Next (400, 700, 800) and Mono (400, 700) are embedded as base64 woff2: printable ASCII and the few symbols the report uses, about 34 KB in all. [`fonts.py`](fonts.py) cuts the subset and writes it between the `fonts` markers in `index.html`. The font files are build inputs and are not committed. `→` and `⋮` are not in either font, so they come from the system font.

## Checked

Rendered with Playwright's Chromium at 360, 768 and 1280 px wide, light and dark, with no horizontal scroll at any width. Screenshots are in [`shots/`](shots/). Only `index.html` itself was requested, and the fonts load with the network off. Printed to A4 from the light and the dark theme with backgrounds off: 5 pages, nothing cut, the SQL open. The sheet is [`shots/print-a4.png`](shots/print-a4.png).

## The shipped template

[`report.html.j2`](../../src/writeskew/output/report/templates/report.html.j2) is this page as a Jinja2 template. Its only input is `report`, a `ScanReport`, and every rule is a loop or a condition. **Change the mock first**, then copy the `<style>` and `<script>` blocks into the template: `tests/output/test_template.py` fails if they differ, if the reader sees different words, or if the template's timeline differs from what `timeline.py` makes.
