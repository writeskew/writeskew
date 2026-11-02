# ADR-0004: Lanes build in parallel against shared contracts and fixtures

- **Status:** Accepted (2026-11-01, kickoff, task S0-C-01)
- **Date:** 2026-10-27
- **Contract changes at acceptance:** none. Contracts v0.1 (`src/writeskew/core/models.py`, `src/writeskew/core/interfaces.py`) and the fixtures in `tests/fixtures/` are accepted as they are.

## Context
Four people, five weeks, five parts that feed each other. A phase plan ("discovery first, then execution") leaves people waiting and lets only one person understand each part.

## Decision
We will split the work into **lanes with long-term owners**, and every sprint has **one goal that touches every lane**. Lanes do not wait for each other because they build against:

1. the Pydantic models in `src/writeskew/core/models.py` (the data that crosses a seam),
2. the protocols in `src/writeskew/core/interfaces.py` (the calls that cross a seam),
3. the fixtures in `tests/fixtures/`, made from the real bookshop app.

A lane that needs another lane's output uses the fixture or a fake until the real one merges. Integration happens on Thursdays (scrum/README.md).

| Lane | Owner | Buddy (reviewer) |
|---|---|---|
| A Discovery | Tejas | Rafi |
| B Sandbox, CI, RaceBench | Pawan | Tejas |
| C Execution and oracle | Rafi | Tejas |
| D Output and agents | Rafi | Pawan |
| E Experience (design, report UI, site, docs, demo) | Javeria | Pawan (code), Rafi (product) |

## Consequences
- A contract change needs approval from every affected lane (CODEOWNERS) and regenerated fixtures in the same PR.
- The held-out RaceBench set is written by Pawan only, in a private repo. Tejas and Rafi tune detection and must not see it before the S5 measurement.
