# Capsule DSL & JSONL IR v1

`frello` separates its **read** and **write** formats to maximize token economy without sacrificing parser reliability.

## Read Format: `CAPSULE v1`

```text
=== CAPSULE v1 e3.t7 (est: 126 tok) ===
N:e3.t7 ^e3 <e1.t2
K:task S:claimed L:w2#v3 +14m
G:oauth_refresh_idempotent
P:cmd(["pytest","auth/refresh_test.py"])==0; diff<120L
C:no_schema_change
B:tok=40k risk=low
--- DEAD PATHS ---
X:dead(in_mem_mutex -> deadlock_on_async@sha:4b2e1109)
--- DEPS ---
<e1.t2 [sealed] E:sha:77ab2c10("token_store uses sqlite wal")
--- PARENT ---
N:e3 | G:auth_resilience | P:all_children_sealed
=== END CAPSULE ===
```

## Write Format: JSONL IR v1

Pass one JSON object per line to `frello exec -` or `frello exec plan.jsonl`:

```json
{"schema_ver":1,"op":"grow","node_id":"i1","actor_id":"planner","args":{"children":[{"id":"t1","kind":"task","goal":"impl_wal","predicate":"cmd([\"pytest\"])==0; diff<120L"}]}}
{"schema_ver":1,"op":"link","node_id":"t2","actor_id":"planner","args":{"rel":"depends_on","dst_id":"t1"}}
```

## Canonical Error Envelope

All errors go to `stderr` as single-line DSL (`ERR_STALE_FENCE node=t1 got=v1 cur=v2 | hint: ...`) or JSON with `--json`.
