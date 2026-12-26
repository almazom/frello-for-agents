[English](../integrations.md) &middot; [Русский](../ru/integrations.md) &middot; **中文**

# 集成指南（30 秒接入）

`frello mcp` 基于本地 `.frello/state.db` 运行零额外依赖的 **stdio JSON-RPC 2.0** 服务，提供 8 个纯粹的物理原语工具：`frello_next`、`frello_claim`、`frello_sub`、`frello_ver`、`frello_capsule`、`frello_status`、`frello_dead`、`frello_cas_get`。`frello_claim` 与 `frello_capsule` 会返回最新提交的 `submit_seq`、`sha256`、`summary` 和 `submitter`，验证者可通过 `frello_cas_get` 直接读取 CAS 证据正文后再给出结论。

> **关于 Token 统计：** `17.0×` 基准衡量的是 CLI/进程内载荷。在 MCP 模式下，8 个工具的 JSON Schema 会为系统提示增加约 700–900 Token 的一次性固定开销（可在多轮间命中缓存）。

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

> **CLI 输出约定：** 成功时 `frello` 将结果（或 JSON）写入 **stdout**，退出码 `0`。失败时将错误信封（`--json` 下为 `{"ok":false,"error":{...}}`，文本模式下为 `ERR_* | hint:`）写入 **stderr**，退出码 `1`（状态/运行错误）或 `2`（参数/语法错误）。

## 手动验证服务

```bash
printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"initialize"}' \
  '{"jsonrpc":"2.0","id":2,"method":"tools/list"}' | frello mcp
```
