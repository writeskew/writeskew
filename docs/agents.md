# For AI agents

An AI coding agent writes a handler, runs the tests, and moves on. The tests send one request at a time, so a race in the new handler passes. writeskew gives the agent a way to check its own change under requests at the same moment, and to prove its fix.

!!! warning "Not built yet"
    The MCP server is planned for v0.1 and is being built in task S4-D-01; the Claude Code skill follows in S4-D-02. Today `writeskew mcp` prints a note and exits. This page shows what the tools will do.

## The loop

1. The agent changes a route.
2. It calls `writeskew_scan` on the changed routes.
3. For each finding, it calls `writeskew_get_finding`: the timeline, the read and write lines, the difference, and a suggested fix.
4. It applies a fix and calls `writeskew_verify`. The answer is **Fix verified** (0 violations in 50 bursts) or still **Reproduced**, with the new rate.

## The tools

`writeskew mcp` starts an MCP server on stdio. It offers the same calls as the CLI:

| Tool | Input | Returns |
|---|---|---|
| `writeskew_scan` | a path, and routes or `changed` | Findings with their evidence, class, route and summary |
| `writeskew_list_findings` | nothing | Finding IDs and their evidence |
| `writeskew_get_finding` | a finding ID | The timeline, the read and write lines, the difference, a suggested fix |
| `writeskew_verify` | a finding ID | Fix verified, or still Reproduced with the new rate |

The agent gets the same safety as you: every burst runs in the sandbox, against the sandbox database. See [Safety](safety.md).

## Working on writeskew itself with an agent

Contributors who use an AI coding agent on this repository: the agent's instructions are in [AGENTS.md](../AGENTS.md).
