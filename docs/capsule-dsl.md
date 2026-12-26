**English** &middot; [Русский](ru/capsule-dsl.md) &middot; [中文](zh/capsule-dsl.md)

# Capsule DSL & JSONL IR v1

`frello` separates its **read** and **write** formats to maximize token economy, prompt-cache prefix stability, and parser reliability.

## Read Format: `CAPSULE v1` (KNOWN prefix → DELTA tail)

Static fields sit first so the KV-cache prefix stays byte-identical across state and lease changes. Volatile state, UTC lease anchors, and token estimate sit in the tail.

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

- `L:<holder>#v<fence> @MM-DDTHH:MMZ` — absolute UTC lease expiry (never drifts on forward, never busts KV-cache every minute).
- `X:dead(<approach>: <reason>@sha:<8hex>)` — uses `:` so `->` stays reserved exclusively for graph edges.
- `E:sha:<8hex>("...")` — cryptographic evidence pointer.

## Write Format: JSONL IR v1

Pass one JSON object per line to `frello exec -` or `frello exec plan.jsonl`:

```json
{"schema_ver":1,"op":"grow","node_id":"i1","actor_id":"planner","args":{"children":[{"id":"t1","kind":"task","goal":"impl_wal","predicate":"cmd([\"pytest\"])==0; diff<120L"}]}}
{"schema_ver":1,"op":"link","node_id":"t2","actor_id":"planner","args":{"rel":"depends_on","dst_id":"t1"}}
```

## Canonical Error Envelope

All errors go to `stderr` as single-line DSL (`ERR_STALE_FENCE node=t1 got=v1 cur=v2 | hint: ...`) or JSON with `--json`.
