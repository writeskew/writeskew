# Demo Script — 6 December 2026 (5-Minute Live Demo)

Aligned with [`../../design/demo/storyboard.md`](../../design/demo/storyboard.md), [`../../design/demo/clips/README.md`](../../design/demo/clips/README.md), and [`../../design/demo/slides/writeskew-demo.pdf`](../../design/demo/slides/writeskew-demo.pdf).

- **Speakers:** Javeria, Tejas, Rafi, Pawan (all 4 speak).
- **Hardware:** Pawan's demo machine (`1920 × 1080` projector, Wi-Fi off).
- **Rule for live numbers:** Never speak an `"At once: N rows"` count before it prints on screen — timing varies run to run (`2`, `9`, `12`, `14`, `17` across recorded runs). Read the live number printed on screen.
- **Rule for backups:** Switch immediately at the trigger without apologizing and keep talking over the backup clip.

---

## 1. Run-of-Show & Backup Matrix

| # | Window | Speaker | On screen | Live action | Backup clip / slide | Switch trigger |
|---|---|---|---|---|---|---|
| 1 | `0:00–0:45` (45 s) | **Javeria** | Landing page (`site/index.html`) | Drag buyer B into the race window; scroll to "Ten buyers, one book" and run the burst | [`../../design/demo/clips/b1-race-window.mp4`](../../design/demo/clips/b1-race-window.mp4) (`24.0 s`) | Page fails to render or slider stalls > `5 s` |
| 2 | `0:45–1:50` (65 s) | **Tejas** | Terminal (`racebench/apps/bookshop/planted`) | Run `writeskew scan --route 'POST /checkout' .` (or `writeskew scan .`); narrate target selection while it runs | [`../../design/demo/clips/b2-scan.mp4`](../../design/demo/clips/b2-scan.mp4) (`19.6 s`; spare verify: [`../../design/demo/clips/b2b-verify.mp4`](../../design/demo/clips/b2b-verify.mp4)) | No output after `40 s` or non-zero scan error (`exit 2`) |
| 3 | `1:50–2:40` (50 s) | **Javeria** | Single-file HTML report (`writeskew report --open`) | Show verdict, `read`/`write` lines (`app/checkout.py:23` and `:29`), timeline, and hover buyer B's read | [`../../design/demo/clips/b3-report.mp4`](../../design/demo/clips/b3-report.mp4) (`29.0 s`) | Browser fails to open `.writeskew/writeskew-report.html` |
| 4 | `2:40–3:40` (60 s) | **Rafi** | Recorded Claude Code MCP agent loop (`2×` playback) | Play the 24 Nov 2026 agent loop recording (`104.27 s`, `0` human interventions, `3/3` bugs `fix_verified`) | **Action required before 5 Dec rehearsal:** export B4 `1080p` MP4 clip from session recording (currently noted missing in `design/demo/clips/README.md`) | Played as recording either way |
| 5 | `3:40–4:25` (45 s) | **Pawan** | Slide 6 of [`../../design/demo/slides/writeskew-demo.pdf`](../../design/demo/slides/writeskew-demo.pdf) | Present public (`10/12`) and held-out (`6/8`) RaceBench numbers and name the 2 held-out misses | Static slide (Slide 6 PDF / PPTX) | — |
| 6 | `4:25–5:00` (35 s) | **Rafi** | Slide 7 of [`../../design/demo/slides/writeskew-demo.pdf`](../../design/demo/slides/writeskew-demo.pdf) | Present `0.1.0` install (`pipx install writeskew` if published, else GitHub), `v0.2` deterministic replay, `v0.3`, Module 2 capacity | Static slide (Slide 7 PDF / PPTX) | — |

---

## 2. Speaker Cues

### Part 1 — The Problem (`0:00–0:45`, Javeria)
> Every test you write sends one request, waits, and sends the next. Real users don't wait. Here are two buyers and one book. If buyer B arrives after A has saved, B is told it's sold out. Now I move B closer. Both read "1 in stock" before either one saves, so both buy. The stock column says 0, which looks right. But there are two orders for one book, and no error anywhere. With ten buyers, it gets worse. Your tests never see this, because they never send two requests at once.

### Part 2 — Live Scan (`0:45–1:50`, Tejas)
> This is `writeskew` on a small bookshop app from our benchmark. One command. While it runs: it reads the app's OpenAPI schema and PostgreSQL catalog, runs every route that changes data once, and records every SQL statement with the line that sent it. A route that reads a table and later writes it, with no lock, is a target. It sets the stock to 1 copy, runs requests one at a time, restores the database, and releases them all at once. [Wait for `FAIL WS-001`.] One copy. One at a time: 1 order. At once: [read exact count printed on screen] orders. And it shows the exact read and write lines.

### Part 3 — The Report (`1:50–2:40`, Javeria)
> The same finding in the report — one HTML file, no internet needed. Here is the verdict, and where the bug lives: line 23 reads the stock, line 29 writes it, and the gap between them is the race window. And this is the timeline: buyer A and buyer B on one time axis. Hovering buyer B's read shows `app/checkout.py:23` — both read `stock = 1` before either committed. Every report includes the fix and generates a failing pytest regression test.

### Part 4 — The Agent Loop (`2:40–3:40`, Rafi, `2×` recording)
> Coding agents test one request at a time too. So `writeskew` ships an MCP server (`writeskew mcp`) with scan, list, get-finding, and verify tools. We gave Claude Code one prompt: *"check this app for race conditions and fix what you find"*. It scanned the bookshop, read each finding's timeline and read/write lines, patched all three routes — adding `FOR UPDATE`, a unique constraint on `users.email`, and an atomic balance update — and ran `writeskew verify` until every finding reached `Fix verified: 0 of 50 bursts`. Zero human edits, in 104 seconds.

### Part 5 — Measured Numbers (`3:40–4:25`, Pawan, Slide 6)
> We measure `writeskew` on RaceBench. On our 3 public apps (12 planted bugs, 3 clean twins): it found 10 of 12 (`83.3%`), with `0` false alarms, `100%` line attribution, `100%` repeat-run stability, and `35.3s` median scan time. Then we froze the code at commit `ef3eb79` and ran it on 4 held-out apps we never tuned on (16 scans): `6` of `8` bugs found (`75.0%` overall — `100%` on `lost_update` and `retry_duplication`, `50%` on `limit_overrun` and `duplicate_creation`), still `0` false alarms across all 4 clean twins, `100%` attribution (`6/6`), `100%` stability (`8/8`), and `33.2s` mean scan time. The two held-out misses are our first fixes for `v0.2`.

### Part 6 — What's Next (`4:25–5:00`, Rafi, Slide 7)
> *(If `0.1.0` is live on PyPI:)* Version `0.1.0` is out today: `pipx install writeskew`. *(Otherwise:)* Version `0.1.0` is on GitHub today. Next, `v0.2` records the exact interleaving that triggered the race so generated tests fail deterministically every time, plus fixes for the two held-out misses. After that, `v0.3` adds a second stack, and Module 2 estimates server capacity for `N` users locally under fixed Docker limits. `writeskew` — your tests send one request at a time; we send them together.

---

## 3. Pre-Demo Machine Checklist (Pawan + All, 5 Dec Rehearsal & 6 Dec Morning)

1. Run `uv run python scripts/demo_prep.py --check-pypi --require-clips` (verifies `0.1.0` on PyPI, RaceBench twins, offline HTML report with 0 external URLs, Docker image pre-pull/pre-build, and all MP4 clips).
2. Run one warm-up scan (`uv run writeskew scan --route 'POST /checkout' racebench/apps/bookshop/planted`) so worker DB pools and Docker layers are cached.
3. Open `site/index.html` and the generated `.writeskew/writeskew-report.html` in two browser tabs.
4. Open `design/demo/clips/b1-race-window.mp4`, `b2-scan.mp4`, `b2b-verify.mp4`, `b3-report.mp4`, B4 (once captured), and `design/demo/slides/writeskew-demo.pdf` in full-screen offline players once before going on stage.
5. Turn **Wi-Fi off** for the demo.
