# Модель данных и схема SQLite

Ядро `frello` строится на **SQLite в режиме WAL** + **content-addressed хранилище доказательств (CAS)** на диске.

---

## Сущности первого класса (упрощённое ядро v0.1)

- **Node (`nodes`)** — **5 типов** (без лишнего ветвления):
  - `intent` — корневое намерение (создаётся в `forming` из «споры» человека, затем планировщик разворачивает его);
  - `epic` — крупный фрагмент стратегии со своим `kill_test`;
  - `task` — атомарная работа (включая артефакт-узлы с тегом `role=contract`);
  - `scout` — дешёвая разведка для снятия неопределённости;
  - `question` — блокирующий вопрос человеку (`E:human_choice`).
- **Edge (`edges`)** — **3 типа** направленных связей:
  - `parent` (`^`) — иерархия декомпозиции;
  - `depends_on` (`<`) — зависимость (включая блокировки от `question` и сшивку контрактов);
  - `supersedes` (`~>`) — новый узел заменяет устаревший.
- **Lease (`leases`)** — активная аренда (`lease_kind`: `work` для исполнителей или `verify` для судей) с `fencing_token` и `expires_at`.
- **Event (`events`)** — неизменяемый append-only журнал в каноническом JSON IR (`schema_ver`, `idempotency_key`).
- **CAS & Evidence (`cas_blobs`, `evidence`)** — разделённые таблицы: дедупликация блобов по SHA-256 без коллизий между разными задачами.
- **Dead Path (`dead_paths` + `FTS5`)** — индексированные тупики (`X:dead`) с полнотекстовым поиском.
- **Outbox (`outbox`)** — транзакционная очередь хуков с ретраями и DLQ.

---

## Полная схема SQLite (`001_init.sql`)

```sql
-- При `frello init`:
PRAGMA busy_timeout = 5000;
PRAGMA journal_mode = WAL;
-- На каждом обычном подключении:
PRAGMA busy_timeout = 5000;
PRAGMA synchronous = NORMAL;
PRAGMA journal_size_limit = 67108864; -- 64 MB предел WAL
PRAGMA foreign_keys = ON;

CREATE TABLE schema_migrations (
    version    INTEGER PRIMARY KEY,
    applied_at INTEGER NOT NULL
);

CREATE TABLE sequences (
    name TEXT PRIMARY KEY,
    val  INTEGER NOT NULL DEFAULT 0
);
INSERT OR IGNORE INTO sequences(name, val) VALUES ('fence', 0);

CREATE TABLE nodes (
    id              TEXT PRIMARY KEY,
    kind            TEXT NOT NULL,             -- intent|epic|task|scout|question
    goal            TEXT NOT NULL,             -- <= 120 симв
    predicate       TEXT NOT NULL DEFAULT '',  -- done_when (<= 240 симв)
    kill_test       TEXT NOT NULL DEFAULT '',  -- <= 160 симв
    constraints     TEXT NOT NULL DEFAULT '',  -- <= 160 симв
    tags            TEXT NOT NULL DEFAULT '',  -- csv тегов (напр. 'contract,auth')
    budget_tok      INTEGER DEFAULT 50000,
    tokens_used     INTEGER NOT NULL DEFAULT 0,
    risk            TEXT DEFAULT 'low',        -- low|med|high|critical
    required_caps   TEXT DEFAULT '',
    computed_state  TEXT NOT NULL DEFAULT 'forming', -- forming|ready|claimed|blocked|verifying|sealed|stale|abandoned|superseded|archived
    priority_score  REAL NOT NULL DEFAULT 0.0,
    fail_count      INTEGER NOT NULL DEFAULT 0,
    created_at      INTEGER NOT NULL,          -- unix ms
    updated_at      INTEGER NOT NULL
);

CREATE INDEX idx_nodes_state_prio ON nodes(computed_state, priority_score DESC);
CREATE INDEX idx_nodes_kind ON nodes(kind);
CREATE VIRTUAL TABLE nodes_fts USING fts5(id UNINDEXED, goal, constraints, tags);

CREATE TABLE edges (
    src_id      TEXT NOT NULL REFERENCES nodes(id),
    dst_id      TEXT NOT NULL REFERENCES nodes(id),
    rel         TEXT NOT NULL,                 -- parent|depends_on|supersedes
    meta        TEXT NOT NULL DEFAULT '',
    created_at  INTEGER NOT NULL,
    PRIMARY KEY (src_id, dst_id, rel)
);

CREATE INDEX idx_edges_dst ON edges(dst_id, rel);

CREATE TABLE leases (
    node_id        TEXT PRIMARY KEY REFERENCES nodes(id),
    holder_id      TEXT NOT NULL,
    lease_kind     TEXT NOT NULL DEFAULT 'work', -- work|verify
    fencing_token  INTEGER NOT NULL,
    acquired_at    INTEGER NOT NULL,
    heartbeat_at   INTEGER NOT NULL,
    expires_at     INTEGER NOT NULL
);

CREATE INDEX idx_leases_expires ON leases(expires_at);

CREATE TABLE events (
    seq             INTEGER PRIMARY KEY AUTOINCREMENT,
    schema_ver      INTEGER NOT NULL DEFAULT 1,
    node_id         TEXT NOT NULL,
    actor_id        TEXT NOT NULL,
    actor_role      TEXT NOT NULL,             -- human|gardener|planner|worker|verifier|runner|gc
    op              TEXT NOT NULL,             -- seed|grow|link|claim|yield|submit|verify|supersede|abandon|dead|human_choice|gc_prune
    fencing_token   INTEGER,
    idempotency_key TEXT,
    payload         TEXT NOT NULL,             -- канонический JSON IR
    ts              INTEGER NOT NULL
);

CREATE INDEX idx_events_node_op_seq ON events(node_id, op, seq DESC);
CREATE UNIQUE INDEX idx_events_idemp ON events(actor_id, idempotency_key) WHERE idempotency_key IS NOT NULL;

CREATE TABLE cas_blobs (
    sha256         TEXT PRIMARY KEY,           -- полный 64-симв hex SHA-256
    uri            TEXT NOT NULL,              -- .frello/cas/ab/cd/abcdef...
    size_bytes     INTEGER NOT NULL,
    created_at     INTEGER NOT NULL
);

CREATE TABLE evidence (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    node_id        TEXT NOT NULL REFERENCES nodes(id),
    sha256         TEXT NOT NULL REFERENCES cas_blobs(sha256),
    kind           TEXT NOT NULL,              -- test_log|git_diff|commit|artifact
    summary        TEXT NOT NULL,              -- <= 160 симв
    inputs_hash    TEXT NOT NULL DEFAULT '',
    created_by     TEXT NOT NULL,
    created_at     INTEGER NOT NULL,
    UNIQUE(node_id, sha256)
);

CREATE INDEX idx_evidence_node_latest ON evidence(node_id, created_at DESC, id DESC);

CREATE TABLE dead_paths (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    node_id        TEXT NOT NULL,
    domain_tags    TEXT NOT NULL DEFAULT '',
    approach       TEXT NOT NULL,
    failure_reason TEXT NOT NULL,
    evidence_sha   TEXT DEFAULT '',
    created_at     INTEGER NOT NULL,
    UNIQUE(node_id, approach)
);

CREATE INDEX idx_dead_paths_node ON dead_paths(node_id);
CREATE VIRTUAL TABLE dead_paths_fts USING fts5(domain_tags, approach, failure_reason);

CREATE TABLE outbox (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    delivery_id    TEXT NOT NULL,              -- UUID для дедупликации на стороне получателя
    hook_event     TEXT NOT NULL,              -- on_intent_sealed|on_human_choice|on_dead_path
    payload        TEXT NOT NULL,
    status         TEXT NOT NULL DEFAULT 'pending', -- pending|delivered|dead_letter
    attempts       INTEGER NOT NULL DEFAULT 0,
    next_retry_at  INTEGER NOT NULL,
    created_at     INTEGER NOT NULL,
    last_error     TEXT DEFAULT ''
);
```

> **Примечание по `hb` (Heartbeat):** продление аренды выполняет **только** `UPDATE leases SET heartbeat_at = :now, expires_at = :now + :ttl WHERE node_id = :id AND fencing_token = :fence` — без записи в `events` и без вызова `recompute_state`, чтобы не раздувать журнал.

---

## Машина вычисления статуса (`recompute_state(node_id, now_ms)`)

```text
1. Есть событие `gc_prune`?                                 -> archived
2. Есть входящее ребро `supersedes` от другого узла?        -> superseded
3. Есть событие `abandon` (сработал kill_test)?             -> abandoned
4. Есть `submit` с `seq > last_claim_seq` (без вердикта)?   -> verifying
5. Есть запись в `leases` (work) с `expires_at > now_ms`?   -> claimed
6. Есть `verify:pass` (после последнего claim/stale):
   - ВСЕ `depends_on` в статусе `sealed` И `inputs_hash` ок? -> sealed
   - иначе (зависимость не sealed или `inputs_hash` устарел)-> stale
7. Есть незакрытые (`!= sealed`) `depends_on`
   (включая узлы `question`) или `fail_count >= 3`?         -> blocked
8. Заполнены `goal` и `predicate`?                          -> ready
9. Иначе                                                    -> forming
```

---

## Эталонная транзакция `claim` и формулы

### Атомарный `claim` (`BEGIN IMMEDIATE`)
```sql
BEGIN IMMEDIATE;
-- 1) Сбросить протухшую аренду, если она есть (DB-side unix_ms)
DELETE FROM leases WHERE node_id = :id AND expires_at <= :db_now_ms;
-- 2) Проверить computed_state (ready/stale для work, verifying для verify)
-- 3) Инкремент монотонного fencing_token
UPDATE sequences SET val = val + 1 WHERE name = 'fence' RETURNING val;
INSERT INTO leases (node_id, holder_id, lease_kind, fencing_token, acquired_at, heartbeat_at, expires_at)
VALUES (:id, :actor, :kind, :next_fence, :db_now_ms, :db_now_ms, :db_now_ms + :ttl_ms);
INSERT INTO events (schema_ver, node_id, actor_id, actor_role, op, fencing_token, payload, ts)
VALUES (1, :id, :actor, :role, 'claim', :next_fence, :ir_json, :db_now_ms);
COMMIT;
-- После COMMIT пересчитать computed_state(:id)
```

### `inputs_hash` (транзитивный Stale-каскад)
```text
inputs_hash(N) = sha256(
    N.goal + "|" + N.predicate + "|" + N.constraints + "|" +
    sorted([ dep_id + ":" + dep.computed_state + ":" + latest_artifact_sha(dep_id)
             for dep_id in outgoing_edges(N, rel = 'depends_on') ])
)
```
При изменении зависимости каскад проходит вниз по обратному DAG в топологическом порядке **с `visited`-множеством** (чтобы не обходить ромбовидные графы дважды).

### `priority_score` (O(1) обновление без деградации индекса)
```text
priority_score(N) =
    (downstream_blocked_count(N) * 10.0)
  + (25.0 if N.kind == 'scout' else 0.0)
  + risk_weight(N.risk)               -- low=1, med=3, high=6, critical=10
  - (N.created_at / 120000.0)         -- статический birth-offset (старые задачи выше без пересчёта!)
  - (N.fail_count * 15.0)
  - (N.budget_tok / 10000.0)
```
При мутации графа `priority_score` пересчитывается **только для 1-хоп предков** изменённого узла.
