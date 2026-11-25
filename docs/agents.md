# For AI agents

An AI coding agent writes a handler, runs the tests, and moves on. The tests send one request at a time, so a race in the new handler passes. writeskew gives the agent an MCP server and a skill to test its own changes under requests at the same moment and prove each fix against real PostgreSQL.

## The loop

1. **Scan (`writeskew_scan`)**: after writing or editing a route that changes data, scan the app (or pass `routes=["POST /checkout"]` to scope to touched routes).
2. **Inspect (`writeskew_get_finding`)**: for each finding, read the timeline, the read and write lines, the normalized difference, and Lane E's fix advice.
3. **Fix**: apply the fix for that bug class in application code and models.
4. **Verify (`writeskew_verify`)**: rerun the target 50 times in the sandbox. Stop only when every finding reaches **Fix verified** (`0 of 50 bursts`).

## Setup for Claude Code

Register the writeskew MCP server for your project:

```bash
claude mcp add writeskew -- writeskew mcp
```

When running directly from a local clone instead of a global `writeskew` install:

```bash
claude mcp add writeskew -- uv run --directory /path/to/writeskew writeskew mcp
```

Or check a team-shared `.mcp.json` into your project root:

```json
{
  "mcpServers": {
    "writeskew": {
      "command": "writeskew",
      "args": ["mcp"]
    }
  }
}
```

### Install the skill

Copy [`skills/writeskew/SKILL.md`](../skills/writeskew/SKILL.md) into your project's `.claude/skills/writeskew/SKILL.md` (or `~/.claude/skills/writeskew/SKILL.md`) so Claude Code knows when to call each tool, how to interpret `reproduced` vs `suspected` vs `fix_verified`, and how to fix each of the four bug classes without guessing.

## Setup for Cursor

Add writeskew to `.cursor/mcp.json` in your repository root (or `~/.cursor/mcp.json` globally):

```json
{
  "mcpServers": {
    "writeskew": {
      "command": "writeskew",
      "args": ["mcp"]
    }
  }
}
```

If running from a cloned repository with `uv`, set `"command": "uv"` and `"args": ["run", "--directory", "/path/to/writeskew", "writeskew", "mcp"]`.

## The tools

`writeskew mcp` starts the MCP server on stdio (`writeskew[mcp]` optional extra). All four tools return compact JSON:

| Tool | Input | Typical cost | Returns |
|---|---|---|---|
| `writeskew_scan` | `path`, optional `routes` or `changed` | ~20–90 s (`~10–15 s` with `routes`) | Findings with evidence level, class, route, rate, and headline |
| `writeskew_list_findings` | none | <0.1 s | Finding IDs, routes, classes, levels, and `exit_code` |
| `writeskew_get_finding` | finding ID (`WS-001`) | <0.1 s | Timeline, `read_site`/`write_site`, differences, and Lane E fix advice |
| `writeskew_verify` | finding ID (`WS-001`) | ~15–45 s | `fix_verified` (`0 of 50 bursts`), or `reproduced` with the new rate |

Every scan and verification burst runs inside writeskew's Docker Compose sandbox with egress blocked and synthetic data only. See [Safety](safety.md) and [Reading a finding](reading-a-finding.md).

## Recorded agent loop on the RaceBench bookshop

Session recorded on 24 November 2026 against an isolated copy of `racebench/apps/bookshop/planted` over `writeskew mcp` stdio transport:

- **Prompt:** `"check this app for race conditions and fix what you find"`
- **Human interventions:** `0`
- **Total wall-clock time:** `104.27 s`
- **Outcome:** All 3 planted bugs (`limit_overrun`, `duplicate_creation`, `lost_update`) reproduced, fixed, and proved **`fix_verified` (`0 of 50 bursts`)**.

```text
# 1. Initial scan (55.01 s, including sandbox build & startup)
-> writeskew_scan(path=".../bookshop-agent-loop/planted")
<- {"app":"planted","exit_code":1,"duration_s":3.244,"routes_total":6,"routes_changing_data":4,"targets":3,
    "findings":[
      {"id":"WS-001","route":"POST /checkout","bug_class":"limit_overrun","level":"reproduced","rate":"2 of 2 bursts","headline":"books.stock = 1, 2 requests at once. One at a time: 1 row in orders. At once: 2 rows."},
      {"id":"WS-002","route":"POST /signup","bug_class":"duplicate_creation","level":"reproduced","rate":"2 of 2 bursts","headline":"20 requests at once. One at a time: 51 rows in users. At once: 52 rows."},
      {"id":"WS-003","route":"POST /wallet/deposit","bug_class":"lost_update","level":"reproduced","rate":"2 of 2 bursts","headline":"20 requests at once. One at a time: wallets.balance.sum = 5020. At once: 5002."}
    ],"passed":[],"nondeterministic":[],"skipped":{}}

# 2. List & inspect findings (<0.1 s each)
-> writeskew_list_findings()
-> writeskew_get_finding(id="WS-001")
<- read_site="app/checkout.py:23", write_site="app/checkout.py:29", difference="orders.count: one at a time 1, at once 2",
   fix="Add FOR UPDATE to the read at line 23 (.with_for_update())."
-> writeskew_get_finding(id="WS-002")
<- read_site="app/signup.py:21", write_site="app/signup.py:25", difference="users.email.dupes: one at a time 0, at once 1",
   fix="Add a unique constraint on users.email. Catch that error and answer 409 Conflict."
-> writeskew_get_finding(id="WS-003")
<- read_site="app/wallet.py:22", write_site="app/wallet.py:27", difference="wallets.balance.sum: one at a time 5020, at once 5002",
   fix="Write balance = balance + amount in the save, not a value worked out in Python."

# 3. Autonomous code fixes applied (0 human edits)
- app/checkout.py: `db.get(Book, body.book_id, with_for_update=True)`
- app/models.py + app/init_db.py + app/signup.py: unique index on `users.email` + `IntegrityError` -> HTTP 409
- app/wallet.py: `UPDATE wallets SET balance = balance + :amount WHERE user_id = :uid RETURNING balance`

# 4. Verify each finding with 50 bursts against PostgreSQL
-> writeskew_verify(id="WS-001")   [16.17 s]
<- {"id":"WS-001","route":"POST /checkout","bug_class":"limit_overrun","level":"fix_verified","fix_verified":true,"rate":"0 of 50 bursts","violations":0,"bursts":50,...}
-> writeskew_verify(id="WS-002")   [16.27 s]
<- {"id":"WS-002","route":"POST /signup","bug_class":"duplicate_creation","level":"fix_verified","fix_verified":true,"rate":"0 of 50 bursts","violations":0,"bursts":50,...}
-> writeskew_verify(id="WS-003")   [16.07 s]
<- {"id":"WS-003","route":"POST /wallet/deposit","bug_class":"lost_update","level":"fix_verified","fix_verified":true,"rate":"0 of 50 bursts","violations":0,"bursts":50,...}

# 5. Final check
-> writeskew_list_findings()       [0.0 s]
<- {"app":"planted","exit_code":0,"findings":[
     {"id":"WS-001","route":"POST /checkout","bug_class":"limit_overrun","level":"fix_verified","rate":"0 of 50 bursts",...},
     {"id":"WS-002","route":"POST /signup","bug_class":"duplicate_creation","level":"fix_verified","rate":"0 of 50 bursts",...},
     {"id":"WS-003","route":"POST /wallet/deposit","bug_class":"lost_update","level":"fix_verified","rate":"0 of 50 bursts",...}
   ]}
```

## Working on writeskew itself with an agent

Contributors who use an AI coding agent on this repository: the agent's instructions are in [AGENTS.md](../AGENTS.md).
