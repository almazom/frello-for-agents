"""SQLite WAL storage, DAG cycle guard, state recomputation, stale cascade, and event replay."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from collections import deque
from pathlib import Path
from typing import Any

from .capsule import (
    CapsuleBuilder,
    CapsuleData,
    CapsuleDeadPath,
    CapsuleDepInfo,
    CapsuleLease,
    CapsuleNode,
)
from .errors import FrelloError
from .ir import VALID_KINDS, VALID_RELS, validate_field_limits, validate_node_id

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version    INTEGER PRIMARY KEY,
    applied_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS sequences (
    name TEXT PRIMARY KEY,
    val  INTEGER NOT NULL DEFAULT 0
);
INSERT OR IGNORE INTO sequences(name, val) VALUES ('fence', 0);
INSERT OR IGNORE INTO sequences(name, val) VALUES ('node_seq', 0);

CREATE TABLE IF NOT EXISTS nodes (
    id              TEXT PRIMARY KEY,
    kind            TEXT NOT NULL,
    goal            TEXT NOT NULL,
    predicate       TEXT NOT NULL DEFAULT '',
    kill_test       TEXT NOT NULL DEFAULT '',
    constraints     TEXT NOT NULL DEFAULT '',
    tags            TEXT NOT NULL DEFAULT '',
    budget_tok      INTEGER DEFAULT 50000,
    tokens_used     INTEGER NOT NULL DEFAULT 0,
    risk            TEXT DEFAULT 'low',
    required_caps   TEXT DEFAULT '',
    computed_state  TEXT NOT NULL DEFAULT 'forming',
    priority_score  REAL NOT NULL DEFAULT 0.0,
    fail_count      INTEGER NOT NULL DEFAULT 0,
    created_at      INTEGER NOT NULL,
    updated_at      INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_nodes_state_prio ON nodes(computed_state, priority_score DESC);
CREATE INDEX IF NOT EXISTS idx_nodes_kind ON nodes(kind);
CREATE VIRTUAL TABLE IF NOT EXISTS nodes_fts USING fts5(id UNINDEXED, goal, constraints, tags);

CREATE TABLE IF NOT EXISTS edges (
    src_id      TEXT NOT NULL REFERENCES nodes(id),
    dst_id      TEXT NOT NULL REFERENCES nodes(id),
    rel         TEXT NOT NULL,
    meta        TEXT NOT NULL DEFAULT '',
    created_at  INTEGER NOT NULL,
    PRIMARY KEY (src_id, dst_id, rel)
);

CREATE INDEX IF NOT EXISTS idx_edges_dst ON edges(dst_id, rel);

CREATE TABLE IF NOT EXISTS leases (
    node_id        TEXT PRIMARY KEY REFERENCES nodes(id),
    holder_id      TEXT NOT NULL,
    lease_kind     TEXT NOT NULL DEFAULT 'work',
    fencing_token  INTEGER NOT NULL,
    acquired_at    INTEGER NOT NULL,
    heartbeat_at   INTEGER NOT NULL,
    expires_at     INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_leases_expires ON leases(expires_at);

CREATE TABLE IF NOT EXISTS events (
    seq             INTEGER PRIMARY KEY AUTOINCREMENT,
    schema_ver      INTEGER NOT NULL DEFAULT 1,
    node_id         TEXT NOT NULL,
    actor_id        TEXT NOT NULL,
    actor_role      TEXT NOT NULL,
    op              TEXT NOT NULL,
    fencing_token   INTEGER,
    idempotency_key TEXT,
    payload         TEXT NOT NULL,
    ts              INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_events_node_op_seq ON events(node_id, op, seq DESC);
CREATE UNIQUE INDEX IF NOT EXISTS idx_events_idemp ON events(actor_id, idempotency_key)
    WHERE idempotency_key IS NOT NULL;

CREATE TABLE IF NOT EXISTS cas_blobs (
    sha256         TEXT PRIMARY KEY,
    uri            TEXT NOT NULL,
    size_bytes     INTEGER NOT NULL,
    created_at     INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS evidence (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    node_id        TEXT NOT NULL REFERENCES nodes(id),
    sha256         TEXT NOT NULL REFERENCES cas_blobs(sha256),
    kind           TEXT NOT NULL,
    summary        TEXT NOT NULL,
    inputs_hash    TEXT NOT NULL DEFAULT '',
    created_by     TEXT NOT NULL,
    created_at     INTEGER NOT NULL,
    UNIQUE(node_id, sha256)
);

CREATE INDEX IF NOT EXISTS idx_evidence_node_latest ON evidence(node_id, created_at DESC, id DESC);

CREATE TABLE IF NOT EXISTS dead_paths (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    node_id        TEXT NOT NULL,
    domain_tags    TEXT NOT NULL DEFAULT '',
    approach       TEXT NOT NULL,
    failure_reason TEXT NOT NULL,
    evidence_sha   TEXT DEFAULT '',
    created_at     INTEGER NOT NULL,
    UNIQUE(node_id, approach)
);

CREATE INDEX IF NOT EXISTS idx_dead_paths_node ON dead_paths(node_id);
CREATE VIRTUAL TABLE IF NOT EXISTS dead_paths_fts USING fts5(domain_tags, approach, failure_reason);

CREATE TABLE IF NOT EXISTS outbox (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    delivery_id    TEXT NOT NULL,
    hook_event     TEXT NOT NULL,
    payload        TEXT NOT NULL,
    status         TEXT NOT NULL DEFAULT 'pending',
    attempts       INTEGER NOT NULL DEFAULT 0,
    next_retry_at  INTEGER NOT NULL,
    created_at     INTEGER NOT NULL,
    last_error     TEXT DEFAULT ''
);
"""

RISK_WEIGHTS = {"low": 1.0, "med": 3.0, "high": 6.0, "critical": 10.0}


def now_ms() -> int:
    return int(time.time() * 1000)


class FrelloDB:
    """Core SQLite WAL graph and event-log engine."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.db_path), isolation_level=None, timeout=10.0)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA busy_timeout = 5000;")
        self.conn.execute("PRAGMA synchronous = NORMAL;")
        self.conn.execute("PRAGMA journal_size_limit = 67108864;")
        self.conn.execute("PRAGMA foreign_keys = ON;")

    def close(self) -> None:
        self.conn.close()

    def init_schema(self) -> None:
        self.conn.execute("PRAGMA journal_mode = WAL;")
        self.conn.executescript(SCHEMA_SQL)
        self.conn.execute(
            "INSERT OR IGNORE INTO schema_migrations(version, applied_at) VALUES (1, ?);",
            (now_ms(),),
        )

    def next_seq(self, name: str) -> int:
        row = self.conn.execute(
            "UPDATE sequences SET val = val + 1 WHERE name = ? RETURNING val;",
            (name,),
        ).fetchone()
        if row is None:
            self.conn.execute("INSERT INTO sequences(name, val) VALUES (?, 1);", (name,))
            return 1
        return int(row[0])

    def _check_idempotency(self, actor_id: str, idempotency_key: str | None) -> int | None:
        if not idempotency_key:
            return None
        row = self.conn.execute(
            "SELECT seq FROM events WHERE actor_id = ? AND idempotency_key = ?;",
            (actor_id, idempotency_key),
        ).fetchone()
        return int(row[0]) if row else None

    def append_event(
        self,
        node_id: str,
        actor_id: str,
        actor_role: str,
        op: str,
        payload: dict[str, Any],
        ts: int,
        fencing_token: int | None = None,
        idempotency_key: str | None = None,
    ) -> int:
        raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        cur = self.conn.execute(
            """
            INSERT INTO events(schema_ver, node_id, actor_id, actor_role, op, fencing_token, idempotency_key, payload, ts)
            VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?)
            RETURNING seq;
            """,
            (node_id, actor_id, actor_role, op, fencing_token, idempotency_key, raw, ts),
        )
        return int(cur.fetchone()[0])

    def create_node(
        self,
        node_id: str,
        kind: str,
        goal: str,
        predicate: str = "",
        kill_test: str = "",
        constraints: str = "",
        tags: str = "",
        budget_tok: int = 50000,
        risk: str = "low",
        required_caps: str = "",
        ts: int | None = None,
    ) -> None:
        validate_node_id(node_id)
        if kind not in VALID_KINDS:
            raise FrelloError("ERR_DSL_SYNTAX", f"invalid kind={kind}")
        validate_field_limits({
            "goal": goal,
            "predicate": predicate,
            "kill_test": kill_test,
            "constraints": constraints,
        })
        t = ts if ts is not None else now_ms()
        try:
            self.conn.execute(
                """
                INSERT INTO nodes(
                    id, kind, goal, predicate, kill_test, constraints, tags,
                    budget_tok, risk, required_caps, computed_state, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'forming', ?, ?);
                """,
                (node_id, kind, goal, predicate, kill_test, constraints, tags, budget_tok, risk, required_caps, t, t),
            )
        except sqlite3.IntegrityError as exc:
            raise FrelloError("ERR_DUPLICATE_NODE", f"id={node_id}") from exc
        self.conn.execute(
            "INSERT INTO nodes_fts(id, goal, constraints, tags) VALUES (?, ?, ?, ?);",
            (node_id, goal, constraints, tags),
        )

    def add_edge(self, src_id: str, dst_id: str, rel: str, meta: str = "", ts: int | None = None) -> None:
        if rel not in VALID_RELS:
            raise FrelloError("ERR_DSL_SYNTAX", f"invalid rel={rel}")
        if src_id == dst_id:
            raise FrelloError("ERR_CYCLE_DETECTED", f"path={src_id}->{dst_id}")
        for nid in (src_id, dst_id):
            if not self.conn.execute("SELECT 1 FROM nodes WHERE id = ?;", (nid,)).fetchone():
                raise FrelloError("ERR_UNKNOWN_NODE", f"id={nid}")

        # Cycle guard: check if dst_id can already reach src_id along any DAG rel
        path = self._find_path(dst_id, src_id, rels=("parent", "depends_on", "supersedes"))
        if path is not None:
            cycle_str = "->".join([src_id] + path)
            raise FrelloError("ERR_CYCLE_DETECTED", f"path={cycle_str}")

        t = ts if ts is not None else now_ms()
        self.conn.execute(
            "INSERT OR IGNORE INTO edges(src_id, dst_id, rel, meta, created_at) VALUES (?, ?, ?, ?, ?);",
            (src_id, dst_id, rel, meta, t),
        )

    def _find_path(self, start: str, target: str, rels: tuple[str, ...]) -> list[str] | None:
        placeholders = ",".join("?" for _ in rels)
        q: deque[tuple[str, list[str]]] = deque([(start, [start])])
        visited = {start}
        while q:
            cur, path = q.popleft()
            if cur == target:
                return path
            rows = self.conn.execute(
                f"SELECT dst_id FROM edges WHERE src_id = ? AND rel IN ({placeholders});",
                (cur, *rels),
            ).fetchall()
            for r in rows:
                nxt = r[0]
                if nxt == target:
                    return path + [nxt]
                if nxt not in visited:
                    visited.add(nxt)
                    q.append((nxt, path + [nxt]))
        return None

    def compute_inputs_hash(self, node_id: str) -> str:
        node = self.conn.execute(
            "SELECT goal, predicate, constraints FROM nodes WHERE id = ?;",
            (node_id,),
        ).fetchone()
        if node is None:
            return ""
        deps = self.conn.execute(
            """
            SELECT e.dst_id, n.computed_state,
                   COALESCE((SELECT sha256 FROM evidence ev WHERE ev.node_id = e.dst_id ORDER BY ev.created_at DESC, ev.id DESC LIMIT 1), '') AS sha
            FROM edges e
            JOIN nodes n ON n.id = e.dst_id
            WHERE e.src_id = ? AND e.rel = 'depends_on'
            ORDER BY e.dst_id;
            """,
            (node_id,),
        ).fetchall()
        dep_str = ",".join(f"{d['dst_id']}:{d['computed_state']}:{d['sha']}" for d in deps)
        raw = f"{node['goal']}|{node['predicate']}|{node['constraints']}|{dep_str}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def recompute_node(self, node_id: str, cur_ms: int | None = None) -> str:
        t = cur_ms if cur_ms is not None else now_ms()
        node = self.conn.execute("SELECT * FROM nodes WHERE id = ?;", (node_id,)).fetchone()
        if node is None:
            raise FrelloError("ERR_UNKNOWN_NODE", f"id={node_id}")

        state = self._evaluate_state(node, t)
        prio = self._compute_priority(node)
        self.conn.execute(
            "UPDATE nodes SET computed_state = ?, priority_score = ?, updated_at = ? WHERE id = ?;",
            (state, prio, t, node_id),
        )
        return state

    def _evaluate_state(self, node: sqlite3.Row, cur_ms: int) -> str:
        nid = node["id"]

        # 1. gc_prune -> archived
        if self.conn.execute("SELECT 1 FROM events WHERE node_id = ? AND op = 'gc_prune' LIMIT 1;", (nid,)).fetchone():
            return "archived"

        # 2. incoming supersedes -> superseded
        if self.conn.execute("SELECT 1 FROM edges WHERE dst_id = ? AND rel = 'supersedes' LIMIT 1;", (nid,)).fetchone():
            return "superseded"

        # 3. abandon -> abandoned
        if self.conn.execute("SELECT 1 FROM events WHERE node_id = ? AND op = 'abandon' LIMIT 1;", (nid,)).fetchone():
            return "abandoned"

        # Find latest claim / stale_cascade / submit / verify sequences
        last_claim = self.conn.execute(
            "SELECT MAX(seq) FROM events WHERE node_id = ? AND op IN ('claim', 'stale_cascade');",
            (nid,),
        ).fetchone()[0] or 0

        last_submit = self.conn.execute(
            "SELECT seq FROM events WHERE node_id = ? AND op = 'submit' ORDER BY seq DESC LIMIT 1;",
            (nid,),
        ).fetchone()
        last_submit_seq = int(last_submit[0]) if last_submit else 0

        last_ver = self.conn.execute(
            "SELECT seq, payload FROM events WHERE node_id = ? AND op = 'verify' ORDER BY seq DESC LIMIT 1;",
            (nid,),
        ).fetchone()
        last_ver_seq = int(last_ver[0]) if last_ver else 0

        # 4. submit after last claim/stale without verdict -> verifying
        if last_submit_seq > last_claim and last_submit_seq > last_ver_seq:
            return "verifying"

        # 5. active work lease -> claimed
        lease = self.conn.execute(
            "SELECT expires_at FROM leases WHERE node_id = ? AND lease_kind = 'work';",
            (nid,),
        ).fetchone()
        if lease and int(lease["expires_at"]) > cur_ms:
            return "claimed"

        # 6. verify:pass after last claim/stale -> sealed or stale
        if last_ver and last_ver_seq > last_claim:
            vpayload = json.loads(last_ver["payload"])
            verdict = vpayload.get("args", {}).get("verdict")
            if verdict == "pass":
                # Check all depends_on are sealed AND inputs_hash matches
                unsealed_dep = self.conn.execute(
                    """
                    SELECT 1 FROM edges e
                    JOIN nodes d ON d.id = e.dst_id
                    WHERE e.src_id = ? AND e.rel = 'depends_on' AND d.computed_state != 'sealed'
                    LIMIT 1;
                    """,
                    (nid,),
                ).fetchone()
                if unsealed_dep:
                    return "stale"
                ev = self.conn.execute(
                    "SELECT inputs_hash FROM evidence WHERE node_id = ? ORDER BY created_at DESC, id DESC LIMIT 1;",
                    (nid,),
                ).fetchone()
                recorded_hash = ev["inputs_hash"] if ev else vpayload.get("args", {}).get("inputs_hash", "")
                if recorded_hash and recorded_hash != self.compute_inputs_hash(nid):
                    return "stale"
                return "sealed"

        # 7. unresolved depends_on or fail_count >= 3 -> blocked
        if int(node["fail_count"]) >= 3:
            return "blocked"
        unsealed_dep = self.conn.execute(
            """
            SELECT 1 FROM edges e
            JOIN nodes d ON d.id = e.dst_id
            WHERE e.src_id = ? AND e.rel = 'depends_on' AND d.computed_state != 'sealed'
            LIMIT 1;
            """,
            (nid,),
        ).fetchone()
        if unsealed_dep:
            return "blocked"

        # 7.5. Auto-seal parent epic/intent when it has children and all children are sealed
        if node["kind"] in ("epic", "intent"):
            child_stats = self.conn.execute(
                """
                SELECT COUNT(*) AS total,
                       SUM(CASE WHEN c.computed_state = 'sealed' THEN 1 ELSE 0 END) AS sealed_cnt
                FROM edges e
                JOIN nodes c ON c.id = e.src_id
                WHERE e.dst_id = ? AND e.rel = 'parent';
                """,
                (nid,),
            ).fetchone()
            total_ch = int(child_stats["total"] or 0)
            sealed_ch = int(child_stats["sealed_cnt"] or 0)
            if total_ch > 0 and sealed_ch == total_ch:
                return "sealed"
            if total_ch == 0 and not node["predicate"]:
                return "forming"

        # 8. goal + predicate -> ready (for task/scout, or epic/intent with children/predicate)
        if node["goal"] and (node["predicate"] or node["kind"] in ("epic", "intent")):
            return "ready"

        return "forming"

    def _compute_priority(self, node: sqlite3.Row) -> float:
        nid = node["id"]
        blocked_cnt = self.conn.execute(
            "SELECT COUNT(*) FROM edges WHERE dst_id = ? AND rel = 'depends_on';",
            (nid,),
        ).fetchone()[0]
        scout_boost = 25.0 if node["kind"] == "scout" else 0.0
        risk_w = RISK_WEIGHTS.get(node["risk"], 1.0)
        birth_offset = float(node["created_at"]) / 120000.0
        fail_pen = float(node["fail_count"]) * 15.0
        budget_pen = float(node["budget_tok"] or 0) / 10000.0
        return (blocked_cnt * 10.0) + scout_boost + risk_w - birth_offset - fail_pen - budget_pen

    def refresh_1hop_ancestors(self, node_id: str, cur_ms: int | None = None) -> None:
        t = cur_ms if cur_ms is not None else now_ms()
        rows = self.conn.execute(
            "SELECT DISTINCT dst_id FROM edges WHERE src_id = ? UNION SELECT DISTINCT src_id FROM edges WHERE dst_id = ?;",
            (node_id, node_id),
        ).fetchall()
        for r in rows:
            n = self.conn.execute("SELECT * FROM nodes WHERE id = ?;", (r[0],)).fetchone()
            if n:
                prio = self._compute_priority(n)
                self.conn.execute(
                    "UPDATE nodes SET priority_score = ?, updated_at = ? WHERE id = ?;",
                    (prio, t, r[0]),
                )

    def stale_cascade(self, root_id: str, actor_id: str = "system", cur_ms: int | None = None) -> list[str]:
        """Transitive downstream stale propagation with visited set (handles diamond DAGs)."""
        t = cur_ms if cur_ms is not None else now_ms()
        q: deque[str] = deque([root_id])
        visited: set[str] = {root_id}
        staled: list[str] = []

        while q:
            cur = q.popleft()
            dependents = self.conn.execute(
                "SELECT src_id FROM edges WHERE dst_id = ? AND rel = 'depends_on';",
                (cur,),
            ).fetchall()
            for row in dependents:
                dep_nid = row[0]
                if dep_nid in visited:
                    continue
                visited.add(dep_nid)
                prev = self.conn.execute("SELECT computed_state FROM nodes WHERE id = ?;", (dep_nid,)).fetchone()
                if prev and prev["computed_state"] == "sealed":
                    new_state = self.recompute_node(dep_nid, t)
                    if new_state == "stale":
                        self.append_event(dep_nid, actor_id, "system", "stale_cascade", {"cause": cur}, t)
                        staled.append(dep_nid)
                q.append(dep_nid)
        return staled

    def build_capsule(self, node_id: str, max_tokens: int = 250, cur_ms: int | None = None) -> str:
        """2-query batched CapsuleBuilder."""
        t = cur_ms if cur_ms is not None else now_ms()
        row = self.conn.execute(
            """
            SELECT n.*, l.holder_id, l.fencing_token, l.expires_at,
                   (SELECT dst_id FROM edges WHERE src_id = n.id AND rel = 'parent' LIMIT 1) AS parent_id,
                   (SELECT dst_id FROM edges WHERE src_id = n.id AND rel = 'supersedes' LIMIT 1) AS supersedes_id
            FROM nodes n
            LEFT JOIN leases l ON l.node_id = n.id AND l.expires_at > ?
            WHERE n.id = ?;
            """,
            (t, node_id),
        ).fetchone()
        if row is None:
            raise FrelloError("ERR_UNKNOWN_NODE", f"id={node_id}")

        deps_rows = self.conn.execute(
            """
            SELECT d.id, d.computed_state,
                   COALESCE((SELECT sha256 FROM evidence ev WHERE ev.node_id = d.id ORDER BY ev.created_at DESC, ev.id DESC LIMIT 1), '') AS sha,
                   COALESCE((SELECT summary FROM evidence ev WHERE ev.node_id = d.id ORDER BY ev.created_at DESC, ev.id DESC LIMIT 1), '') AS summary
            FROM edges e
            JOIN nodes d ON d.id = e.dst_id
            WHERE e.src_id = ? AND e.rel = 'depends_on'
            ORDER BY d.id;
            """,
            (node_id,),
        ).fetchall()

        parent_tuple = None
        if row["parent_id"]:
            pr = self.conn.execute(
                "SELECT id, goal, predicate FROM nodes WHERE id = ?;", (row["parent_id"],)
            ).fetchone()
            if pr:
                parent_tuple = (pr["id"], pr["goal"], pr["predicate"])

        # Query 2: FTS5 or node-bound dead_paths
        dead_rows = self.conn.execute(
            "SELECT approach, failure_reason, evidence_sha FROM dead_paths WHERE node_id = ? ORDER BY created_at DESC LIMIT 3;",
            (node_id,),
        ).fetchall()
        if len(dead_rows) < 3 and row["tags"]:
            terms = " OR ".join(f'"{t.strip().replace(chr(34), chr(34)*2)}"' for t in row["tags"].split(",") if t.strip())
            if terms:
                fts_rows = self.conn.execute(
                    "SELECT approach, failure_reason, evidence_sha FROM dead_paths_fts WHERE dead_paths_fts MATCH ? LIMIT 3;",
                    (terms,),
                ).fetchall()
                seen = {r["approach"] for r in dead_rows}
                dead_rows = list(dead_rows) + [r for r in fts_rows if r["approach"] not in seen]

        lease_obj = None
        if row["holder_id"]:
            ttl_min = max(0, int((int(row["expires_at"]) - t) // 60000))
            lease_obj = CapsuleLease(row["holder_id"], int(row["fencing_token"]), ttl_min)

        data = CapsuleData(
            node=CapsuleNode(
                id=row["id"],
                kind=row["kind"],
                state=row["computed_state"],
                goal=row["goal"],
                predicate=row["predicate"],
                constraints=row["constraints"],
                kill_test=row["kill_test"],
                budget_tok=int(row["budget_tok"] or 50000),
                risk=row["risk"] or "low",
                parent_id=row["parent_id"],
                dep_ids=tuple(d["id"] for d in deps_rows),
                supersedes_id=row["supersedes_id"],
            ),
            lease=lease_obj,
            parent=parent_tuple,
            deps=[CapsuleDepInfo(d["id"], d["computed_state"], d["sha"], d["summary"]) for d in deps_rows],
            dead_paths=[CapsuleDeadPath(d["approach"], d["failure_reason"], d["evidence_sha"]) for d in dead_rows[:3]],
        )
        return CapsuleBuilder.build(data, max_tokens=max_tokens)

    def rebuild_projections(self, as_of_ts: int | None = None) -> dict[str, str]:
        """Deterministic replay of events up to as_of_ts."""
        t = as_of_ts if as_of_ts is not None else now_ms()
        events = self.conn.execute("SELECT * FROM events WHERE ts <= ? ORDER BY seq ASC;", (t,)).fetchall()
        # Reset materialized state (keep events & cas_blobs)
        self.conn.execute("BEGIN IMMEDIATE;")
        try:
            self.conn.execute("DELETE FROM leases;")
            self.conn.execute("DELETE FROM edges;")
            self.conn.execute("DELETE FROM evidence;")
            self.conn.execute("DELETE FROM dead_paths;")
            self.conn.execute("DELETE FROM dead_paths_fts;")
            self.conn.execute("DELETE FROM nodes;")
            self.conn.execute("DELETE FROM nodes_fts;")
            self.conn.execute("UPDATE sequences SET val = 0 WHERE name = 'fence';")

            for ev in events:
                op = ev["op"]
                nid = ev["node_id"]
                ts = int(ev["ts"])
                payload = json.loads(ev["payload"])
                args = payload.get("args", {})
                if op == "seed":
                    self.create_node(nid, args.get("kind", "intent"), args["goal"], args.get("predicate", ""), ts=ts)
                elif op == "grow":
                    for ch in args.get("children", []):
                        self.create_node(
                            ch["id"],
                            ch.get("kind", "task"),
                            ch["goal"],
                            ch.get("predicate", ""),
                            ch.get("kill_test", ""),
                            ch.get("constraints", ""),
                            ch.get("tags", ""),
                            int(ch.get("budget_tok", 50000)),
                            ch.get("risk", "low"),
                            ch.get("required_caps", ""),
                            ts=ts,
                        )
                        self.add_edge(ch["id"], nid, "parent", ts=ts)
                elif op == "link":
                    self.add_edge(nid, args["dst_id"], args["rel"], args.get("meta", ""), ts=ts)
                elif op == "claim":
                    fence = int(ev["fencing_token"] or 1)
                    self.conn.execute("UPDATE sequences SET val = MAX(val, ?) WHERE name = 'fence';", (fence,))
                    ttl_ms = int(args.get("ttl_sec", 900)) * 1000
                    if ts + ttl_ms > t:
                        self.conn.execute(
                            """
                            INSERT OR REPLACE INTO leases(node_id, holder_id, lease_kind, fencing_token, acquired_at, heartbeat_at, expires_at)
                            VALUES (?, ?, ?, ?, ?, ?, ?);
                            """,
                            (nid, ev["actor_id"], args.get("lease_kind", "work"), fence, ts, ts, ts + ttl_ms),
                        )
                elif op == "yield":
                    self.conn.execute("DELETE FROM leases WHERE node_id = ?;", (nid,))
                elif op == "submit":
                    self.conn.execute("DELETE FROM leases WHERE node_id = ? AND lease_kind = 'work';", (nid,))
                    for sha in args.get("evidence_shas", []):
                        self.conn.execute(
                            """
                            INSERT OR IGNORE INTO evidence(node_id, sha256, kind, summary, inputs_hash, created_by, created_at)
                            VALUES (?, ?, ?, ?, ?, ?, ?);
                            """,
                            (nid, sha, args.get("kind", "artifact"), args.get("summary", ""), args.get("inputs_hash", ""), ev["actor_id"], ts),
                        )
                elif op == "verify":
                    self.conn.execute("DELETE FROM leases WHERE node_id = ? AND lease_kind = 'verify';", (nid,))
                    if args.get("verdict") == "fail":
                        self.conn.execute("UPDATE nodes SET fail_count = fail_count + 1 WHERE id = ?;", (nid,))
                    elif args.get("verdict") == "pass":
                        ihash = args.get("inputs_hash", "")
                        if ihash:
                            self.conn.execute(
                                "UPDATE evidence SET inputs_hash = ? WHERE node_id = ?;",
                                (ihash, nid),
                            )
                elif op == "dead":
                    tags = args.get("domain_tags", "")
                    self.conn.execute(
                        "INSERT OR IGNORE INTO dead_paths(node_id, domain_tags, approach, failure_reason, evidence_sha, created_at) VALUES (?, ?, ?, ?, ?, ?);",
                        (nid, tags, args["approach"], args["reason"], args.get("evidence_sha", ""), ts),
                    )
                    self.conn.execute(
                        "INSERT INTO dead_paths_fts(domain_tags, approach, failure_reason) VALUES (?, ?, ?);",
                        (tags, args["approach"], args["reason"]),
                    )
                elif op == "human_choice":
                    self.create_node(
                        nid,
                        "question",
                        args.get("question_text", nid),
                        predicate='judge("human_answered")',
                        constraints=args.get("options", ""),
                        tags=args.get("category", ""),
                        ts=ts,
                    )
                    if args.get("parent_task_id"):
                        self.add_edge(args["parent_task_id"], nid, "depends_on", ts=ts)
                elif op == "supersede":
                    new_id = args["new_id"]
                    self.create_node(new_id, args.get("kind", "task"), args["goal"], args.get("predicate", ""), ts=ts)
                    self.add_edge(new_id, nid, "supersedes", args.get("reason", ""), ts=ts)

            all_nodes = self.conn.execute("SELECT id FROM nodes;").fetchall()
            res: dict[str, str] = {}
            for r in all_nodes:
                res[r[0]] = self.recompute_node(r[0], cur_ms=t)
            self.conn.execute("COMMIT;")
            return res
        except Exception:
            if self.conn.in_transaction:
                self.conn.execute("ROLLBACK;")
            raise
