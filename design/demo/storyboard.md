# Demo storyboard

Task S4-E-04. Owner: Javeria (lane E). The team reviews it at the Sunday review (29 Nov). S5-E-01 records from it, and Pawan's demo machine (S5-B-04) runs it offline.

Two demos:

1. **The 30-second recording** at the top of the README: scan, the bug, the report, a one-line fix, Fix verified.
2. **The 5-minute live demo** on 6 December: the problem, a live scan, the report, the agent loop, the RaceBench numbers, what's next.

Every number below comes from a real run, with the date and the source. **Nothing is typed in by hand.** If a live number differs from the number here, say the live one.

---

## The one thing to know before recording: the count changes

The burst count at once changes from run to run, because a race depends on timing. On 26 Nov, on this laptop, the same bookshop scan printed **"At once: 2 rows"** in a full scan and **"At once: 9 rows"** in a `--route` scan a few minutes later. Earlier runs printed 15 (spike, 22 Oct) and 20 (Sprint 1 gate, 7 Nov).
<!-- sources: racebench/apps/bookshop/planted/.writeskew/writeskew-findings.json (full scan, 26 Nov);
     the --route scan below (26 Nov); spike/README.md "Results"; PR #121 -->

So:

- **The script never says a number before the screen shows it.** The narration says "one book, and look how many orders", and reads the number off the screen.
- **For the recording, take the run as it comes.** Record two or three takes and keep the clearest one. Do not edit the number, and do not re-run until a big one appears and then call it typical.
- The task text says "14 orders from 1 copy". That is the report fixture's number, not a measurement. It is not used.

**Decision for the team (Rafi, lane C):** at the default `impact_size = 20`, the impact burst made only 2 orders in one of today's runs. That is a weak moment for a demo. Is it fine to say "it changes each run", or should the impact burst run 3 times and show the largest, as long as the report says so?

---

## 1. The 30-second README recording

Terminal: 100 × 28 cells, a large font (20 pt), the brand theme (paper background `#F7F4EE` in light, `#11100E` in dark, ink text, red only for `FAIL`). Browser: the report at 1280 × 800, scaled 2×. Captions are burned in at the bottom, because many people watch without sound. Recorded with a scripted recorder (`vhs` or asciinema) so a take can be re-run (S5-E-01).

| Time | Screen | Caption (burned in) | Exact action |
|---|---|---|---|
| 0:00–0:03 | Terminal, empty prompt in the bookshop app | Your tests send one request at a time. | Type `writeskew scan --route 'POST /checkout'` |
| 0:03–0:12 | The scan runs (speed the wait up to 3×) | writeskew sends 20 at once, in a sandbox. | Real duration was 12.6 s on 26 Nov; keep the first and last 2 s real-time |
| 0:12–0:16 | The `FAIL` block | 1 copy in stock. Look at the orders. | Hold still. Highlight the line "One at a time: 1 row in orders. At once: N rows." |
| 0:16–0:20 | Browser: the report, scrolled to the timeline | Both buyers read stock = 1 before either one saved. | `writeskew report --open`, then one scroll to the timeline; hover buyer B's read to show `app/checkout.py:23` |
| 0:20–0:24 | Editor: `app/checkout.py` line 23 | The fix is one line: lock the row. | Change `db.get(Book, body.book_id)` to `db.get(Book, body.book_id, with_for_update=True)` |
| 0:24–0:30 | Terminal: verify | 0 of 50 bursts broke it. Fix verified. | Type `writeskew verify WS-001`; speed the wait up; hold the final line 2 s |

Exact terminal output of each step, from a real run on a copy of `racebench/apps/bookshop/planted` (26 Nov 2026, this laptop, Docker 29.7):

```text
$ writeskew scan --route 'POST /checkout'
writeskew 0.0.1.dev0   bookshop   FastAPI, SQLAlchemy 2, PostgreSQL
Mapped 6 routes. 4 change data. 1 reads, then writes, the same table.

FAIL WS-001 POST /checkout   limit overrun   Reproduced 2 of 2 bursts
     books.stock = 1, 20 requests at once.
     One at a time: 1 row in orders. At once: 9 rows.
     read   app/checkout.py:23   SELECT books.id AS books_id, books.title AS books_title, …
     write  app/checkout.py:29   UPDATE books SET stock=%(stock)s::INTEGER WHERE books.id = …

0 routes passed. Exit code 1.
```
<!-- source: scratchpad run log of 26 Nov; the scan took 12.63 s wall-clock. SQL lines cut with "…" only. -->

```text
$ writeskew verify WS-001        # after the one-line fix at app/checkout.py:23
PASS WS-001 POST /checkout   Fix verified 0 of 50 bursts
```
<!-- source: the same run, 26 Nov 2026; verify took 17.97 s wall-clock and exited 0. -->

**Checks for the take** (S5-E-01): readable on a phone (the README GIF is shown at about 360 px wide), GIF under 5 MB, the captions never cover the line with the number.

---

## 2. The 5-minute live demo (6 December)

Four speakers, one laptop (Pawan's demo machine), the projector at 1920 × 1080. Each section has a live step and a backup clip. The backup plays the moment its trigger happens. Nobody apologises, the speaker just keeps talking over the clip.

| # | Time | Speaker | On screen | Live step | Backup clip (S5-E-01) | Switch to the backup if |
|---|---|---|---|---|---|---|
| 1 | 0:00–0:45 | Javeria | Landing page, "Tested one at a time" | Drag buyer B into the race window; then show the ten-buyers panel | B1: the same drag, recorded | The page does not load in 5 s |
| 2 | 0:45–1:50 | Tejas | Terminal | `writeskew scan` on the bookshop; while it runs, explain how it picks targets | B2: the scan, recorded | No output after 40 s, or any error |
| 3 | 1:50–2:40 | Javeria | The HTML report | Verdict, the "where" block, the timeline, hover a read | B3: the report walk, recorded | The browser does not open the file |
| 4 | 2:40–3:40 | Rafi | The agent loop | Play the recorded session at 2× (it is a recording either way) | B4 is the main clip | — |
| 5 | 3:40–4:25 | Pawan | One slide: RaceBench | The numbers, and the two bugs we miss | B5: the slide is static | — |
| 6 | 4:25–5:00 | Rafi | One slide: what's next | v0.2 replay; the capacity module; install line | B6: static | — |

**Before the demo** (Pawan, S5-B-04): Docker images pre-built, the bookshop scanned once (this warms the database connections, see `spike/README.md` Finding 5), the landing page and the report open in two browser tabs, every backup clip on disk, Wi-Fi off.

### What each speaker says

About 130 words a minute, with the waits on screen counted. The read-through must stay under 5 minutes (the task check).

**1. The problem: Javeria (45 s)**
> Every test you write sends one request, waits, and sends the next. Real users don't wait. Here are two buyers and one book. If buyer B arrives after A has saved, B is told it's sold out. Now I move B closer. Both read "1 in stock" before either one saves, so both buy. The stock column says 0, which looks right. But there are two orders for one book, and no error anywhere. With ten buyers, it gets worse. Your tests never see this, because they never send two requests at once.

<!-- sources: site/index.html race-window figure and its caption; design/reference/problem-statement.html -->

**2. The scan: Tejas (65 s, about 35 s of it waiting)**
> This is writeskew on a small bookshop app from our benchmark. One command. While it runs: it reads the app's API and database models, runs every route that changes data once, and records every SQL statement with the line that sent it. A route that reads a table and later writes it, with no lock, is a target. It puts the data at its limit, one copy in stock, and sends the same requests one at a time, then all at once. [The `FAIL` block appears.] One copy. One at a time: one order. At once: [read the number]. And it shows the two lines of code.

<!-- sources: README.md "How it works"; racebench/results/2026-11-21-public.md (median scan 35.3 s) -->

**3. The report: Javeria (50 s)**
> The same finding in the report. One file, no internet needed. The verdict breaks the cell, like our logo. Here is where the bug is: line 23 reads the stock, line 29 saves it, and the gap between them is the race window. And this is the timeline: buyer A and buyer B on one time axis. Both read stock equals 1 before either one saved. That overlap is the bug. Every report has a fix, and a failing test to keep it fixed.

<!-- sources: design/report-mock/README.md; src/writeskew/output/report/templates/report.html.j2 -->

**4. The agent loop: Rafi (60 s, recording at 2×)**
> Coding agents test one request at a time too. So writeskew has an MCP server. We gave Claude Code one prompt: "check this app for race conditions and fix what you find". It scanned, found all three planted bugs, read each finding, fixed the code, and ran verify until every finding said Fix verified: zero of fifty bursts. No human edits, in 104 seconds.

<!-- source: docs/agents.md "Recorded agent loop on the RaceBench bookshop" (24 Nov 2026): 0 human interventions,
     104.27 s, all 3 bugs fix_verified (0 of 50 bursts) -->

**5. The numbers: Pawan (45 s)**
> We measure ourselves on RaceBench: three apps, twelve planted bugs, and a clean twin of each app. writeskew found ten of the twelve: 83 percent. On the clean twins it reported nothing: zero false alarms. Every read and write line it pointed to was right. Three repeat runs gave the same findings. A scan took about 35 seconds. The two it missed are a coupon limit and a ledger transfer, and they're our next fixes.

<!-- source: racebench/results/2026-11-21-public.md: recall 83.3 % (10/12), 0 false alarms, attribution 100 % (10/10),
     stability 100 % over 3 runs, median scan 35.3 s; misses: couponshop POST /coupons/redeem, ledger POST /transfers.
     UPDATE before the demo if S5-B-01 (held-out set) has published numbers: say both, public and held-out. -->

**6. What's next: Rafi (35 s)**
> Version 0.1 is out today: pipx install writeskew. Next, 0.2 records the exact order of the race, so the generated test fails the same way every time. After that, a second stack. And a capacity module that tells you how much server you need for N users, measured on your own machine. writeskew. Your tests send one request at a time. We send them together.

<!-- sources: docs/ROADMAP.md v0.2, v0.3, Module 2; PRD "Summary" one line. "out today" only if S5-B-04 has
     published 0.1.0 on PyPI; otherwise say "Version 0.1 is on GitHub today". -->

### Read-through timing

Counted from the script above. The scan wait in section 2 is talked over, so a section takes as long as the longer of the two. Section 4 is spoken over a 60 s recording.

| # | Words | Speaking, at 130 words a minute | Wait on screen, talked over | Section time | Budget |
|---|---|---|---|---|---|
| 1 | 93 | 43 s | 0 s | 43 s | 45 s |
| 2 | 101 | 47 s | 35 s | 47 s | 65 s |
| 3 | 84 | 39 s | 0 s | 39 s | 50 s |
| 4 | 64 | 30 s | 60 s (the recording) | 60 s | 60 s |
| 5 | 75 | 35 s | 0 s | 35 s | 45 s |
| 6 | 65 | 30 s | 0 s | 30 s | 35 s |
| **All** | | | | **254 s (4:14)** | 300 s (5:00) |

That leaves about 45 s for slower speech, the clip switches and one live hiccup. Time a real read-through with a stopwatch at the Sunday review and write the time here.

---

## Backup clips to record (S5-E-01)

| Clip | Content | Length | Format |
|---|---|---|---|
| B1 | Landing page: drag buyer B into the race window, then the ten-buyers panel | 25 s | 1080p MP4, 2× scale |
| B2 | The bookshop scan from the prompt to `Exit code 1` | 40 s | 1080p MP4 from the terminal recorder |
| B3 | The report: verdict, where, timeline, hover a read | 30 s | 1080p MP4, 2× scale |
| B4 | The agent loop session, sped up to fit 60 s | 60 s | 1080p MP4 |
| B5 | RaceBench slide | static | PNG |
| B6 | What's next slide | static | PNG |

## Open questions for the Sunday review

1. **The impact number** (see the top): accept that it changes each run, or show the largest of 3 impact bursts?
2. **Who speaks:** the table gives each member at least one part. Swap parts if you prefer.
3. **Held-out numbers:** if S5-B-01 has measured the held-out set by 6 Dec, Pawan says both sets.
4. **The live verify:** the 5-minute demo shows Fix verified through the agent loop. A live `writeskew verify` takes about 15 to 45 s, so it is only in the README recording.
