// The 6 December demo deck (task S5-E-04). It frames the 5-minute live demo in
// design/demo/storyboard.md: the problem, the idea, the live part, the numbers, what's next.
// Every number comes from a file in this repository; the source is in each slide's notes.
// Build: node design/deck/build.cjs design/demo/slides/deck.cjs (see design/deck/README.md).

const scan = `$ writeskew scan --route 'POST /checkout'
writeskew 0.0.1.dev0   bookshop   FastAPI, SQLAlchemy 2, PostgreSQL
Mapped 6 routes. 4 change data. 1 reads, then writes, the same table.

FAIL WS-001 POST /checkout   limit overrun   Reproduced 2 of 2 bursts
     books.stock = 1, 20 requests at once.
     One at a time: 1 row in orders. At once: 9 rows.
     read   app/checkout.py:23   SELECT books.id AS books_id, …
     write  app/checkout.py:29   UPDATE books SET stock=%(stock)s …

0 routes passed. Exit code 1.`;

const agent = `> check this app for race conditions and fix what you find

-> writeskew_scan          3 findings: limit overrun, duplicate
                           creation, lost update
-> writeskew_get_finding   timeline, read and write lines, fix
   (edits the code)
-> writeskew_verify        Fix verified 0 of 50 bursts, all 3

Human interventions: 0      Wall-clock: 104.27 s`;

module.exports = {
  name: "writeskew-demo",
  title: "writeskew: the 6 December demo",
  footer: "writeskew · github.com/writeskew/writeskew · 6 December 2026",
  slides: [
    {
      layout: "title",
      who: "Javeria, Tejas, Rafi, Pawan",
      kicker: "Live demo · Sunday 6 December 2026",
      title: "Your tests send one request at a time. We send them together.",
      lead: "writeskew finds the bugs that only appear when requests arrive at the same moment, proves each one against the real database, and writes a failing test.",
      team: [
        ["Javeria", "The problem, the report", "Lane E"],
        ["Tejas", "The scan", "Lane A"],
        ["Rafi", "The agent loop, what's next", "Lanes C and D"],
        ["Pawan", "The numbers", "Lane B"],
      ],
      notes: "On screen while people sit down. Javeria starts on the next slide.",
    },
    {
      who: "Javeria",
      section: "The problem",
      title: "Two buyers, one book, and no error anywhere",
      stats: [
        ["1", "copy in stock"],
        ["2", "buyers read stock = 1 before either one saves"],
        ["0", "errors: the stock says 0, and there are two orders", "failure"],
      ],
      points: [
        "Every test sends one request, waits, then sends the next. Real users don't wait.",
        "Live: drag buyer B into the race window on the landing page, then the ten-buyers panel.",
      ],
      notes: "Backup B1 if the page does not load in 5 s. Script: storyboard section 2, part 1 (45 s).",
    },
    {
      who: "Tejas",
      section: "The idea",
      title: "One command. No test to write first.",
      columns: [
        { head: "Find", items: ["Map the routes, the models and every SQL statement with its line", "A route that reads a table, then writes it, with no lock, is a target"] },
        { head: "Prove", items: ["Put the data at its limit: one copy in stock", "Send the same requests one at a time, then all at once", "Any result no one-at-a-time order could give is a bug"] },
        { head: "Keep", items: ["Repeat the burst and report the rate", "Point to the read line and the write line", "Write a pytest test that fails until the fix"] },
      ],
      notes: "Say this while the scan runs on the next slide, or before it. Source: README.md, How it works.",
    },
    {
      who: "Tejas, Javeria",
      section: "Live",
      title: "Live: the scan, then the report",
      layout: "terminal",
      code: scan,
      codeCaption: "A real run on the bookshop app, 26 November 2026. The count at once changes each run.",
      points: [
        "Tejas: writeskew scan on the bookshop app. Read the number off the screen.",
        "Javeria: the report. The verdict, where the bug is, the timeline of both buyers.",
        "Backups: B2 (the scan), B3 (the report walk).",
      ],
      notes: "Switch to the terminal for the scan, then the browser for the report. Switch to B2 if there is no output after 40 s. Source: design/demo/storyboard.md section 1.",
    },
    {
      who: "Rafi",
      section: "The agent loop",
      title: "A coding agent found, fixed and proved all three",
      layout: "terminal",
      code: agent,
      codeCaption: "A summary of the recorded session of 24 November 2026, not its raw output. The log is in docs/agents.md.",
      points: [
        "Agents test one request at a time too. writeskew gives them an MCP server.",
        "One prompt. Scan, read each finding, fix the code, verify until every finding says Fix verified.",
        "B4 is the main clip: play the recording at 2x.",
      ],
      notes: "Source: docs/agents.md, Recorded agent loop on the RaceBench bookshop: 0 human interventions, 104.27 s, all 3 bugs fix_verified (0 of 50 bursts).",
    },
    {
      who: "Pawan",
      section: "The numbers",
      title: "Measured, including on apps we never tuned on",
      lead: "RaceBench: apps with bugs planted on purpose, and a clean twin of each.",
      table: {
        head: ["", "Found", "False alarms", "Lines right", "Time per scan"],
        widths: [312, 210, 210, 210, 210],
        rows: [
          ["Public: 3 apps, 12 bugs", "10 of 12 (83.3%)", "0", "10 of 10", "35.3 s median"],
          ["Held-out: 4 private apps, 8 bugs", "6 of 8 (75.0%)", "0", "6 of 6", "33.2 s median"],
        ],
      },
      points: [
        "The code was frozen before the held-out run, and nothing was tuned on its results.",
        "Missed on the held-out set: one limit overrun and one duplicate creation. They are the next fixes.",
      ],
      notes: "Say the miss plainly. Stability was 100% over 3 runs on both. Sources: racebench/results/2026-11-21-public.md, racebench/results/2026-11-30-heldout.md.",
    },
    {
      who: "Rafi",
      section: "What's next",
      title: "What's next",
      columns: [
        { head: "v0.2", items: ["Record the exact order of the race", "The generated test fails the same way every time"] },
        { head: "v0.3", items: ["A second stack after FastAPI, SQLAlchemy and PostgreSQL"] },
        { head: "Capacity", items: ["How much server do I need for N users?", "Measured on your own machine, not rented ones"] },
      ],
      points: ["Version 0.1 is on GitHub today: github.com/writeskew/writeskew"],
      notes: "If 0.1.0 is live on PyPI by 6 December, change the last line to: pipx install writeskew, and rebuild. Source: docs/ROADMAP.md.",
    },
    {
      layout: "end",
      who: "Javeria, Tejas, Rafi, Pawan",
      title: "Thank you",
      lead: "Your tests send one request at a time. writeskew sends them together.",
      links: [
        ["Code", "github.com/writeskew/writeskew"],
        ["Start here", "docs/getting-started.md"],
        ["Report a bug privately", "SECURITY.md"],
      ],
      notes: "All four stand. Questions go to the member who owns that part.",
    },
  ],
};
