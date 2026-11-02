# Design audit: what the brand keeps

Task S0-E-01. Owner: Javeria (lane E). Read with [the design brief](../docs/design/brief.md) and [the brand](brand.md).

## Setup

`make setup` and `make check` pass on my machine (2 November 2026): ruff clean, 77 files formatted, 23 unit tests passed, 90 scrum tasks OK.

## The problem-statement page: keep, change, drop

What I looked at: [`reference/problem-statement.html`](reference/problem-statement.html) (draft 1, 15 October 2026), in Chromium at 1280, 800 and 360 px wide, in light and dark, with both presets of figure 1 and the first burst of figure 2. Text sizes and contrast ratios below are measured on that render, not estimated.

### Keep

| What | Why |
|---|---|
| **Atkinson Hyperlegible Next and Mono** | Already the brand's family. The slashed zero and the distinct 1, l and I matter in timings, SQL and file paths ("0 ms", "stock 1"). |
| **The headline as two short balanced lines**, "Tested one at a time. / Used all at once.", with `text-wrap: balance` | The claim first, in plain words, before any figure. The token specimen's hero uses the same pattern. |
| **Figure 1's four lanes: Buyer A, Buyer B, Stock, Orders** | The Stock lane ends at 0 and looks correct, while the Orders lane shows "order 2". That is exactly WS-001's "the stock column hides the bug". The report timeline should keep an outcome lane under the buyer lanes. |
| **The race window as a hatched band across every lane**, bordered, with its definition written above it ("both have read, neither has written") | It is never colour alone (brief, principle 2), and the gloss is inside the picture, not in a footnote (principle 3). The tokens already have `--race-hatch` for it. |
| **The slider "When does buyer B arrive?"** with the race-window zone drawn over its track, and the presets **"One at a time, like a test"** and **"Almost together, like real users"** | One control, and the picture answers at once. The presets tell both stories in one click each, and say why tests miss the bug. |
| **The live verdict under each figure** (`role="status"`, `aria-live`, `aria-valuetext` on the slider) | Screen-reader users get the same story. The words "Oversold." and "Correct." carry the state, not the red. |
| **Figure 2's two panels**, "One at a time: 1 order" over "All at once: 6 orders", with "Send the 10 requests again" and a seed that opens on a typical 6 | Serial equivalence as a picture: the core idea of the product, explained without a word of theory. It matches [`docs/problem-statement.md`](../docs/problem-statement.md). |
| **Three outcomes told apart by fill and line**: the first order neutral, extra orders in the failure colour, "sold out" as a dashed outline | It still reads in greyscale and for colour-blind readers. |
| **A vertical time axis on phones** | The long side of a phone is vertical, so time runs top to bottom and the bars keep their length. |
| **The evidence ledger**: every number sits next to its source | Evidence, never confidence (principle 4). The landing page needs exactly this. |
| **44 px buttons, print styles, and the `:root:not([data-theme="light"])` dark-mode pattern** | Touch targets, a page that prints, and the same theming pattern as `tokens.css`. |

### Change

| What | To | Why |
|---|---|---|
| Buyer A blue `#2360C4`, buyer B `#B05A0C`, failure `#C0302A`, on cool greys | The brand plates and warm paper from `tokens.css` | Blue is outside the brand. `#C0302A` red and `#B05A0C` orange are hard to tell apart for red-green colour-blind readers; the brand crimson leans to rose for that reason. |
| Coloured text: the buyer labels, "Race window: …", "second write hides the first", "extra order", "Oversold.", the "What a crowd causes" column | Ink text next to a coloured mark, bar or swatch | Its own palette mostly passes (buyer B on the code background is the one failure, 4.26:1). With the brand inks, every one of these labels would fail: brand colours are not for normal text (`brand.md`). |
| Links and the focus ring in buyer A's colour | Links in ink with an underline; focus with `--focus-ring` | A colour that means "buyer A" in the figure must not also mean "link". |
| SVG labels that scale with the drawing: smallest label **9.8 px** at 800 px wide (figure drawn at 722 of 960 units), **11.0 px** and **9.9 px** in the phone versions of figures 1 and 2 | Labels that stay at 13 px or more (`--text-xs`) at every width: set them in HTML over the drawing, or divide the font size by the drawing's scale | Below 13 px the axis and the "reads 1" labels stop being readable, and they are the evidence. |
| Figure 2 draws both panels on one 0 to 440 ms axis | Give the burst panel its own scale, or break the serial panel's axis | The whole burst sits in the first 60 ms, about 14 % of the width. On a phone the six extra orders share about 20 px. The panel that holds the bug gets the least room. |
| The window ends at the **write** | End it at the **commit** ("saved"), as the report does | The ORM flushes the UPDATE at commit ([`tests/fixtures/README.md`](../tests/fixtures/README.md)), and the race window in the report runs from the read to the commit. The site and the report should tell the same story. |
| Phone layout of figure 1: buyer B's "reads 1" sits on the race window's top border and is struck through by it; the order boxes touch the right edge; "−60 ms" and "same moment" under the slider nearly touch | Labels placed to avoid lines and each other, with a 16 px gutter | Measured at 360 px wide (see the render). |
| At 360 px wide, three tables (`min-width: 640px`) and two code blocks scroll sideways inside a 328 px column | Tables become stacked rows (one card per bug), and the code wraps or shows a shorter excerpt | A hidden sideways scroll hides the right half of "What a crowd causes", which is the point of the table. |
| "Buyer 1 … Buyer 10" in figure 2, "Buyer A / B" in figure 1 | Letters everywhere: Buyer A, B, C … J | The report labels buyers by letter (`timeline[].request` → "Buyer A"). One naming across the site and the report. |
| Weight 600 for labels and `<strong>`; body 18 px / 1.62 | 700 for emphasis (the tokens have 400, 500, 700 and 800). Keep 18 px for the landing page's long prose, as a `--text-prose` step if S3-E-01 needs it | 600 is not one of the token weights, so the report would not embed it. 18 px suits long reading; the report's 16 px base is for dense data. |
| Panel radius 10 px, button radius 8 px | `--radius-3` (12 px) for panels, `--radius-2` (8 px) for buttons | One radius rule, from the mark's cell. |
| Draft 1 wording and numbers; the example handler with `if book.stock < 1` | The wording of [`docs/problem-statement.md`](../docs/problem-statement.md) (draft 2), and the bookshop's real `app/checkout.py` lines 23 and 37 | The reference README says draft 2 is the source of truth. Real line numbers tie the page to the report. |

### Drop

| What | Why |
|---|---|
| "The product name is not chosen yet." | It is writeskew now. |
| The Google Fonts `<link>` | The site self-hosts the `woff2` files and the report embeds a subset: no third-party request, and both work offline. |
| The dashed connectors from each read down to the Stock lane | With the time grid and the hatched band already lining up the times, they add a third set of lines to a busy figure. Highlight the stock value on hover or focus instead. |
| Inset box shadows on the pressed preset and on the verdict box | The tokens use rules, not shadows. A `--border-rule` line does the same job. |
| "What happens to spec v0.3" | Internal history of the plan. It does not belong on a public landing page. |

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
