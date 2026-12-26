# Epic 06: CLI `frello`, тонкий MCP, адаптеры и Open-Source релиз

**Родительский интент:** превратить `frello` в чистый, переносимый open-source инструмент, который ставится одной командой, работает с любыми AI-агентами (Claude Code, Kimi, DeepSeek, OpenCode, Codex) через CLI/MCP, и подключает внешнюю память или уведомления через плагины.

**Зависимости:** `< epic-03, < epic-04, < epic-05`.

---

## Целевое состояние

1. Полноценный CLI `frello` без внешних зависимостей (инициализация `.frello/` в корне любого репо, как `.git/`).
2. Сверхтонкий **MCP-сервер** (`frello mcp`) из 3 универсальных тулов, чтобы не тратить контекст на схемы.
3. Система хуков и **подключаемых адаптеров** (Markdown-архив по умолчанию, плюс опциональные плагины: OpenViking, Webhook, Delta Chat / Telegram).
4. Сборщик мусора (GC) и дистилляция закрытых интентов.
5. Полная готовность к публичному GitHub/PyPI-релизу: лицензия, бенчмарки экономии токенов, CI, гайды по подключению к популярным харнессам.

---

## Подзадачи (Work Items)

### `e6.t1` — Единый Unix-дружелюбный CLI (`frello`)
- **Поиск корня (`.git`-стиль):** поиск `.frello/` вверх по дереву директорий от `cwd` (переопределяется `FRELLO_DIR` / `--dir`), `frello init` идемпотентен и сразу создаёт `.frello/.gitignore` (игнорирует `state.db*`, `cas/`, `hooks.jsonl`, `alerts.txt`).
- **Чистые потоки и exit codes:** данные строго в `stdout`, все `ERR_*` в `stderr`; `SIGPIPE` в `SIG_DFL`; коды выхода: `0` (ok), `1` (доменная ошибка), `2` (синтаксис/CLI), `3` (пустая очередь).
- **Единые флаги и пайпы:** везде `--fence <N>` (а `#v<N>` только в Read-Only Capsule DSL); `frello next --ids` / `-q` выводит 1 `node_id` на строку; `frello exec -` (атомарно по умолчанию), `frello sub --file -`, `frello seed -` читают `stdin`; `FRELLO_ACTOR` задаёт актора по умолчанию.
- **Диагностика и бэкап:**
  - `frello doctor [--json]` — проверяет `PRAGMA quick_check`, размер WAL, истёкшие аренды, pending/DLQ в `outbox`, % квоты CAS, целостность `cas_blobs` и `trusted.json`.
  - `frello backup <path>` (через SQLite online backup API) и `frello events export --jsonl`.
  - `frello --version` и `frello init --print-agents`.
- Основные команды: `seed`, `next`, `claim`, `hb`, `yield`, `sub`, `ver`, `dead`, `ask`, `answer`, `exec`, `outbox`, `trust`, `backup`, `doctor`.

### `e6.t2` — Сверхтонкий MCP-сервер (`frello mcp`, Phase 3 / v0.2)
- Реализуется на чистом stdlib (`stdin/stdout` JSON-RPC 2.0, ~80 строк, 0 внешних пакетов) с **3 тулами**:
  - `frello_read(op: "next"|"capsule"|"status", id?, role?, limit?, cursor?, max_tokens?)`
  - `frello_mutate(jsonl_lines, atomic=true)` — возвращает `isError: true` с единым JSON-конвертом при `ERR_*`.
  - `frello_evidence(node_id, fence, content_or_path, kind, summary)`

### `e6.t3` — Безопасные плагины/хуки, Outbox DLQ, CAS Eviction и Soft-GC
- **Защита от RCE при `git clone`:** хуки из `.frello/config.toml` **не запускаются**, пока пользователь не выполнит `frello trust` (или не вынесет их в `~/.config/frello/config.toml`). События до `trust` остаются в `outbox` в статусе `pending`.
- **Outbox с ретраями и DLQ:** экспоненциальный backoff (`max_attempts = 5`, `hook_timeout_sec = 10` с `killpg`), при переходе в `dead_letter` для `on_human_choice` пишется аварийный фоллбэк в `.frello/alerts.txt` + `stderr`. Логи хуков пишутся в структурированный `.frello/hooks.jsonl` с ротацией.
- **CAS LRU Eviction + Soft-GC:** при заполнении CAS > 85% от `max_total_bytes` удаляются старые блобы `archived`-узлов (пинятся `dead_paths.evidence_sha` и активные узлы). Закрытые узлы переводятся событием `gc_prune` в `archived`.

### `e6.t4` — Open-Source упаковка, бенчмарки и CI
- Подготовить публичный репозиторий:
  - `LICENSE` (MIT или Apache-2.0), `CONTRIBUTING.md`, `AGENTS.md` (готовый системный промпт-инструкция для агентов, как пользоваться `frello`).
  - Упаковка для `pipx install frello` / `uv tool install frello` (и/или Homebrew tap).
  - **Скрипт бенчмарка (`benchmarks/token_savings.py`)**: честный замер токенов `frello DSL` vs `GitHub Issues JSON` vs `Jira JSON` на реальном сценарии из 5 эпиков (результаты прямо в `README.md`).
  - GitHub Actions CI: unit-тесты, стресс-тест конкурентных аренд (20 параллельных воркеров), проверка round-trip парсера.

### `e6.t5` — Боевой Dogfooding-прогон
- Прогнать `frello` на разработке самого `frello` (или реального OSS-проекта) от `frello seed` через `scout` → `5 эпиков` → параллельных воркеров → `AutoVerifier` → дистилляцию.
- Замерить средний размер капсулы, процент ошибок DSL у разных моделей и количество срабатываний `stale`.

---

## Контракт конфигурации `.frello/config.toml` и плагинов (Wave 3)

```toml
[core]
allow_autoverify = false        # P0: по умолчанию выключено; включается с явным allowed_cmds
autoverify_timeout_sec = 60
max_capsule_tokens = 250
default_lease_sec = 900

[autoverify]
allowed_cmds = [["pytest"], ["python3", "-m", "unittest"]]

[cas]
max_artifact_bytes = 10485760   # 10 MB на артефакт
max_total_bytes = 524288000     # 500 MB квота CAS

[hooks]
# Вызывается при переходе root intent в sealed (stdin = JSON/DSL дистиллят)
on_intent_sealed = [".frello/adapters/markdown_lessons.py"]
# Вызывается при срабатывании E:human_choice (stdin = 3-строчный пульс)
on_human_choice = ["echo"]
# Опционально: сброс каждого X:dead во внешнюю память
on_dead_path = []
```

### Контракт внешнего адаптера (Plugin Interface, UTF-8 JSON в `stdin`)
- Единый JSON-формат для всех хуков (`on_intent_sealed`, `on_human_choice`, `on_dead_path`):
  `{"schema_ver":1,"delivery_id":"uuid","event":"...","intent_id":"...","pulse_lines":["..."],"dsl_summary":"...","dead_paths":[...],"artifacts":[...]}` (массивы ограничены 20 элементами).
- Exit code `0` = доставлено; ненулевой код или таймаут (`hook_timeout_sec = 10`) планирует экспоненциальный ретрай в `outbox` и пишет в `.frello/hooks.jsonl`.

### Шаблон `AGENTS.md` для OSS-репозиториев
В поставку `frello init --print-agents` входит готовый сниппет (~90 токенов):
```text
Task tracking uses `frello` (no human board).
1. Run `frello next --caps <your_caps>` to find ready work.
2. Run `frello claim <id> --actor <your_id>` -> read the 200-tok capsule.
3. On failure, log `frello dead <id> --approach "..." --reason "..."`.
4. Submit proof: `frello sub <id> --fence <N> --file <log_or_diff> --summary "..."`.
Never mark your own work verified.
```

---

## Целевые SLO и критерии приёмки (`done_when`)

```yaml
done_when:
  - SLO: `claim` / `next` p99 < 50ms, доля `SQLITE_BUSY` < 0.1%, доставка outbox < 5s
  - `frello init` + полный цикл (seed -> claim -> sub -> ver) работают без внешних зависимостей
  - `frello doctor --json` проверяет WAL, outbox DLQ, CAS квоту и целостность cas_blobs
  - бенчмарк показывает >= 4x экономию токенов на чтении графа по сравнению с классическим JSON
  - CI прогоняет fuzzing, конкурентный тест 20 воркеров и chaos-тест (SIGKILL mid-CAS)
```

## Условие отмены (`kill_test`)

Если MCP-обёртка в конкретных харнессах добавляет лишнюю задержку или проблемы с подключением — оставить основным и единственным рекомендуемым интерфейсом **CLI (`frello`)**, который агенты вызывают через bash (как `git` или `gh`).
