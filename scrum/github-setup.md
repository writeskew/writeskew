# GitHub setup (Rafi, once, before Sunday 1 November)

Everything here is safe to rerun. `scripts/scrum.py github ...` is a **dry run** unless you add `--apply`.

## 1. Create the repo and push

```bash
gh auth login                                     # as Mustaqeem-Rafi, with repo + workflow scopes
cd writeskew
git remote add origin https://github.com/writeskew/writeskew.git
gh repo create writeskew/writeskew --public --source . --description \
  "Your tests send one request at a time. writeskew sends them together and shows what breaks." --push
```

Public from day one is the plan (the PRD's "work in public"). If you want it private until the demo, use `--private` and flip it on 6 December. Everything below works on both.

## 2. Add the team

```bash
for u in tejas38206 Pawanrudupa Javeria-taj; do
  gh api -X PUT "orgs/writeskew/memberships/$u" -f role=member
done
# Org → Teams → create "core" with all four; give "core" Write access to writeskew/writeskew.
```

## 3. Labels, milestones, issues

```bash
uv run python scripts/scrum.py github labels              # read the dry run
uv run python scripts/scrum.py github labels --apply
uv run python scripts/scrum.py github milestones --apply
uv run python scripts/scrum.py github issues              # dry run: 90 issues
uv run python scripts/scrum.py github issues --apply      # creates them, writes scrum/issue-map.json
git add scrum/issue-map.json scrum/CALENDAR.md scrum/members && git commit -m "chore(scrum): link tasks to issues" && git push
```

Assignees only work after the teammates accept the org invitation. If an assignee fails, rerun `issues --apply` later: it edits existing issues instead of creating duplicates.

## 4. Branch protection on `main`

Settings → Rules → Rulesets → New branch ruleset, target `main`:

- Require a pull request before merging · 1 approval · dismiss stale approvals · require review from Code Owners (CODEOWNERS lists each lane's **reviewer**, not its author, so this enforces review from outside the lane)
- Require status checks: `check (py3.11)`, `check (py3.13)`, `pr-links-issue` (add `spike gate (docker)` once Pawan has it green in S0)
- Block force pushes · Require linear history
- Allow merge method: **squash only** (Settings → General → Pull Requests: untick merge commits and rebase; tick "Default to PR title for squash merge commits")

## 5. Repo settings

- Settings → General → Features: Issues on, Discussions on, Wiki off, Projects off (Linear is the board).
- Settings → Code security: **Private vulnerability reporting: on** (SECURITY.md depends on it). Dependabot alerts: on.
- Settings → Actions → General → Workflow permissions: read-only by default.

## 6. Private repos

- `writeskew/racebench-heldout`: private; only Pawan + you (as owner). Do not open it.
- `writeskew/disclosures`: private; core team. For S4–S5 bug-hunt notes and private reports.

## 7. Before going public

- Add a shared conduct contact to `CODE_OF_CONDUCT.md` (an email or form).
- Upload the social preview (S3-E-03) in Settings → General.
- Claim `writeskew.dev` if the budget allows, and set it on GitHub Pages (S5-E-02).

## 8. Trusted publishing (S4-B-04 writes the exact steps here)

<!-- Pawan: TestPyPI + PyPI trusted publisher settings for .github/workflows/release.yml -->
