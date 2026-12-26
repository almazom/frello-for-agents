[English](../README.md) &middot; **Русский** &middot; [中文](../zh/README.md)

# Плагины frello

Официальная экосистема плагинов для **`frello for agents`**. Ядро остаётся крошечным однофайловым Rust-бинарем (`1.7 MB`), а интеграции с конкретными харнесами живут здесь отдельными модулями.

## Доступные плагины

- **[`dsh-frello`](../dsh-frello/README.md)** — официальный плагин для **DeepSeek Harness (DSH)** (`@almazom/dsh-frello`). Поднимает защищённый HTTP-контур `/dsh-frello/v1/*` (`health`, `status`, `queue`, `seed`, `archive`) со строгим allowlist, auth-гейтом и изоляцией `execFile`. Проверено на DSH `0.3.0-rc.3`.

## Как добавить свой плагин
Размещай плагин в `plugins/<harness>-frello/`: без личных путей и секретов, с собственными тестами и коротким `README.md` (установка и откат).

Для подключения по stdio MCP (Claude Code, Cursor, OpenCode, Codex) см. [`docs/ru/integrations.md`](../../docs/ru/integrations.md).
