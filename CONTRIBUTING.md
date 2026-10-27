# Contributing to writeskew

Thank you for helping. This file covers outside contributors and the core team. The core team's daily workflow is in [scrum/README.md](scrum/README.md).

## Set up

You need Docker (with Compose v2), [uv](https://docs.astral.sh/uv/), and Git. On Windows, use WSL2.

```bash
git clone https://github.com/writeskew/writeskew && cd writeskew
make setup          # creates .venv with writeskew and the dev tools
make check          # lint + unit tests + scrum file check; must pass before every PR
make spike-up spike-gate ARGS="--n 2" spike-down   # optional: the week 1 burst in Docker
```

## Ground rules

1. **Safety first.** writeskew writes data on purpose. Code must never connect to a database outside the sandbox network, never open host ports, and never allow outbound internet from the app container. A PR that weakens the sandbox needs an ADR.
2. **Proof over suspicion.** A finding that fails a build must be reproduced against the real database. A pattern match alone is "Suspected".
3. **Contracts are shared.** `src/writeskew/core/` and `tests/fixtures/` belong to every lane. Change them only in a PR titled "contract change", and regenerate the fixtures in the same PR.
4. **Small PRs.** One task, one PR, one issue closed. Up to about 400 changed lines, not counting fixtures.
5. **Few dependencies.** Every new dependency needs a reason in the PR. Never add LiteLLM (its PyPI releases 1.82.7 and 1.82.8 were malicious, 24 March 2026).
6. **No real user data.** Seed data is synthetic. Never commit dumps, `.env` files or tokens.

## Branches, commits, PRs

- Branch from `main`: `<your-github-login>/<task-id>-<short-slug>`, for example `tejas38206/s1-a-01-openapi-routes`.
- Commits: [Conventional Commits](https://www.conventionalcommits.org/), e.g. `feat(discovery): list data-changing routes`. Types: `feat`, `fix`, `test`, `docs`, `refactor`, `chore`, `ci`, `perf`, `design`.
- PR title: the main commit message plus the task ID, e.g. `feat(discovery): list data-changing routes [S1-A-01]`.
- PR body: use the template. It **must** contain `Closes #<issue>`. CI fails without it, and the issue closes when the PR merges.
- Merge: squash merge after one approval from a reviewer **outside your lane** and a green CI. Never merge your own PR. Never push to `main`.

## Reporting a race bug you found in someone else's app

Do not open a public issue, here or there. Follow [SECURITY.md](SECURITY.md): report it privately to that project's maintainers and wait for a fix or an agreed date.

## Code of conduct

[CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) applies everywhere the project lives.
