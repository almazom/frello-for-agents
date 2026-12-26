[English](../integrations.md) &middot; **Русский** &middot; [中文](../zh/integrations.md)

# Интеграции (подключение за 30 секунд)

`frello mcp` запускает лёгкий **stdio JSON-RPC 2.0** сервер поверх локального `.frello/state.db` (ноль новых зависимостей). Доступно 8 инструментов чистой физики: `frello_next`, `frello_claim`, `frello_sub`, `frello_ver`, `frello_capsule`, `frello_status`, `frello_dead`, `frello_cas_get`. `frello_claim` и `frello_capsule` отдают данные последней сдачи (`submit_seq`, `sha256`, `summary`, `submitter`), а `frello_cas_get` позволяет верификатору прочитать само доказательство из CAS до вынесения вердикта.

> **Про токены:** замер `17.0×` относится к CLI/in-process обмену. В режиме MCP схемы 8 инструментов добавляют разовый фиксированный overhead (~700–900 токенов в системном промпте, кэшируется между шагами).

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

> **Контракт вывода CLI:** при успехе `frello` пишет результат (или JSON) в **stdout** с кодом `0`. При ошибке — конверт `{"ok":false,"error":{...}}` (с `--json`) или `ERR_* | hint:` в **stderr** с кодом `1` (ошибка состояния/выполнения) или `2` (синтаксис/аргументы).

## Ручная проверка сервера

```bash
printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"initialize"}' \
  '{"jsonrpc":"2.0","id":2,"method":"tools/list"}' | frello mcp
```
