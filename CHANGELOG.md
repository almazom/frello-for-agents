# Changelog — frello

## 1.0.0-alpha.3 (2026-12-26) — KV-cache CAPSULE v1 prefix, @UTC anchors & slim agent register

**Channel:** alpha · **Build:** 3 · **Tag:** `v1.0.0-alpha.3`

### Простым языком
По итогам 3 волн **`posthuman-linguist-expert`** обновили формат `CAPSULE v1`: неизменная часть задачи теперь всегда идёт сверху (отлично ложится в KV-кэш), срок аренды пишется как абсолютное время UTC `@MM-DDTHH:MMZ` вместо `+14m`, а внутри `X:dead(...)` убрали коллизию с `->`. Параллельно сжали внешний скилл `agent-communication-style` с `252` строк (`17.4 KB`) до `49` (`2.8 KB`, экономия **`83.7%`** на каждой загрузке), сохранив полный архив в `agentic-language`.

### Технически
- **CAPSULE v1 (`src/capsule.rs`, `src/db.rs`, `docs/capsule-dsl.md`):** порядок `KNOWN:` (`N: K: G: P: C: KTEST: PARENT`) → `DELTA:` (`S: L: B: DEPS DEAD PATHS`), `(est: N tok)` перенесён в футер `=== END CAPSULE ===`; чистая функция `format_utc_anchor(ms)` без зависимостей; `X:dead(approach: reason@sha:8hex)`.
- **Tests (`src/main.rs`):** добавлен `test_a3_capsule_known_prefix_stable_and_utc_anchor` (проверяет байт-в-байт идентичность верхнего префикса при захвате аренды).

### Проверка
- [x] `cargo test --release` — 17/17 OK (0 warnings)
- [x] Все 3 задачи `i6` (`l1.frello`, `l1.skills`, `l1.rel`) закрыты через сам `frello` (`sealed=4`)

### Известные ограничения
- Это `alpha.3` сборка на Rust (`aarch64-apple-darwin`); следующий шаг — Linux кросс-сборка и переход в `beta.1`.

---

## 1.0.0-alpha.2 (2026-12-26) — post-human Unix primitives & leak cleanup

**Channel:** alpha · **Build:** 2 · **Tag:** `v1.0.0-alpha.2`

### Простым языком
Убрали из ядра `frello` последние человеческие подпорки и добавили чистые Unix-примитивы для свободных агентов: теперь задачи не получают навязанный ручной `judge("verified")`, никто не может обойти проверку аренды через роль `runner`, а внешние инструменты (`code-review`, `auto-commit`, OpenViking) стыкуются снаружи через поток `events --since-seq` и пайпы `cas put/get`.

### Технически
- **Leak cleanup (`planner.rs`, `leases.rs`, `db.rs`):** убран дефолт `judge("verified")` в `seed_node()`, `ERR_MISSING_KILL_TEST` больше не блокирует создание эпиков, `ask_human` принимает свободную непустую категорию, убран обход `actor_role == "runner"` в `verify_node()`, убраны захардкоженные английские `pulse_lines` из `outbox`.
- **Unix primitives (`main.rs`):** добавлены `frello events --since-seq <N> [--op <csv>] [--limit <M>]` (NDJSON `ORDER BY seq ASC`), `frello cas put` / `frello cas get <sha256>` (stdin/stdout пайпы), `--max-tok` у `claim`, полный 64-символьный `sha256` у `sub`, единый `--json` на `init`, `hb`, `yield`, `dead`, `ask`, `answer`, `backup`.
- **Pure invariants (`leases.rs`, `verifier.rs`):** `disjoint_actors` без исключений по ролям, `predicate_hash` (SHA-256 предиката) в каждом `verify`-событии, `--base-ref <rev>` для `diff<N`, опциональный `--commit-sha <sha>` с проверкой через `git rev-parse --verify`.

### Проверка
- [x] `cargo test --release` — 16/16 OK (0 warnings)
- [x] `frello cas put | frello cas get` и `frello events --since-seq` проверены на живом бинаре
- [x] Все 4 задачи `i5` (`a2.e1`–`a2.e4`) закрыты через сам `frello` (`sealed=5`)

### Известные ограничения
- Это `alpha.2` сборка на Rust (`aarch64-apple-darwin`); кросс-сборка Linux и переход в `beta.1` запланированы далее.

---

## 1.0.0-alpha.1 (2026-12-26) — single-binary Rust engine & all 10 Kimi 3.1 Pro P0 fixes

**Channel:** alpha · **Build:** 1 · **Tag:** `v1.0.0-alpha.1`

### Простым языком
Первая альфа однофайлового движка `frello` на Rust (`1.6 MB`, старт за `~2.2 ms` вместо `~35 ms` на Python). Вместе с портом закрыты все **10 критических (P0) замечаний** от внешнего аудита Kimi 3.1 Pro: теперь нельзя сдать задачу без реального файла-доказательства, нельзя переписать чужой вердикт без `verify`-аренды, повторный `idempotency_key` с другими данными даёт явную ошибку, а восстановление из журнала событий честно хранит все поля и не ломается после чистки CAS.

### Технически
- **Kimi #1 (`leases.rs`, `db.rs`):** `verify_node()` требует активную `verify`-аренду, `holder_id == actor_id`, `fencing_token`, состояние `verifying` и compare-and-swap по `expected_submit_seq`; в `evaluate_state()` `last_claim` исключает `lease_kind='verify'`.
- **Kimi #2 (`ir.rs`, `cas.rs`, `leases.rs`):** запрещён пустой `evidence_shas`; `CASStore::verify_blob_file()` проверяет наличие файла, размер и SHA-256; вердикт привязан к evidence конкретного `submit`.
- **Kimi #3 (`leases.rs`, `errors.rs`):** `submit_node()` проверяет `holder_id == actor_id` (`ERR_LEASE_OWNER_MISMATCH`) до любой обработки.
- **Kimi #4–#5 (`db.rs`, `leases.rs`, `planner.rs`):** события `seed` хранят полный канонический набор полей; `heartbeat` пишется в `events`; `rebuild_projections(as_of_ts)` фильтрует все запросы состояния по `ts <= cutoff`.
- **Kimi #6 (`cas.rs`, `db.rs`):** добавлена колонка `cas_blobs.evicted_at`; `evict_archived()` удаляет только файл на диске, оставляя `cas_blobs` и `evidence` как tombstone для безопасного replay.
- **Kimi #7 (`db.rs`, `planner.rs`, `leases.rs`):** единый транзитивный `invalidate_dependents()` при `link`, `grow` и `verify` (`pass`/`fail`).
- **Kimi #8 (`hooks.rs`, `db.rs`):** `processing_owner` + `processing_until` для восстановления зависших `processing`-записей и перехват `spawn_error` с уходом в retry/DLQ; добавлены `frello gc`, `frello outbox`, `frello rebuild`, `frello events export`.
- **Kimi #9 (`db.rs`, `planner.rs`, `leases.rs`):** таблица `idempotency_keys` с `request_sha256` и ошибкой `ERR_IDEMPOTENCY_CONFLICT`.
- **Kimi #10 (`ir.rs`, `capsule.rs`, `planner.rs`):** запрет управляющих символов (`c.is_control()`) на всех входах IR и в `record_dead_path()`, санитизация `\r`/`\n` в `CAPSULE v1`.
- **AutoVerifier (`verifier.rs`):** песочница `shell=false`, проверка `is_symlink()` до `canonicalize()`, учёт untracked-файлов в `diff<NL`.

### Проверка
- [x] `cargo test --release` — 13/13 OK (включая все 10 regression-тестов Kimi 3.1 Pro и 20-поточную гонку `claim`), 0 warnings
- [x] `cargo build --release` — бинарь `1.6 MB` (`aarch64-apple-darwin`)
- [x] `frello doctor --json` и `frello status i3` на живой БД Python `v0.1.3` — совместимость 100%

### Известные ограничения
- Это `alpha.1` сборка на Rust; Python-референс (`v0.1.3`) пока остаётся в репозитории рядом до перехода в `beta.1`.
- Кросс-сборки Linux/Homebrew tap и `frello trust` планируются на `1.0.0-alpha.2` / `beta.1`.

---

## 0.1.3 (2026-12-26) — lease ownership, bounded stdin, CI & full test coverage

**Channel:** stable · **Tag:** `v0.1.3`

### Простым языком
Третий проход полировки после аудита `v0.1.2`: защитили `sub --file -` от переполнения памяти, запретили чужим агентам продлевать или сбрасывать чужую аренду, починили подсчёт новых файлов в `diff<NL`, добавили флаг `--idemp` и проверку установки пакета в GitHub CI.

### Технически
- **Security (`cli.py`, `hooks.py`, `leases.py`):** ограниченный `stdin.read(max_artifact_bytes + 1)` в `sub --file -`; атомарный захват `outbox` в `processing` внутри `BEGIN IMMEDIATE`; проверка `holder_id == actor_id` в `heartbeat_node` и `yield_node`.
- **Integrity (`db.py`, `verifier.py`, `planner.py`):** обработка `yield` в `rebuild_projections()`; подсчёт строк в untracked-файлах для `diff<NL`; проверка `max_planner_budget_ratio` в `execute_ir_commands()`.
- **CLI & CI (`cli.py`, `.github/workflows/ci.yml`, `tests/`):** создание родительской директории и перехват ошибок в `frello backup`; флаг `--idemp` и валидация `ttl > 0`; `pip install -e .` + `benchmarks/suite.py` в CI; расширенные тесты (23/23).

### Проверка
- [x] `python3 -m unittest discover -s tests -v` — 23/23 OK
- [x] `python3 benchmarks/suite.py` — 6.0× (3-task), 17.0× (25-task), 1.8× (single read)
- [x] Все 5 задач `i3` (`p3.sec`, `p3.db`, `p3.cli`, `p3.ci`, `p3.rel`) закрыты через сам `frello`

### Известные ограничения
- `frello mcp` (zero-dep JSON-RPC 2.0) и `hypothesis` остаются на **v0.2.0**.

---

## 0.1.2 (2026-12-26) — replay integrity, verify locks & English docs

**Channel:** stable · **Tag:** `v0.1.2`

### Простым языком
Второй проход стабилизации после аудита `v0.1.1`: `frello seed --task` теперь полностью сохраняется в журнал событий, защита от симлинков в `AutoVerifier` работает до `resolve()`, добавлены прямые команды `frello supersede` и `frello abandon`, `frello status <id>` считает прогресс нужного интента, а ссылки из `README.md` теперь ведут на чистую английскую документацию в `docs/`.

### Технически
- **Integrity (`cli.py`, `inbox.py`, `leases.py`):** `seed --task` пишет событие `seed` в `BEGIN IMMEDIATE`; единый `delivery_id` в `outbox` и JSON-пэйлоаде; `verify:fail` индексирует провалы в `dead_paths_fts`.
- **Security (`verifier.py`, `leases.py`):** проверка `is_symlink()` до `.resolve()` и перехват `OSError` в `Popen`; запрет `claim --role verify` от `last_submitter_id` и проверка владельца `verify`-аренды.
- **CLI & OSS (`cli.py`, `pyproject.toml`, `docs/`):** фильтр поддерева в `frello status <id>`, `flush_outbox` после `ver`/`dead`, команды `supersede` и `abandon`, чтение файлов в `frello exec <file>`, `py.typed`, метаданные PEP 621 и английские `docs/*.md`.

### Проверка
- [x] `python3 -m unittest discover -s tests -v` — 21/21 OK
- [x] Все 5 задач `i2` (`p2.db`, `p2.sec`, `p2.cli`, `p2.oss`, `p2.rel`) пройдены через сам `frello`

### Известные ограничения
- `frello mcp` (zero-dep JSON-RPC 2.0) и `hypothesis` остаются на **v0.2.0**.

---

## 0.1.1 (2026-12-26) — P0 hardening, auto-seal & reproducible benchmarks

**Channel:** stable · **Tag:** `v0.1.1`

### Простым языком
Исправили все 10 критических замечаний после аудита репозитория: установка теперь работает одной командой из GitHub, `Quickstart` запускается с первого раза без пустой очереди, эпики и интенты сами закрываются после завершения всех подзадач, а из репозитория убран лишний черновой мусор.

### Технически
- **DB & State Machine (`db.py`, `leases.py`, `errors.py`):** авто-закрытие `epic`/`intent` в `sealed` при закрытии всех дочерних узлов, экранирование терминов `FTS5` от дефисов, транзакционный `stale_cascade` при `verify:pass`, добавлены `ERR_NOT_INITIALIZED`, `ERR_FILE_NOT_FOUND`, `ERR_DUPLICATE_NODE`.
- **CLI & Verifier (`cli.py`, `verifier.py`, `hooks.py`, `inbox.py`):** добавлены `frello capsule`, `frello status`, `frello gc`, `frello ver --auto`, `frello seed --task`, поддержка `diff<NL` в `AutoVerifier`, `shlex.split` для хуков, `on_dead_path` в `outbox` и английский текст пульса.
- **Benchmarks & Clean Repo (`benchmarks/suite.py`, `README.md`):** полностью воспроизводимые замеры без внешних ключей (17.0× экономии токенов на 25-задачном графе), удалены неиспользуемые черновики картинок.

### Проверка
- [x] `python3 -m unittest discover -s tests -v` — 21/21 OK
- [x] `python3 benchmarks/suite.py` — 6.0× (3-task), 17.0× (25-task), 1.8× (single read)
- [x] Живой dogfooding всех 5 P0-задач пройден внутри самого `frello`

### Известные ограничения
- `frello mcp` (zero-dep JSON-RPC 2.0) и гонка стратегий `hypothesis` остаются в плане на **v0.2.0**.

---

## 0.1.0 (2026-12-26) — initial public release

**Channel:** stable (initial OSS release) · **Tag:** `v0.1.0`

### Простым языком
Первый публичный релиз `frello` — сверхлёгкого issue tracker, созданного специально для AI-агентов (человек закидывает только короткую идею через `frello seed`, всё остальное делают агенты). В замерах на реальном Trello он тратит в **12.8× меньше токенов** и работает в **20.5× быстрее**, не давая агенту закрыть собственную задачу без доказательств.

### Технически
- **Core & Contracts:** `src/frello/errors.py`, `ir.py` (JSONL IR v1), `predicates.py` (flat `done_when`), `capsule.py` (`CAPSULE v1` read-only DSL).
- **Storage & DAG:** `src/frello/db.py` (SQLite WAL + `FTS5`, `Cycle Guard`, transitive `stale_cascade`, `rebuild_projections(as_of_ts)`).
- **Leases, CAS & Verifier:** `src/frello/cas.py` (SHA-256, repo jail, quotas, LRU eviction), `leases.py` (`next --role`, monotonic `sequences('fence')`, idempotent `sub`, `verify` unblocks dependents), `verifier.py` (sandboxed `AutoVerifier`, off by default).
- **Planning & Inbox:** `src/frello/planner.py` (`PlanningPolicy`, `X:dead`), `inbox.py` (`seed`, `ask` category guard, `answer`, 3-line pulse).
- **CLI, Hooks & OSS:** `src/frello/cli.py`, `hooks.py` (`frello trust`, `outbox` backoff/DLQ, soft-GC lessons), `.github/workflows/ci.yml`, `benchmarks/`, `assets/frello-logo-light.svg` & `frello-logo-dark.svg` (#20 Swiss Grotesk Datum), `assets/scale-benchmarks.svg` (Fitzcarraldo minimalism).

### Проверка
- [x] `python3 -m unittest discover -s tests -v` — 20/20 OK (incl. 20-worker parallel `claim` race)
- [x] `benchmarks/ab_trello_vs_frello.py` — 12.8× fewer tokens, 20.5× faster vs live Trello CLI
- [x] `benchmarks/suite.py` — 25-task (5-epic) graph: 22,309 vs 1,870 tokens (11.9×)
- [x] Global CLI install verified via `uv tool install -e .` (`frello --version` -> `0.1.0`)
- [x] All SVG assets validated as clean XML

### Известные ограничения
- `frello mcp` (zero-dep JSON-RPC 2.0 server) and `hypothesis` strategy racing are planned for **v0.2.0**.
- `AutoVerifier` is disabled by default (`allow_autoverify = false`) until the operator explicitly configures `[autoverify].allowed_cmds`.
