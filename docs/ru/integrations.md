[English](../integrations.md) &middot; **Русский** &middot; [中文](../zh/integrations.md)

# Интеграции (подключение за 30 секунд)

`frello mcp` запускает лёгкий **stdio JSON-RPC 2.0** сервер поверх локального `.frello/state.db` (ноль новых зависимостей). Доступно 7 инструментов чистой физики: `frello_next`, `frello_claim`, `frello_sub`, `frello_ver`, `frello_capsule`, `frello_status`, `frello_dead`.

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

## Короткий сниппет для `AGENTS.md`

```text
Task coordination uses `frello` (local SQLite, no human board).
1. `frello_next` (or `frello next --ids`) to find ready work.
2. `frello_claim` -> read the compact CAPSULE v1.
3. On dead ends, call `frello_dead` so future agents skip it.
4. `frello_sub` with real proof; a DIFFERENT actor verifies via `frello_ver`.
```

## Ручная проверка сервера

```bash
printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"initialize"}' \
  '{"jsonrpc":"2.0","id":2,"method":"tools/list"}' | frello mcp
```
