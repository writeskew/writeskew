# Reviewing a PR from another lane (10–20 minutes)

- [ ] The PR closes the right issue (`Closes #N`) and the title ends with the task ID
- [ ] Every acceptance criterion in the issue is met — check them one by one
- [ ] The check command from the issue passes (run it if CI does not cover it)
- [ ] Tests exist for the new behaviour and would fail without the change
- [ ] No contract change hidden inside (files under `src/writeskew/core/` or `tests/fixtures/`)
- [ ] Safety: no host ports, no outside network, no real data, no secrets
- [ ] You understand the change well enough to explain it at the standup. If not, ask in the PR — that question is the review.
