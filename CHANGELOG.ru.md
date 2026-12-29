[English](CHANGELOG.md) &middot; **Русский** &middot; [中文](CHANGELOG.zh.md)

# История изменений — frello

## 1.1.3 (2026-12-29) — патч полевой эргономики (подсказка `ERR_STALE_FENCE` и симлинки/относительный `repo_root`)

**Канал:** stable · **Тег:** `v1.1.3`

### Простым языком
Исправили две реальные шероховатости CLI, найденные при боевой работе во флоте (`frello-expert`): `ERR_STALE_FENCE` больше не советует несуществующий флаг `--reenter`, а относительные и симлинковые пути репозитория больше не вызывают ложный `ERR_PATH_OUTSIDE_REPO` (внешние симлинки-побеги по-прежнему блокируются).

### Технически
- **Подсказка (`src/errors.rs`, `src/frello/errors.py`):** `ERR_STALE_FENCE` теперь указывает реальную команду `frello claim <id> --actor <same_holder> --ttl 3600`.
- **Path jail (`src/main.rs`, `src/cas.rs`):** канонизация `fdir` до `.parent()` и fallback на `current_dir()` при пустом родителе.
- **Тесты (`src/main.rs`):** добавлены `test_v113_stale_fence_hint_accurate` и `test_v113_cas_repo_root_handles_symlink_and_empty_parent`.

### Проверка
- [x] `cargo test --release` — 26/26 OK за 0.11s, 0 warnings
- [x] Релизный бинарь (`1.7M`) установлен в `~/.local/bin/frello`
- [x] Эпик `e10_1` автоматически запечатан в `.frello-v113`

---

## 1.1.2 (2026-12-26) — защита под конкурентностью (whitelist ролей, положительный матч, проверка `doctor`)

**Канал:** stable · **Тег:** `v1.1.2`

### Простым языком
Закрыли реальный livelock, пойманный в многопроцессном тесте (6 воркеров + 1 верификатор): `claim --role` теперь валидирует и канонизирует `work|worker` и `verify|verifier`, `evaluate_state` использует строгое положительное совпадение (`= 'work'`), `frello doctor` сам ловит рассинхрон `computed_state` и неизвестные `lease_kind`, а контракт `stdout`/`stderr`/коды возврата явно описан.

### Технически
- **Роли (`src/leases.rs`):** `canonical_lease_kind()` отклоняет неизвестные значения (`ERR_DSL_SYNTAX`) и приводит `worker -> work`, `verifier -> verify`.
- **Машина состояний (`src/db.rs`):** `lease_kind != 'verify'` заменён на `COALESCE(json_extract(payload, '$.args.lease_kind'), 'work') = 'work'`.
- **Doctor (`src/main.rs`):** проверяет `unknown_lease_kinds` и сверяет каждый `nodes.computed_state` с `evaluate_state()` (`state_mismatches`).
- **Контракт (`docs/{,ru/,zh/}integrations.md`, `--help`):** зафиксирован формат `stdout + rc=0` vs `stderr + rc=1/2`.

### Проверка
- [x] `cargo test --release` — 24/24 OK
- [x] Многопроцессный тест (6 воркеров + 1 верификатор на одном WAL DB): все задачи `sealed`, `frello doctor --json` → `ok: true`
- [x] Интент `i9` (`v112.e1`–`v112.e4`) запечатан в `.frello/state.db`

---

## 1.1.1 (2026-12-26) — патч целостности проверки (чтение доказательств в MCP, `ver --auto`, приоритет тупиков)

**Канал:** stable · **Тег:** `v1.1.1`

### Простым языком
Закрыли все 5 багов из внешнего ревью: верификатор в MCP теперь видит метаданные сдачи и читает само доказательство через `frello_cas_get`, `ver --auto` реально читает `allow_autoverify` из `.frello/config.toml` и запрещает авто-`pass` без предиката, тупики в капсуле идут выше `DEPS` (с честным подсчётом кириллицы), а команды Quickstart из README проходят копипастом без ошибок.

### Технически
- **MCP (`src/mcp.rs`, `src/db.rs`, `src/capsule.rs`):** `latest_submission()` отдаётся в `frello_claim` и в `CAPSULE v1` (`--- PROOF ---`); добавлен 8-й инструмент `frello_cas_get(sha256, max_bytes)`.
- **Автопроверка (`src/main.rs`, `src/verifier.rs`):** `read_allow_autoverify()` парсит `.frello/config.toml`; `run_predicates()` на пустом предикате возвращает `fail` (`empty_predicate_requires_manual_verify`).
- **Капсула (`src/capsule.rs`):** `--- DEAD PATHS ---` резервируется до `--- DEPS ---`; `estimate_tokens()` считает кириллицу по символам, а не по сырым UTF-8 байтам.
- **Документация (`README*.md`, `docs/{,ru/,zh/}integrations.md`):** добавлен `--actor worker-1` в `frello sub` Quickstart, честно описаны граница доверия `--actor` и overhead схем MCP.

### Проверка
- [x] `cargo test --release` — 23/23 OK (5 новых регрессионных тестов на все находки), 0 warnings
- [x] Команды Quickstart прогнаны дословно в чистой папке (`sealed`)
- [x] Интент `i8` (`v111.e1`–`v111.e5`) запечатан в `.frello/state.db`

---

## 1.1.0 (2026-12-26) — встроенный `frello mcp`, релизные бинари macOS/Linux и рецепты интеграции

**Канал:** stable · **Тег:** `v1.1.0`

### Простым языком
Добавили встроенный **MCP-сервер** (`frello mcp`, ноль новых зависимостей, `stdio` JSON-RPC 2.0) — Claude Code, Cursor, OpenCode и Codex подключаются за 30 секунд. Плюс автосборка бинарей для **macOS и Linux** с `SHA256SUMS.txt` и трилингвальные рецепты (`EN` / `RU` / `ZH`).

### Технически
- **MCP (`src/mcp.rs`, `src/main.rs`):** 7 минимальных инструментов физики (`frello_next`, `frello_claim`, `frello_sub`, `frello_ver`, `frello_capsule`, `frello_status`, `frello_dead`).
- **Release CI (`.github/workflows/release.yml`):** сборка `aarch64-apple-darwin` и `x86_64-unknown-linux-gnu` + `SHA256SUMS.txt` на тегах `v*`.
- **Документация (`docs/integrations.md`, `docs/ru/`, `docs/zh/`):** готовые сниппеты подключения за 30 секунд.

### Проверка
- [x] `cargo test --release` — 18/18 OK (включая `test_v11_mcp_full_lifecycle`), 0 warnings
- [x] Живой внешний прогон `frello mcp` по pipe (2 воркера + 1 верификатор) прошёл без сбоев
- [x] Все 4 задачи `i7` (`v11.e1`–`v11.e4`) закрыты через сам `frello` (`sealed=5`)

### Известные ограничения
- `frello mcp` работает поверх локального `.frello/state.db` через `stdio` (без HTTP/SSE).

---

## 1.0.0 (2026-12-26) — стабильный релиз на Rust, ребрендинг frello for agents и единый маскот

**Канал:** stable · **Тег:** `v1.0.0`

### Простым языком
Первый стабильный релиз **`frello for agents` `v1.0.0`** (однофайловый Rust-движок `1.6 MB`, старт `~2.6 ms`). Включает все 10 P0-фиксов Kimi 3.1 Pro, постчеловеческие Unix-примитивы (`events --since-seq`, `cas put/get`, `disjoint_actors`, `predicate_hash`), KV-кэш `CAPSULE v1` с `@UTC`-якорями, трилингвальную документацию (`EN` / `RU` / `ZH`), финальный логотип Вариант A и единого кораллового циклопа `#E86A68` во всех иллюстрациях.

### Технически
- **Движок (`src/*.rs`):** перевод `1.0.0-alpha.3` → `1.0.0` (включая разделитель `--- STATE ---` после `--- PARENT ---`).
- **Бренд и доки:** переименование репозитория в `almazom/frello-for-agents`, логотип Вариант A (`light` + `dark` SVG), все 6 иллюстраций `cyclops-*` приведены к единому кораллу `#E86A68`, полная трилингвальность корня и `docs/`.

### Проверка
- [x] `cargo test --release` — 17/17 OK (0 warnings)
- [x] `cargo build --release` — бинарь `1.6 MB` (`aarch64-apple-darwin`)
- [x] 24/24 `.md`-файлов проверены (0 битых ссылок)

### Известные ограничения
- Готовый бинарь в релизе собран под `aarch64-apple-darwin`; под Linux сборка из исходников через `cargo build --release`.

---

## 1.0.0-alpha.3 (2026-12-26) — KV-кэш префикс CAPSULE v1, @UTC-якоря и сжатый регистр агентов

**Канал:** alpha · **Сборка:** 3 · **Тег:** `v1.0.0-alpha.3`

### Простым языком
По итогам 3 волн **`posthuman-linguist-expert`** обновили формат `CAPSULE v1`: неизменная часть задачи теперь всегда идёт сверху (отлично ложится в KV-кэш), срок аренды пишется как абсолютное время UTC `@MM-DDTHH:MMZ` вместо `+14m`, а внутри `X:dead(...)` убрали коллизию с `->`. Параллельно сжали внешний скилл `agent-communication-style` с `252` строк (`17.4 KB`) до `49` (`2.8 KB`, экономия **`83.7%`** на каждой загрузке), сохранив полный архив в `agentic-language`.

### Технически
- **CAPSULE v1 (`src/capsule.rs`, `src/db.rs`, `docs/capsule-dsl.md`):** порядок `KNOWN:` (`N: K: G: P: C: KTEST: PARENT`) → `DELTA:` (`S: L: B: DEPS DEAD PATHS`), `(est: N tok)` перенесён в футер `=== END CAPSULE ===`; чистая функция `format_utc_anchor(ms)` без зависимостей; `X:dead(approach: reason@sha:8hex)`.
- **Тесты (`src/main.rs`):** добавлен `test_a3_capsule_known_prefix_stable_and_utc_anchor` (проверяет байт-в-байт идентичность верхнего префикса при захвате аренды).

### Проверка
- [x] `cargo test --release` — 17/17 OK (0 warnings)
- [x] Все 3 задачи `i6` (`l1.frello`, `l1.skills`, `l1.rel`) закрыты через сам `frello` (`sealed=4`)

### Известные ограничения
- Это `alpha.3` сборка на Rust (`aarch64-apple-darwin`); следующий шаг — Linux кросс-сборка и переход в `beta.1`.

---

## 1.0.0-alpha.2 (2026-12-26) — постчеловеческие Unix-примитивы и зачистка утечек

**Канал:** alpha · **Сборка:** 2 · **Тег:** `v1.0.0-alpha.2`

### Простым языком
Убрали из ядра `frello` последние человеческие подпорки и добавили чистые Unix-примитивы для свободных агентов: задачи больше не получают навязанный ручной `judge("verified")`, никто не может обойти проверку аренды через роль `runner`, а внешние инструменты (`code-review`, `auto-commit`, OpenViking) стыкуются снаружи через поток `events --since-seq` и пайпы `cas put/get`.

### Технически
- **Зачистка утечек (`planner.rs`, `leases.rs`, `db.rs`):** убран дефолт `judge("verified")` в `seed_node()`, `ERR_MISSING_KILL_TEST` больше не блокирует создание эпиков, `ask_human` принимает свободную непустую категорию, убран обход `actor_role == "runner"`, убраны захардкоженные английские `pulse_lines` из `outbox`.
- **Unix-примитивы (`main.rs`):** `frello events --since-seq <N> [--op <csv>] [--limit <M>]` (NDJSON `ORDER BY seq ASC`), `frello cas put` / `frello cas get <sha256>`, `--max-tok` у `claim`, полный 64-символьный `sha256` у `sub`, единый `--json`.
- **Чистые инварианты (`leases.rs`, `verifier.rs`):** `disjoint_actors`, `predicate_hash`, `--base-ref <rev>` для `diff<N`, опциональный `--commit-sha <sha>`.

### Проверка
- [x] `cargo test --release` — 16/16 OK (0 warnings)
- [x] Все 4 задачи `i5` (`a2.e1`–`a2.e4`) закрыты через сам `frello` (`sealed=5`)

### Известные ограничения
- Сборка `alpha.2` на Rust (`aarch64-apple-darwin`); кросс-сборка Linux и переход в `beta.1` запланированы далее.

---

## 1.0.0-alpha.1 (2026-12-26) — однофайловый Rust-движок и все 10 P0-фиксов Kimi 3.1 Pro

**Канал:** alpha · **Сборка:** 1 · **Тег:** `v1.0.0-alpha.1`

### Простым языком
Первая альфа однофайлового движка `frello` на Rust (`1.6 MB`, старт за `~2.6 ms` вместо `~34 ms` на Python). Закрыты все **10 критических (P0) замечаний** от внешнего аудита Kimi 3.1 Pro.

### Проверка
- [x] `cargo test --release` — 13/13 OK (все 10 regression-тестов Kimi + 20-поточная гонка `claim`), 0 warnings
- [x] Полная совместимость с живой БД Python `v0.1.3`

---

## 0.1.3 (2026-12-26) — владение арендой, лимит stdin и CI

**Канал:** stable · **Тег:** `v0.1.3`

### Простым языком
Усилена Python-версия после аудита `v0.1.2`: ограничен `sub --file -`, запрещено продление чужой аренды, учтены новые файлы в `diff<NL`, добавлен `--idemp` и прогон бенчмарков в CI.

### Проверка
- [x] `python3 -m unittest discover -s tests -v` — 23/23 OK

---

## 0.1.2 (2026-12-26) — целостность replay и блокировка проверки

**Канал:** stable · **Тег:** `v0.1.2`

### Простым языком
Полная запись `seed --task` в журнал событий, защита от симлинков до `resolve()`, прямые команды `supersede` и `abandon`, фильтр поддерева в `status <id>`.

---

## 0.1.1 (2026-12-26) — закрытие P0, авто-свёртка и бенчмарки

**Канал:** stable · **Тег:** `v0.1.1`

### Простым языком
Закрыты все 10 замечаний первого аудита, добавлено автоматическое закрытие эпиков/интентов и воспроизводимый бенчмарк без внешних ключей (`17.0×` экономии токенов).

---

## 0.1.0 (2026-12-26) — первый публичный релиз

**Канал:** stable · **Тег:** `v0.1.0`

### Простым языком
Первый публичный релиз `frello` — сверхлёгкого трекера задач для AI-агентов.
