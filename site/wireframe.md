# writeskew.dev: wireframe and copy

Task S2-E-04. Owner: Javeria (lane E). Product sign-off: Rafi. S3-E-01 builds the page from this file.

- **Order: proof first.** The visitor sees what the tool prints before anything else, then why the bug happens, then how to trust it and run it.
- **Every claim has a source** in an HTML comment right after it (view the raw file). A source is a PRD section, a measurement in this repo, or a cited paper. If a number has no source, it is not on the page.
- **Before release**, lines marked *(until 6 Dec)* are shown and lines marked *(from 6 Dec)* are hidden. S5-E-02 swaps them when 0.1.0 is on PyPI.
- **The low-fidelity wireframe** is [`wireframe.html`](wireframe.html). Open it from disk and narrow the window to see the phone layout. Screenshots are in [`wireframe/`](wireframe/).

<!-- Writing rules: src/writeskew/output/explain/README.md (short sentences, active voice, approved terms).
     Design rules: docs/design/brief.md. Brand name always lower case: design/brand.md#the-name. -->

---

## 1. Hero

**Eyebrow:** Open source · FastAPI, SQLAlchemy and PostgreSQL
<!-- source: README.md "For v0.1" (stack); docs/adr/0001-license-apache-2.md (open source, Apache-2.0) -->

**Headline (h1):** Your tests send one request at a time. writeskew sends them together and shows what breaks.
<!-- source: docs/PRD.md "Summary", the one line -->

**Lead:** Some bugs only appear when two requests arrive at the same moment: the last book is sold twice, a coupon is used twice, or a retry charges a card twice. writeskew finds them for you. It proves each one against your real database, shows you the lines of code, and writes a test that fails until you fix it.
<!-- source: docs/PRD.md "Summary" and "Problem" (the examples); README.md first paragraph (prove, point, test).
     "finds them for you" = PRD goal 1, zero hand-written tests or scenarios. -->

**Buttons:** `Install` (scrolls to section 5) · `View on GitHub` (github.com/writeskew/writeskew)

**Status line** *(until 6 Dec)*: Pre-alpha. Version 0.1 is planned for 6 December 2026.
<!-- source: README.md status note; docs/adr/0005-rebaseline-5-sprints.md (demo date) -->

**Terminal (real output):**

```text
$ writeskew scan racebench/apps/bookshop/planted --bursts 10
writeskew 0.0.1.dev0   planted   FastAPI, SQLAlchemy 2, PostgreSQL
Mapped 3 routes. 1 changes data. 1 reads, then writes, the same table.

FAIL WS-001 POST /checkout   limit overrun   Reproduced 10 of 10 bursts
     20 requests at once.
     One at a time: 12 rows in orders. At once: 20 rows.
     read   app/checkout.py:23   SELECT books.id AS books_id, … FROM books WHERE books.id = …
     write  app/checkout.py:37   UPDATE books SET stock=%(stock)s::INTEGER WHERE books.id = …

0 routes passed. Exit code 1.
```
<!-- source: PR #121 (S1-D-02), the Sprint 1 gate, run on 7 Nov 2026 with Docker Desktop on an Apple M5 Pro.
     The header and the FAIL block are from the default run; "10 of 10" is from the same scan with --bursts 10,
     which printed "the rest as above". The two SQL lines are cut with "…" to fit; nothing else is changed.
     REPLACE in S3-E-01 with the latest real scan (ask Rafi): the tool's headline now reads
     "1 copy in stock, 20 buyers at once." and that is clearer for a visitor than "12 rows". -->

**Caption under the terminal:** A real scan of the bookshop app in our benchmark, which has one race planted in it. Long SQL lines are cut.
<!-- source: racebench/ (planted and clean twins); PR #121 -->

---

## 2. The problem

**Section title (h2):** Tested one at a time. Used all at once.
<!-- source: design/reference/problem-statement.html, the page title -->

**Body:** A test sends one request, waits for the reply, then sends the next. Real users don't wait their turn. When two requests read the same row before either one saves, both act on the old value. Every test passes, and the bad data reaches production.
<!-- source: docs/PRD.md "Problem"; problem-statement "Why every test misses it" -->

**Figure: the race window (interactive).** One book is in stock. Buyer A and buyer B run the same checkout. Drag buyer B: from "one at a time, like a test" to "almost together, like real users". When both read before either one saves, both see 1 and both buy.

- Control: one slider, buyer B's arrival, with the race window marked on its track.
- Result line, outside the window: *"Buyer B arrives after A has saved. B sees 0 and is told the book is sold out. 1 order."*
- Result line, inside the window: *"Buyer B arrives inside the race window. Both read 1 before either one saved. The stock column ends at 0, which looks right, but there are 2 orders for 1 book."*
- **Caption (keep it):** The times are a simple model, not measurements of a real app.
<!-- source: problem-statement.html figure 1 and its caption. Design fixes from design/audit.md: buyers are
     lettered A, B; the window ends at the save; labels never cross the window border at 360 px. -->

**The code (h3):** This is the simplest way to write the handler, which is why it is so common.

<!-- Python, fenced as text so ruff's Markdown formatter keeps the comments aligned as on the page. -->
```text
@app.post("/checkout")
def checkout(book_id: int, db: Session):
    book = db.get(Book, book_id)        # 1. read
    if book.stock < 1:                  # 2. check
        raise HTTPException(409, "Sold out")
    book.stock = book.stock - 1         # 3. write
    db.add(Order(book_id=book_id))
    db.commit()                         #    save
```
<!-- source: problem-statement.html "What happens inside the race window" -->

**Under the code:** The fix is often one line. The hard part is knowing which line needs it.
<!-- source: problem-statement.html, same section -->

**It is common, and it has been measured (h3).** Four facts, each with its source on the page:

1. In 67 open-source Ruby on Rails apps, checks in code were 13.6 times more common than database transactions.
   <!-- source: PRD "Problem"; Bailis et al., Feral Concurrency Control, SIGMOD 2015 (PRD reference 1) -->
2. In a test with many requests at once, a uniqueness check in code still let about 700 duplicates through.
   <!-- source: same paper, via PRD "Problem" -->
3. A study of 12 popular self-hosted shop platforms found 22 bugs of this kind. Those platforms run over 60% of the top 1 million online shops.
   <!-- source: PRD "Problem"; Warszawski and Bailis, ACIDRain, SIGMOD 2017 (PRD reference 2) -->
4. In our own first test, one burst of 20 requests made 15 orders for 1 copy in stock. The stock column still said 0, so only the order count showed the bug.
   <!-- source: spike/README.md "Results (22 Oct 2026)": worst burst seen, 15 orders from 1 copy;
        "Findings" 3: the stock column hides the bug. -->

---

## 3. How it works

**Section title (h2):** Six steps. No test to write first.
<!-- source: README.md "How it works" (6 steps); PRD principle 2, zero scenarios -->

1. **Map the app.** Read the API schema and the database models. Run each route that changes data once, and record every SQL statement with the line of code that sent it.
2. **Pick targets.** A route that reads a table and later writes the same table, with no row lock, no check inside the save and no unique rule.
3. **Put the data at its limit.** Stock 1, a coupon unused, a balance equal to one withdrawal.
4. **One at a time, then all at once.** Send the same requests one after another. Reset the database. Send them again in one burst, released within a fraction of a millisecond.
5. **Compare.** A correct app gives a result that some one-at-a-time order could also give. Any other result is a bug, and the difference explains it.
6. **Prove, point, keep.** Repeat the burst and count how often it breaks. Show the read and the write lines. Write a pytest test that fails now and passes after your fix.
<!-- source: README.md "How it works", reworded to the approved terms (explain/README.md). Step 4, "a fraction of
     a millisecond": spike/README.md "How the burst works", release spread about 100-300 µs. Step 5: PRD
     "Bug classes and evidence" and glossary "serial equivalence" (the word stays off the page). -->

**Below the steps: evidence, never confidence.** Every finding carries one of three words:

| Word | Meaning | Fails the build |
|---|---|---|
| Reproduced | The data broke in at least 2 bursts | Yes |
| Suspected | The SQL looks risky, but no burst broke the data | No |
| Fix verified | After your change, 50 bursts ran and none broke the data | No |
<!-- source: PRD "Bug classes and evidence", the evidence levels table; the stamps from the report design
     (design/report-mock/, S2-E-01). Show the three stamps here, same shapes as the report. -->

**One line under it:** On the app with the race planted, writeskew reproduced it in 10 of 10 bursts. On its clean twin, which takes a row lock, it found nothing.
<!-- source: PR #121 Sprint 1 gate, 7 Nov 2026: planted "Reproduced 10 of 10 bursts" with --bursts 10;
     clean "0 routes passed. Exit code 0" with 0 findings. Clean twin = one line differs, SELECT ... FOR UPDATE
     (spike/README.md). -->

---

## 4. Safety

**Section title (h2):** It only runs in a sandbox on your machine.
<!-- source: PRD principle 3 "Safe by default"; PRD "Safety" -->

**Lead:** writeskew changes data on purpose, so it starts your app in a sandbox it controls, and it refuses everything else.
<!-- source: PRD "Safety", first line -->

- **Its own network.** The app runs with Docker Compose on an internal network: no host ports, no privileged mode, no access to the Docker socket.
- **Your database only.** It refuses any database outside the sandbox. No flag turns this off.
- **Nothing goes out.** Outbound traffic is blocked, and `writeskew doctor` proves it by trying to reach the internet from inside.
- **Fake data.** Seed data is generated. writeskew never needs a copy of production.
- **No AI needed.** Finding and proving a bug is plain code. No LLM, no account, no telemetry.
<!-- source: PRD "Safety" bullets 1-4 and principle 4 "Deterministic core", principle 6 "Local and private";
     README.md sandbox paragraph ("No LLM is needed, and nothing leaves your machine").
     doctor exists: PR #122 (S1-B-05), merged. -->

---

## 5. Install

**Section title (h2):** Install

*(until 6 Dec)* **Body:** Version 0.1 is not on PyPI yet. You can run it from source today on our benchmark app. You need Docker and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/writeskew/writeskew
cd writeskew && make setup
uv run writeskew scan racebench/apps/bookshop/planted
```
<!-- source: PR #121 Sprint 1 gate (this exact scan command); Makefile "setup" target; README.md status.
     Check in S3-E-01 that these three lines still work on a clean machine before publishing.
     The repository is private today: this block only works once it is public. -->


*(from 6 Dec)* **Body:** You need Python 3.11 or newer and Docker. Then:

```bash
pipx install writeskew        # or: uv tool install writeskew
writeskew scan .
```
<!-- source: PRD "Developer experience" (install and scan commands); PRD "Non-functional requirements"
     (Python 3.11+, Docker the only system dependency). Not measured yet: install time. Do not add
     "in 2 minutes" until we have timed it (PRD targets are proposals). -->

**Small print:** Version 0.1 supports FastAPI, SQLAlchemy 2 (sync and async) and PostgreSQL 14 or newer.
<!-- source: README.md "For v0.1" -->

---

## 6. For AI coding agents

**Section title (h2):** Let your coding agent check its own handlers.

**Body:** Coding agents test one request at a time too. writeskew gives them an MCP server, so an agent can scan the routes it changed, read a finding, fix the code and check the fix, without you in the loop.
<!-- source: PRD "Problem" (agents check one request at a time); PRD FR-26 (MCP server); PRD "Success metrics",
     agent loop (a goal, not a result: say "can", never "does" until it is measured on RaceBench). -->

| Tool | What the agent gets |
|---|---|
| `writeskew_scan` | Findings, with their evidence and a one-line summary |
| `writeskew_get_finding` | The timeline, the read and write lines, the difference and a fix |
| `writeskew_verify` | Fix verified, or still Reproduced with the new count |
<!-- source: PRD "Developer experience", MCP tools table (writeskew_list_findings left out to keep it short) -->

*(until 6 Dec)* **Badge on the section:** Planned for 0.1.
<!-- source: scrum task S4-D-01 (MCP server), not built yet -->

---

## 7. FAQ

**Does it need an AI model or an account?**
No. Finding and proving bugs is plain code that runs on your machine.
<!-- source: PRD principle 4, goal 6; README.md -->

**Will it touch my production database?**
No. It starts your app in its own sandbox and refuses any database outside it.
<!-- source: PRD "Safety" -->

**Is it a load tester?**
No. A burst is about 20 requests, not thousands. It checks whether the result is correct, not how fast the server is.
<!-- source: PRD principle 5 ("A burst is about 20 requests, not a load test"); PRD "Not in version 0.1" -->

**Which bugs does it find?**
Four kinds: more is taken than there is (overselling), one thing is created twice, one save erases another, and a retried request that runs twice. One check finds all four: the result of the burst must match the result of one at a time.
<!-- source: PRD "Bug classes and evidence"; plain names from src/writeskew/output/explain/README.md -->

**Can it miss a bug?**
Yes. A race depends on timing, so writeskew repeats each burst and reports how often it broke, for example "10 of 10". It only says Reproduced when the data really broke.
<!-- source: PRD "Bug classes and evidence" (evidence levels); PRD "Developer experience" note on timing;
     spike/README.md Findings 1 (bigger bursts find the race less often on 2 vCPUs) -->

**Why does the generated test sometimes pass on broken code?**
The test repeats the burst, but timing can still miss. Version 0.2 plans a replay that fails the same way every time.
<!-- source: PRD "Developer experience" (generated test note); docs/ROADMAP.md v0.2 -->

**How is it different from tools that send requests at the same moment?**
Those tools need you to pick the route and decide what "correct" means. writeskew picks the routes itself, and "correct" is what the same requests do one at a time.
<!-- source: PRD "Competitive landscape" (the "who picks / who decides" columns) -->

**Why the name?**
Write skew is the name of a database bug: two saves that each look fine on their own break a rule together.
<!-- source: PRD glossary "Write skew" -->

**What does it cost?**
Nothing. It is open source under the Apache-2.0 license.
<!-- source: docs/adr/0001-license-apache-2.md; LICENSE -->

---

## 8. Footer

- writeskew lockup (`design/brand/lockup.svg`, dark variant on dark)
- Links: GitHub · Docs *(from Sprint 4)* · Report a security problem privately (`SECURITY.md`) · Apache-2.0 license
- Line: Found a race in someone else's project? Please report it privately to the maintainers first.
<!-- source: SECURITY.md and AGENTS.md "Never" (no public race bugs in others' projects); docs site is S4-E-01 -->

---

## Layout notes for S3-E-01

| Section | Desktop (≥ 960 px) | Phone (360 px) |
|---|---|---|
| Hero | Headline and lead on the left, terminal on the right | Headline, lead, buttons, then the terminal full width; the terminal scrolls sideways inside itself, the page never does |
| Problem | Copy left, figure right; code and the four facts in two columns below | One column; the race-window figure turns vertical, as in the problem statement |
| How it works | Six numbered steps in a 3 × 2 grid; the evidence table under them | One column |
| Safety | Lead on the left, five rows on the right | One column |
| Install | One code block, with a copy button | Same; the code block scrolls sideways inside itself |
| AI agents | Copy left, tool table right | One column |
| FAQ | Questions as `<details>`, two columns | One column |

- One `<h1>` (the headline), one `<h2>` per section, landmarks for header, main and footer.
- The page shares `design/tokens.css` with the report. No webfont request: the fonts are self-hosted, as in the audit.
- The race-window figure is the only interactive part. Everything reads without JavaScript.
<!-- source: S3-E-01 task (light/dark, 360-1440 px, landmarks, no external requests); design/audit.md
     (self-host fonts; vertical figure on phones; labels must not cross the window border) -->

## Left out on purpose

| Claim | Why it is not on the page |
|---|---|
| "14 orders from 1 copy" (the README and the report fixture) | It is the fixture's number. The measured worst burst is 15 (spike) and the latest real scan says "12 rows → 20 rows". Use only measured numbers. |
| "First scan in under 2 minutes", "installs in 5 minutes" | PRD targets, not measured yet |
| "Finds 80% of planted bugs", "0 false alarms" on RaceBench | PRD targets for the demo; only the bookshop twin pair is measured so far |
| GitHub stars or install counts | Launch goals, not facts |
| Names of real projects with bugs | Only after the maintainer has fixed it and agreed (SECURITY.md) |

## Needs before S3-E-01

1. **Rafi:** the latest real terminal output from a scan of the bookshop, with the current headline ("1 copy in stock, 20 buyers at once."), to replace the hero terminal.
2. **Rafi:** approve this copy (acceptance criterion).
3. **Check by a person:** read the hero aloud to someone who doesn't code, and note whether they can say what the tool does.
