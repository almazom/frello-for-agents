[English](../capsule-dsl.md) &middot; **Русский** &middot; [中文](../zh/capsule-dsl.md)

# Capsule DSL и JSONL IR v1

`frello` разделяет форматы **чтения** и **записи**, чтобы экономить токены, удерживать стабильный KV-кэш префикс и сохранять надёжность парсера.

## Формат чтения: `CAPSULE v1` (KNOWN-префикс → DELTA-хвост)

Статичные поля идут сверху — префикс остаётся байт-в-байт одинаковым при смене статуса и аренды. Летучее состояние, абсолютный UTC-якорь и оценка токенов вынесены в хвост после явного разделителя `--- STATE ---`.

```text
=== CAPSULE v1 e3.t7 ===
N:e3.t7 ^e3 <e1.t2
K:task
G:oauth_refresh_idempotent
P:cmd(["pytest","auth/refresh_test.py"])==0; diff<120L
C:no_schema_change
--- PARENT ---
N:e3 | G:auth_resilience | P:all_children_sealed
--- STATE ---
S:claimed L:w2#v3 @12-26T07:15Z
B:tok=40k risk=low
--- DEPS ---
<e1.t2 [sealed] E:sha:77ab2c10("token_store uses sqlite wal")
--- DEAD PATHS ---
X:dead(in_mem_mutex: deadlock_on_async@sha:4b2e1109)
=== END CAPSULE (est: 126 tok) ===
```

- `L:<holder>#v<fence> @MM-DDTHH:MMZ` — абсолютное время истечения аренды UTC.
- `X:dead(<approach>: <reason>@sha:<8hex>)` — двоеточие внутри `X:dead(...)`, чтобы `->` оставался только для переходов графа.
- `E:sha:<8hex>("...")` — криптографическая ссылка на доказательство.

## Формат записи: JSONL IR v1

Передавайте по одному JSON-объекту на строку в `frello exec -` или `frello exec plan.jsonl`:

```json
{"schema_ver":1,"op":"grow","node_id":"i1","actor_id":"planner","args":{"children":[{"id":"t1","kind":"task","goal":"impl_wal","predicate":"cmd([\"pytest\"])==0; diff<120L"}]}}
{"schema_ver":1,"op":"link","node_id":"t2","actor_id":"planner","args":{"rel":"depends_on","dst_id":"t1"}}
```

## Единый конверт ошибок

Все ошибки идут в `stderr` одной строкой DSL (`ERR_STALE_FENCE node=t1 got=v1 cur=v2 | hint: ...`) либо в JSON с флагом `--json`.
