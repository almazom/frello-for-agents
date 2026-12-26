# Экономика токенов, Capsule DSL (Read) и JSONL IR (Write)

Если человек никогда не открывает трекер, писать туда человеческую прозу — **прямое сжигание контекста**. При этом мы разделяем форматы:
- **На чтение** (`CapsuleBuilder`) — сверхкомпактный строчный **Capsule DSL v1** (~35 токенов на узел вместо ~190 в JSON, экономия **5.4×**).
- **На запись** (`frello exec -`, `events.payload`, CLI-флаги) — строгий версионированный **JSONL IR v1** (ноль проблем с экранированием кавычек и EBNF-ошибками LLM).

---

## Капсула контекста (`CAPSULE v1`) — 150–250 токенов

Агент **никогда не читает весь трекер**. При `frello claim` или `frello capsule` движок собирает капсулу за 2 батч-запроса:

```text
=== CAPSULE v1 e3.t7 (est: 142 tok) ===
N:e3.t7 ^e3 <e1.t2
K:task S:claimed L:w2#v3 +14m
G:oauth_refresh_idempotent
P:cmd(["pytest","auth/refresh_test.py"])==0 & diff<120L
C:no_schema_change
B:tok=40k t=15m risk=low
--- PARENT ---
N:e3 ^i1 | G:auth_resilience | P:all_children_sealed
--- DEPS (sealed) ---
<e1.t2 E:sha:77ab2c10("token_store uses sqlite wal")
--- DEAD PATHS (do not repeat) ---
X:dead(in_mem_mutex -> deadlock_on_async@sha:4b2e1109)
X:dead(retry_without_jitter -> rate_limit_429@sha:81c09d12)
=== END CAPSULE ===
```

### Словарь префиксов Capsule DSL (строго Read-Only)
- `N:<id> [^parent] [<dep ...]` — идентификатор узла, родитель (`^`) и зависимости (`<`), опционально `~><id>` (`supersedes`).
- `K:<kind>` — тип узла (`intent|epic|task|scout|question`).
- `S:<computed_state>` — вычисленное состояние.
- `G:<slug_goal>` — сжатая цель (`<= 120` симв).
- `P:<predicate>` — критерий `done_when` (`<= 240` симв).
- `C:<constraints>` — жёсткие границы (`<= 160` симв).
- `KTEST:<kill_test>` — условие отмены эпика (`<= 160` симв).
- `L:<holder>#v<fence> +<ttl>` — активная аренда и остаток жизни.
- `X:dead(<approach> -> <reason>@<sha>)` — отвергнутый тупик.
- `E:<sha>[:summary]` — приложенное доказательство.
- `V:<pass|fail>@<verifier_id>` — вердикт независимого проверяющего.

**Правило переполнения:** если обязательный заголовок + `X:dead` превышают `max_tokens`, обязательный заголовок (`N, K, S, G, P, C, L`) выводится всегда, а `X:dead`, `DEPS` и `PARENT` обрезаются по приоритету с маркером `...truncated(+N_items)`.

---

## Канонический JSONL IR v1 (`frello exec -` и `events.payload`)

Каждая строка в `frello exec -` (по умолчанию выполняется атомарно в одной транзакции; опция `--continue-on-error` для построчного отчёта) имеет единую схему `schema_ver: 1`:

```json
{"schema_ver":1,"op":"grow","node_id":"i1","actor_id":"planner-1","idempotency_key":"req-101","args":{"children":[{"id":"s1","kind":"scout","goal":"audit_storage","predicate":"exists(\"docs/audit.md\")"}]}}
{"schema_ver":1,"op":"link","node_id":"e2.t1","actor_id":"planner-1","args":{"rel":"depends_on","dst_id":"e1.t3"}}
{"schema_ver":1,"op":"dead","node_id":"e1.t2","actor_id":"w2","args":{"approach":"flock_on_nfs","reason":"unsupported_smb","evidence_sha":"3a9f10ab..."}}
```

---

## Единый реестр ошибок (`ERR_*`) и JSON-конверт

Все ошибки CLI выводятся в `stderr` (до 30 токенов). При `--json` или `frello exec -` возвращается детерминированный конверт:

```json
{"ok":false,"error":{"code":"ERR_STALE_FENCE","message":"node=e3.t7 got=v2 cur=v3","hint":"frello claim e3.t7 --reenter"}}
```

**Канонический список кодов:**
- `ERR_DSL_SYNTAX` — ошибка синтаксиса JSONL / флагов CLI (exit `2`).
- `ERR_UNKNOWN_NODE` — узел не найден (exit `1`).
- `ERR_ALREADY_CLAIMED` — узел уже в живой аренде другого актора (exit `1`).
- `ERR_STALE_FENCE` — передан устаревший `fencing_token` (exit `1`).
- `ERR_SELF_VERIFY_FORBIDDEN` — попытка закрыть собственный `submit` (exit `1`).
- `ERR_CYCLE_DETECTED` — ребро создаёт цикл в DAG (exit `1`).
- `ERR_MISSING_KILL_TEST` — `epic` переводится в `ready` без `kill_test` (exit `1`).
- `ERR_ASK_NEEDS_CATEGORY` — вопрос без категории `taste|money|irreversible` (exit `1`).
- `ERR_CAS_QUOTA_EXCEEDED` — превышен `max_artifact_bytes` или `max_total_bytes` (exit `1`).
- `ERR_PATH_OUTSIDE_REPO` — путь выходит за пределы корня репо или является симлинком (exit `1`).
- `ERR_GOAL_TOO_LONG` — превышен лимит длины поля (`goal<=120`, `summary<=160`, `predicate<=240`) (exit `2`).
