<!-- Title: Conventional Commit + task ID + Jira key, e.g.  feat(discovery): map OpenAPI routes [S1-A-01] SKEW-5
     The Jira key is SKEW-<GitHub issue number of the task>. -->

Closes #<!-- issue number of the task -->

**Task:** <!-- S1-A-01 -->  ·  **Lane:** <!-- A / B / C / D / E -->  ·  **Jira:** <!-- SKEW-5 -->

## What changed
<!-- 2–5 bullets. What a reviewer from another lane needs to know. -->

## How I checked it
<!-- Commands you ran and what they showed. Paste `make check` result. -->

## Definition of Done
- [ ] Acceptance criteria in the issue are met (each one ticked in the issue or listed here)
- [ ] `make check` passes locally
- [ ] Tests added or changed for the new behaviour
- [ ] No contract change, **or** title says "contract change" and fixtures are regenerated
- [ ] RaceBench clean twins still give 0 findings (from S1-D-01 on: `writeskew scan racebench/apps/bookshop/clean`)
- [ ] CHANGELOG.md has a line under "Unreleased" (skip for docs-only)
- [ ] Reviewer from another lane requested

## Notes for the next task
<!-- Anything the next person in the calendar must know. Delete if none. -->
