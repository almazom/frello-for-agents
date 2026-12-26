[English](../integrations.md) &middot; [Русский](../ru/integrations.md) &middot; **中文**

# 集成指南（30 秒接入）

`frello mcp` 基于本地 `.frello/state.db` 运行零额外依赖的 **stdio JSON-RPC 2.0** 服务，提供 7 个纯粹的物理原语工具：`frello_next`、`frello_claim`、`frello_sub`、`frello_ver`、`frello_capsule`、`frello_status`、`frello_dead`。

## Claude Code / Cursor / OpenCode / Codex（`mcpServers`）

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

## 可选 `AGENTS.md` 片段

```text
Task coordination uses `frello` (local SQLite, no human board).
1. `frello_next` (or `frello next --ids`) to find ready work.
2. `frello_claim` -> read the compact CAPSULE v1.
3. On dead ends, call `frello_dead` so future agents skip it.
4. `frello_sub` with real proof; a DIFFERENT actor verifies via `frello_ver`.
```

## 手动验证服务

```bash
printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"initialize"}' \
  '{"jsonrpc":"2.0","id":2,"method":"tools/list"}' | frello mcp
```
