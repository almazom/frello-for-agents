# Changelog — frello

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
