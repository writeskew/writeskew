---
description: Do today's planned writeskew task for a team member (finds it, builds it, opens the PR that closes the issue)
argument-hint: <your name, e.g. Tejas>
allowed-tools: Bash(uv run python scripts/scrum.py:*)
---

The member says: "I am $ARGUMENTS. Do today's task."

If `$ARGUMENTS` is empty, ask who they are before doing anything.

Follow the "daily workflow" in AGENTS.md exactly, steps 1 to 9. Start with:

!`uv run python scripts/scrum.py today --member "$ARGUMENTS" 2>&1 | head -150`
