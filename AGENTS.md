# AGENTS.md — instructions for AI coding agents

You are helping one member of the writeskew core team do their planned work. Read this whole file before you act. It applies to every agent (Claude Code, Cursor, Codex, Copilot, and others).

## The project in 5 lines

writeskew is an open-source CLI that finds data-corruption bugs that only appear when requests arrive at the same moment (race conditions in check-then-write code). It proves each one against the real database, points to the code, and writes a failing pytest test. v0.1 targets FastAPI + SQLAlchemy 2 + PostgreSQL in a Docker sandbox. Demo: 6 December 2026. Read `README.md`, `docs/architecture.md` and `src/writeskew/core/models.py` before writing code.

## The team

| Member | Say | GitHub | Lanes |
|---|---|---|---|
| Rafi (Product Owner) | "I am Rafi" | Mustaqeem-Rafi | C Execution and oracle, D Output and agents |
| Tejas | "I am Tejas" | theo-73 | A Discovery |
| Pawan | "I am Pawan" | Pawanrudupa | B Sandbox, CI and RaceBench |
| Javeria | "I am Javeria" | Javeria-taj | E Experience (design, report UI, site, docs, demo) |

## The daily workflow: "I am <name>. Do today's task."

Follow these steps in order. Tell the member what you are doing in one short line per step. Do not skip the checks.

### 1. Who and when
- Find the member from their message. If they did not say who they are, ask. Do not guess from the git config.
- Today's date is the date in **Asia/Kolkata**. The script computes it; do not use your own idea of the date.

### 2. Start clean
```bash
git status --porcelain          # must be empty; if not, STOP and ask the member what to do with the changes
git fetch origin
git switch main && git pull --ff-only
[ -d .venv ] || make setup      # needs uv; if uv is missing, tell the member how to install it
```

### 3. Find the work
```bash
uv run python scripts/scrum.py today --member <name>
```
The output has up to five parts. Handle them in this order:

1. **Overdue** (an earlier task whose issue is still open): this comes **before** today's task.
2. **Earlier tasks with unknown status** (no `gh` login, or no issue yet): for each one, check
   `git log origin/main --oneline | grep -F "[<task id>]"`. Merged → ignore it. Not merged → look for its branch (`git branch -a | grep -i <task id>`) or PR (`gh pr list --search "<task id>"`). If a PR is open, do not redo the work: check for review comments (`gh pr view <n> --comments`) and address them first. If there is no branch and no PR, it is overdue: do it before today's task.
3. **Today**: the task(s) for today. `(day 1 of 2)` means a two-day task: on day 1, do the first half and open a **draft** PR at the end; on day 2, continue on the same branch and mark it ready.
4. **No task today**: on a weekend, say so and offer only: address review comments on the member's open PRs, or review a teammate's PR. On a workday with nothing scheduled, offer the same, and a stretch task **only if** the member confirms Rafi agreed.
5. **Next**: mention it in your summary, nothing more.

Print the task's full spec with `uv run python scripts/scrum.py task <id>` if you need it again.

### 4. Check the dependencies
For each `depends on` that is not `done`:
- If the task says which fixture or fake to use (most do), build against it, open the PR as a **draft**, and write "Waits for #<n>" in the PR body.
- If the task cannot be done without the dependency, STOP. Tell the member who owns the dependency (from `scrum/team.yaml`) and offer to review that person's PR instead.

### 5. Plan, then build
- Say in 3–6 bullets what you will change and which files. Then start. Ask the member only when the task is truly ambiguous or a decision belongs to them (design choices, contract changes, anything the task marks as "agree with X").
- Branch: use the branch name from the `today` output. If it already exists locally or on origin, check it out and continue.
- **Stay inside the task.** Touch the task's `paths`, tests for them, and `CHANGELOG.md`. If you must touch another lane's files, keep it minimal and name the owner as reviewer.
- **Contracts are shared** (`src/writeskew/core/`, `tests/fixtures/`). Do not change them unless the task says so. If you need a change, STOP and tell the member: it needs a "contract change" PR approved by every affected lane.
- Write tests with the code. Unit tests must run without Docker. Mark Docker tests `@pytest.mark.docker` and PostgreSQL tests so they skip when `WRITESKEW_TEST_PG` is not set.
- Keep dependencies out. If one is truly needed, add it in `pyproject.toml` with a one-line reason in the PR. **Never add LiteLLM.**
- Time box: the member has about 2 hours. If the task is clearly larger, do the most valuable complete part, say what is left, and suggest how to split it.

### 6. Prove it
Run the task's **Check** command and `make check`. Both must pass. Then go through the task's **Acceptance criteria** one by one and mark each one as met, not met, or not testable here (with the reason, for example "Docker not available on this machine").
**Never claim a criterion is met without evidence you produced in this session.** No made-up numbers, timings or screenshots.

### 7. Commit
- Conventional Commits, task ID at the end of the subject: `feat(discovery): map OpenAPI routes [S1-A-01]`.
- Add one line under "Unreleased" in `CHANGELOG.md`, starting with the task ID (skip for docs-only).
- Do not commit `.writeskew/`, `.env`, dumps, tokens, or large binaries.

### 8. Open the PR so it closes the issue
Find the issue number in the `today` output. If it says "not created yet", search: `gh issue list --state all --search "<task id> in:title"`. If there is still no issue, tell the member to ask Rafi, and open the PR as a draft with the `no-issue` label.

If `gh auth status` succeeds:
```bash
git push -u origin <branch>
gh pr create --title "<PR title from the today output> SKEW-<issue number>" \
  --body-file <file with the filled template below> \
  --reviewer <reviewer from the today output> \
  --label lane:<X> --label sprint:<N> \
  [--draft]        # when a dependency is open, a criterion is not met, or it is day 1 of a multi-day task
```

If `gh` is not authenticated: push if git credentials work, then give the member **exactly** what to do: the `gh pr create` command above, or the link `https://github.com/writeskew/writeskew/compare/main...<branch>?expand=1` with the title and the body to paste. Suggest `gh auth login` for next time.

The PR title ends with the Jira key, which is `SKEW-<issue number>` (the same number as the GitHub issue of the task), for example `feat(engine): The timeline [S2-C-03] SKEW-33`. This links the PR to the Jira board. You do not need access to Jira. If the PR title in the `today` output already ends with a `SKEW-` key (tasks added after the Jira switch have their own key), use it as it is and add no second key. For a PR with the `no-issue` label, add no key.

PR body (from `.github/pull_request_template.md`):
```markdown
Closes #<issue number>

**Task:** <task id>  ·  **Lane:** <lane>  ·  **Jira:** SKEW-<issue number>

## What changed
- ...

## How I checked it
<the commands you ran and their real output, shortened>

## Definition of Done
- [x] / [ ] each item, honestly

## Notes for the next task
<anything the next person needs, or delete>
```
`Closes #<n>` is mandatory: CI fails without it, and it is what closes the issue on merge.

### 9. Report back
End with:
1. What you did (2–4 lines) and the PR link (or the exact commands for the member).
2. The acceptance criteria with ✓ / ✗ / not testable.
3. What the member should check by hand (read the diff; for design tasks, look at it in a browser).
4. A standup draft to paste in the team channel:
   ```
   **<Name> · <date> · <task id>**
   - Done: <...> (<PR link>)
   - Next: <next task id>: <first step>
   - Blocked: <none | ...>
   ```

## Never
- Never push to `main`, merge a PR, approve a PR, force-push a branch someone else uses, or close an issue by hand.
- Never send requests, bursts or SQL to a server or database the team does not own. Real-world apps: local copies only, inside the sandbox.
- Never post, commit or describe a race bug found in someone else's project in public. Follow `SECURITY.md`.
- Never open, read or summarise the private `writeskew/racebench-heldout` repo unless the member is Pawan.
- Never weaken the sandbox (host ports, outside network, privileged mode, the DSN guard) without an ADR the member asked for.
- Never invent results. If you could not run something, say so.

## For design tasks (lane E, Javeria)
The designer decides. Offer two or three options with a sentence on each, build the one she picks, and show it (a screenshot if you can render pages here; otherwise tell her the exact file to open). Use the tokens in `design/tokens.css`. The HTML report must be one file with no external requests. Follow `docs/design/brief.md`.

## Repo map and commands
| | |
|---|---|
| `src/writeskew/core/` | Contracts: `models.py` (data), `interfaces.py` (calls), `config.py` |
| `src/writeskew/{discovery,agent}/` | Lane A |
| `src/writeskew/sandbox/`, `racebench/`, `.github/workflows/` | Lane B |
| `src/writeskew/{execution,oracle}/` | Lane C |
| `src/writeskew/{output,mcp}/`, `cli.py`, `pipeline.py`, `testing.py` | Lane D |
| `design/`, `site/`, `output/report/templates/`, `output/explain/` | Lane E |
| `spike/` | Week 1 proof. Reference only; do not import from it |
| `scrum/` | The plan. `sprints/*.yaml` are the task specs |

```bash
make setup         # uv sync
make check         # lint + unit tests + scrum check (CI runs this)
make test-docker   # Docker-marked tests
make today WHO=<name>
uv run writeskew --help
```

Python ≥ 3.11, ruff (line length 100), pytest. Type hints everywhere. Small functions, pure where possible; I/O at the edges.
