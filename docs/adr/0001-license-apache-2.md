# ADR-0001: License is Apache-2.0

- **Status:** Accepted
- **Date:** 2026-10-27
- **Deciders:** Rafi (Product Owner), with the team

## Context
The PRD proposed Apache-2.0 and left MIT as an open question. writeskew is a developer tool that companies will run in CI, and it may later have paid parts (capacity module, hosted reports).

## Decision
We will license writeskew under Apache-2.0, with a NOTICE file.

## Options considered
| Option | For | Against |
|---|---|---|
| Apache-2.0 | Explicit patent grant and patent-retaliation clause; companies' legal teams know it; NOTICE keeps attribution | Longer; contributors must keep NOTICE |
| MIT | Shortest, most familiar | No patent grant |

## Consequences
- Every source file may carry the short Apache header; it is not required.
- Dependencies must be compatible (MIT, BSD, Apache, PSF). **k6 is AGPL-3.0**: the capacity module may run it as a separate binary or export scripts for it, but must never import or bundle it.
- interleave is MIT, so a v0.2 collaboration is compatible.
