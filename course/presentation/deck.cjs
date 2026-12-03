// The CCA presentation (task S5-E-05). One part per member, in the order of the course's
// oral-demonstration list (course/README.md, item 5). Every number and picture comes from a file
// in this repository; the source is named in each slide's notes.
// Build: see design/deck/README.md. Speakers follow who wrote each course section; change `who`.

const code = `@router.post("/checkout", status_code=201)
def checkout(body, user_id, db):
    book = db.get(Book, body.book_id)     # line 23: read
    if book.stock < body.qty:             #          check
        raise HTTPException(409)
    book.stock = book.stock - body.qty    # line 29: write
    db.add(Order(...)); db.commit()       #          save`;

const scan = `$ writeskew scan --route 'POST /checkout'
writeskew 0.0.1.dev0   bookshop   FastAPI, SQLAlchemy 2, PostgreSQL
Mapped 6 routes. 4 change data. 1 reads, then writes, the same table.

FAIL WS-001 POST /checkout   limit overrun   Reproduced 2 of 2 bursts
     books.stock = 1, 20 requests at once.
     One at a time: 1 row in orders. At once: 9 rows.
     read   app/checkout.py:23   SELECT books.id AS books_id, …
     write  app/checkout.py:29   UPDATE books SET stock=%(stock)s …

$ writeskew verify WS-001       # after the one-line fix
PASS WS-001 POST /checkout   Fix verified 0 of 50 bursts`;

module.exports = {
  name: "writeskew-cca",
  title: "writeskew: Software Engineering CCA presentation",
  footer: "writeskew · Software Engineering CCA · 6 December 2026",
  slides: [
    {
      layout: "title",
      who: "Rafi, Tejas, Pawan, Javeria",
      kicker: "Software Engineering CCA · Sunday 6 December 2026",
      title: "Finding the bugs that only appear when requests arrive together",
      lead: "An open-source CLI that proves race bugs in FastAPI, SQLAlchemy 2 and PostgreSQL apps, points to the lines, and writes a failing test.",
      team: [
        ["Rafi", "Product Owner, maintainer", "C Execution and oracle · D Output and agents"],
        ["Tejas", "Maintainer", "A Discovery"],
        ["Pawan", "Maintainer, held-out author", "B Sandbox, CI and RaceBench"],
        ["Javeria", "Designer, maintainer", "E Experience"],
      ],
      notes: "Rafi opens: names, roles, lanes. One line on what writeskew is. Then straight to the problem.",
    },
    {
      who: "Rafi",
      section: "Problem and scope",
      title: "Tested one at a time. Used all at once.",
      code,
      codeCaption: "racebench/apps/bookshop/planted/app/checkout.py, shortened",
      points: [
        "Tests send one request, wait, then send the next.",
        "Two buyers both read stock = 1 before either one saves. Both buy.",
        "The stock says 0. There are two orders for one book, and no error.",
      ],
      stats: [
        ["13.6×", "more checks in code than transactions, 67 Rails apps (Bailis et al., 2015)"],
        ["~700", "duplicates through one uniqueness check, same study"],
        ["22", "race bugs in 12 shop platforms (ACIDRain, 2017)"],
      ],
      notes:
        "Walk through the five lines: read, check, write, save. The gap between read and save is the race window. Sources: course/report/01-introduction.md section 1.1.",
    },
    {
      who: "Rafi",
      section: "Problem and scope",
      title: "Objectives and scope of version 0.1",
      columns: [
        {
          head: "We will",
          items: [
            "Find check-then-write targets with no test written first",
            "Prove each bug against a real PostgreSQL database",
            "Point to the read line and the write line",
            "Leave a pytest test that fails until the fix",
            "Scan the reference app in under 2 minutes",
          ],
        },
        {
          head: "Inside the scope",
          items: [
            "Python 3.11+, FastAPI, SQLAlchemy 2 (sync and async)",
            "PostgreSQL 14+, Docker Compose v2",
            "A sandbox writeskew controls, on your machine",
            "Terminal, HTML and JSON reports; an MCP server for agents",
          ],
        },
        {
          head: "Outside the scope",
          items: [
            "Load and capacity testing",
            "Django, Node and other databases",
            "Job queues and multi-database races",
            "Any server or database we do not own",
          ],
        },
      ],
      notes: "Source: course/report/01-introduction.md sections 1.2 and 1.3. Six stakeholder groups are in Table 1.1 if asked.",
    },
    {
      who: "Rafi",
      section: "Process model",
      title: "Scrum with five parallel lanes and a gate every week",
      figure: { src: "../diagrams/process-model.png", alt: "Figure 3.1, the writeskew Scrum process model: sprints with weekly gates, five lanes on frozen contracts, and the weekly ceremonies.", caption: "Figure 3.1 · course/diagrams/process-model.png" },
      points: [
        "One-week sprints. Each ends with a pass-or-fail gate on RaceBench.",
        "Shared contracts were frozen in Sprint 0, so all five lanes built in parallel from day 1.",
        "P1 work waits in a stretch pool, so 6 December never moves.",
        "Why not Waterfall: the spike showed burst size and worker count only in week 1.",
      ],
      notes: "Source: course/report/03-process-model.md, Tables 3.1 and 3.2. The Scrum Master rotated every sprint.",
    },
    {
      who: "Javeria",
      section: "Plan and Jira",
      title: "The plan: 97 scheduled tasks in 29 work packages",
      figure: { src: "../planning/wbs.png", alt: "Figure 4.1, the work breakdown structure: writeskew v0.1, five lanes and the course deliverables, then 29 work packages.", caption: "Figure 4.1 · course/planning/wbs.png", crop: [0, 280, 2640, 2260] },
      points: [
        "Level 2: the five lanes and the course deliverables.",
        "Level 3: 29 work packages, each with its tasks and dates.",
        "Built by a script from scrum/sprints/*.yaml, so the picture cannot drift from the plan.",
      ],
      notes: "Source: course/planning/wbs.md. Built by course/planning/diagrams.py.",
    },
    {
      who: "Javeria",
      section: "Plan and Jira",
      title: "Six sprints, six gates, one board",
      figure: { src: "../planning/gantt.png", alt: "Figure 4.2, the Gantt chart's sprint rows: Sprint 0 on 1 November to Sprint 5 ending 5 December, code freeze on 3 December and the demo on 6 December.", caption: "Figure 4.2 · course/planning/gantt.png, the sprint rows", crop: [0, 270, 2640, 700] },
      layout: "wide",
      points: [
        "Jira project SKEW: each task is a Jira task, and SKEW-n is the same number as GitHub issue #n.",
        "The five lanes are epics; each sprint is a Jira sprint, Monday to the Sunday review.",
        "Code freeze Thursday 3 December, 18:00. Dress rehearsal 5 December, 10:00.",
      ],
      notes: "Then switch to the Jira board in the browser: board, timeline, burndown. Source: course/report/06-tools.md section 6.1, course/planning/gantt.png.",
    },
    {
      who: "Pawan",
      section: "Risks and responsibilities",
      title: "The risks we planned for, and who owns them",
      table: {
        head: ["Risk", "P", "I", "Owner", "What we did"],
        widths: [330, 44, 44, 150, 584],
        rows: [
          ["Bursts miss the race window", "M", "H", "Rafi", "Pre-opened connections, last byte sent together; the spike reproduced 50 of 50"],
          ["The app runs one worker and hides races", "M", "H", "Pawan", "doctor checks for at least 4 workers"],
          ["Routes with random output look like bugs", "H", "M", "Rafi", "Run one at a time twice; if they differ, skip the route"],
          ["A scan hits a server we do not own", "L", "H", "Pawan", "The sandbox refuses outside addresses; no host ports"],
          ["Scope creep before 6 December", "M", "H", "Rafi", "Scope frozen to one stack; P1 in the stretch pool"],
        ],
      },
      points: ["Responsibilities are in a RACI matrix: one member is Responsible for each deliverable, and a reviewer from another lane approves it."],
      notes: "P = probability, I = impact (Low, Medium, High). All five are Mitigated. Sources: course/planning/risk-register.md section 2, course/planning/responsibility-matrix.md.",
    },
    {
      who: "Tejas",
      section: "Data flow diagrams",
      title: "Data flow: the context, then the scan pipeline",
      figures: [
        { src: "../diagrams/dfd-level-0.png", alt: "Figure 5.1, DFD level 0: the developer, the AI agent, the app under test, its database and CI around one writeskew process.", caption: "Figure 5.1 · DFD level 0" },
        { src: "../diagrams/dfd-level-1.png", alt: "Figure 5.2, DFD level 1: five processes from discovery to output, with four data stores.", caption: "Figure 5.2 · DFD level 1" },
      ],
      points: [
        "Level 0: five outside entities around one process.",
        "Level 1: discover, sandbox and seed, execute, judge, report. Four stores: SQL trace, snapshots, findings, configuration.",
      ],
      notes: "Yourdon and DeMarco notation. Each level-1 process maps to a lane. Source: course/report/05a-dfd.md.",
    },
    {
      who: "Tejas",
      section: "Data flow diagrams",
      title: "Inside discovery, and every name defined once",
      figure: { src: "../diagrams/dfd-level-2.png", alt: "Figure 5.3, DFD level 2: process 1.0, discover race targets, split into its sub-processes.", caption: "Figure 5.3 · course/diagrams/dfd-level-2.png" },
      points: [
        "Level 2 splits process 1.0, discover race targets: routes, catalog, dry run, SQL trace, target rules.",
        "The data dictionary defines every store, every flow and every field of the core models.",
        "Flow names match the diagram labels exactly, and the levels balance.",
      ],
      notes: "Sources: course/report/05a-dfd.md section 5.1.4, course/report/05b-data-dictionary.md (balancing checklist in 5.2.5).",
    },
    {
      who: "Rafi",
      section: "Sequence and state",
      title: "One scan, and the life of a finding",
      figures: [
        { src: "../diagrams/sequence-scan.png", alt: "Figure 5.3a, the scan sequence diagram with its alternative flows.", caption: "Figure 5.3a · sequence of a scan" },
        { src: "../diagrams/state-finding.png", alt: "Figure 5.3b, finding states: target discovered, then nondeterministic, passed, suspected, reproduced, and fix verified.", caption: "Figure 5.3b · finding states" },
      ],
      points: [
        "1 violation: Suspected, never fails a build. 2 or more: Reproduced, exit code 1.",
        "writeskew verify: 0 violations in 50 bursts moves a finding to Fix verified.",
      ],
      notes: "Source: course/report/05c-sequence.md and Table 5.3.",
    },
    {
      who: "Pawan",
      section: "Architecture",
      title: "Architecture: five layers, four containers, no way out",
      figure: { src: "../diagrams/architecture.png", alt: "Figure 5.4, the architecture and deployment model: CLI and MCP server, the pipeline, storage, and the Docker sandbox with api, db, driver and stubs containers.", caption: "Figure 5.4 · course/diagrams/architecture.png" },
      points: [
        "Sandbox containers: the app, PostgreSQL 16, a burst driver and HTTPS stubs for payments and email.",
        "Internal network only: no host ports, no outside network, all capabilities dropped.",
        "Snapshots restore the data between runs without restarting containers.",
      ],
      notes: "Source: course/report/05d-architecture.md section 5.4.3. Scalability notes are in the same file.",
    },
    {
      who: "Javeria",
      section: "GitHub and contribution",
      title: "GitHub workflow, and who did what",
      table: {
        head: ["Member", "Tasks planned", "Done", "PRs", "Merged", "Reviews"],
        widths: [252, 180, 160, 160, 200, 200],
        rows: [
          ["Rafi", "28", "27", "42", "41", "77"],
          ["Tejas", "26", "25", "26", "25", "3"],
          ["Pawan", "25", "23", "25", "25", "0"],
          ["Javeria", "23", "22", "23", "23", "1"],
          ["Team", "102", "97", "116", "114", "81"],
        ],
        strongLast: true,
      },
      points: [
        "One branch and one PR per task. The PR closes its issue and carries its Jira key.",
        "Eight CI checks on every PR; a reviewer from another lane; squash merge.",
      ],
      caption: "Counted from the GitHub API on 2 December 2026. Planned tasks include 5 stretch tasks. Table 6.1 in course/report/06-tools.md.",
      notes: "Update the numbers on 5 December if the report is updated. Then show the repository, one PR and its checks in the browser.",
    },
    {
      who: "Rafi",
      section: "Ethics",
      title: "Safety and honesty are hard limits, not guidelines",
      columns: [
        { head: "Safety", items: ["Bursts only inside a local sandbox", "Outside databases and hosts are refused", "Fake data and local stubs, never real accounts"] },
        { head: "Honesty", items: ["A suspicion never fails a build", "Held-out numbers measured on frozen code", "Race bugs in others' apps reported privately first"] },
        { head: "Responsibility", items: ["Apache-2.0 code, OFL fonts", "WCAG 2.1 AA report, works offline", "AI use stated; every change reviewed by a person"] },
      ],
      notes: "Source: course/report/07-ethics.md, Table 7.1 (nine checklist areas), 7.2 and 7.3 (AI-use statement).",
    },
    {
      who: "Tejas, Javeria",
      section: "Live walkthrough",
      title: "Live: scan, read the report, verify the fix",
      layout: "terminal",
      code: scan,
      codeCaption: "A real run on the bookshop app, 26 November 2026. The count at once changes each run.",
      points: [
        "Tejas runs the scan and explains how targets are picked.",
        "Javeria opens the report: the verdict, where the bug is, the timeline.",
        "One-line fix, then verify: 0 of 50 bursts.",
      ],
      notes: "Backup clips are in design/demo (S5-E-01). Read the number off the screen; never say it before it shows. Source: design/demo/storyboard.md section 1.",
    },
    {
      who: "Pawan",
      section: "Results",
      title: "Measured on apps we never tuned on",
      lead: "Held-out RaceBench: 4 private apps, 8 planted bugs, 4 clean twins, detection code frozen at ef3eb79.",
      stats: [
        ["75%", "recall, 6 of 8 (target 80%)", "failure"],
        ["0", "false alarms on the clean twins", "pass"],
        ["100%", "attribution, 6 of 6 read and write lines right"],
        ["33 s", "mean time per scan (target under 2 min)"],
      ],
      points: [
        "Missed: one limit overrun and one duplicate creation. They wait for v0.2 and a new held-out set.",
        "On the public RaceBench: 10 of 12 found (83.3%), 0 false alarms.",
      ],
      notes: "Say the miss plainly. Sources: racebench/results/2026-11-30-heldout.md and racebench/results/2026-11-21-public.md. Stability was 100% over 3 runs.",
    },
    {
      layout: "end",
      who: "Rafi, Tejas, Pawan, Javeria",
      title: "Questions",
      lead: "Your tests send one request at a time. writeskew sends them together.",
      links: [
        ["Code", "github.com/writeskew/writeskew"],
        ["Board", "Jira project SKEW"],
        ["Report", "course/report/writeskew-cca-report.pdf"],
      ],
      notes: "All four stand. Rafi takes the questions and hands each one to the member who owns that part.",
    },
  ],
};
