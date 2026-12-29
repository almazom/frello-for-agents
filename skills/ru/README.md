[English](../README.md) &middot; **Русский** &middot; [中文](../zh/README.md)

# Скиллы для агентов (`skills/`)

Публичный каталог скиллов (формат `SKILL.md`) для **`frello for agents`**. Сами файлы `SKILL.md` ведутся **строго на английском языке** — для максимального качества извлечения и совместимости во всех AI-харнесах (Claude Code, OpenCode, Codex, Cursor, Kimi).

## Доступные скиллы

- **[`frello-expert`](../frello-expert/SKILL.md)** *(EN)* — проверенный операционный справочник по `frello v1.1.3`: синтаксис CLI и JSONL IR, жизненный цикл узлов и автозапечатывание эпиков, независимая проверка, формат `CAPSULE v1`, `frello mcp`, коды ошибок и 3-волновой процесс без остановок.

## Установка

Создай симлинк или скопируй папку `skills/frello-expert` в директорию скиллов твоего харнеса:

```bash
ln -s /path/to/frello-for-agents/skills/frello-expert ~/.agents/skills/frello-expert
```
