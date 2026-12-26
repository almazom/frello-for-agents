**English** &middot; [Русский](ru/integrations.md) &middot; [中文](zh/integrations.md)

# Integrations (30-Second Setup)

`frello mcp` runs a zero-dependency **stdio JSON-RPC 2.0** server over your local `.frello/state.db`. It exposes 8 minimal physics tools (`frello_next`, `frello_claim`, `frello_sub`, `frello_ver`, `frello_capsule`, `frello_status`, `frello_dead`, `frello_cas_get`) — zero hardcoded workflows. `frello_claim` and `frello_capsule` surface the latest submission (`submit_seq`, `sha256`, `summary`, `submitter`), and `frello_cas_get` lets verifiers inspect the actual proof blob before passing or failing.

> **Token note:** The `17.0×` benchmark measures CLI/in-process payloads. Over MCP, tool schemas add a fixed ~700–900 token one-time overhead to the system prompt (cached across turns).

## Claude Code / Cursor / OpenCode / Codex (`mcpServers`)

```json
{
  "mcpServers": {
    "frello": {
      "command": "frello",
      "args": ["mcp"]
    }
  }
}
```

## Optional `AGENTS.md` Snippet

Drop these 5 lines into any repo where 2+ agents work in parallel:

```text
Task coordination uses `frello` (local SQLite, no human board).
1. `frello_next` (or `frello next --ids`) to find ready work.
2. `frello_claim` -> read the compact CAPSULE v1.
3. On dead ends, call `frello_dead` so future agents skip it.
4. `frello_sub` with real proof; a DIFFERENT actor verifies via `frello_ver`.
```

> **CLI output contract:** On success, `frello` writes output (or JSON) to **stdout** with exit code `0`. On failure, `frello` writes the error envelope (`{"ok":false,"error":{...}}` with `--json`, or `ERR_* | hint:` in text mode) to **stderr** with exit code `1` (runtime/state) or `2` (usage/syntax).

## Verify the Server Manually

```bash
printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"initialize"}' \
  '{"jsonrpc":"2.0","id":2,"method":"tools/list"}' | frello mcp
```
