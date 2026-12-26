[English](../capsule-dsl.md) &middot; [Русский](../ru/capsule-dsl.md) &middot; **中文**

# Capsule DSL 与 JSONL IR v1

`frello` 将**读取**与**写入**格式严格分离，以最大化 Token 经济性、保持 KV-cache 前缀稳定，并确保解析可靠性。

## 读取格式：`CAPSULE v1`（KNOWN 前缀 → DELTA 尾部）

静态字段放在最前面，使 KV-cache 前缀在状态与租约变化期间保持字节级完全一致。易变状态、绝对 UTC 租约锚点与 Token 估算值置于 `--- STATE ---` 分隔符之后的尾部。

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

- `L:<holder>#v<fence> @MM-DDTHH:MMZ` — 绝对 UTC 租约过期时间。
- `X:dead(<approach>: <reason>@sha:<8hex>)` — 内部使用 `:`，将 `->` 严格保留给图边转换。
- `E:sha:<8hex>("...")` — 加密证据指针。

## 写入格式：JSONL IR v1

向 `frello exec -` 或 `frello exec plan.jsonl` 传入每行一个 JSON 对象：

```json
{"schema_ver":1,"op":"grow","node_id":"i1","actor_id":"planner","args":{"children":[{"id":"t1","kind":"task","goal":"impl_wal","predicate":"cmd([\"pytest\"])==0; diff<120L"}]}}
{"schema_ver":1,"op":"link","node_id":"t2","actor_id":"planner","args":{"rel":"depends_on","dst_id":"t1"}}
```

## 统一错误信封

所有错误以单行 DSL 输出到 `stderr`（`ERR_STALE_FENCE node=t1 got=v1 cur=v2 | hint: ...`），或配合 `--json` 输出 JSON。
