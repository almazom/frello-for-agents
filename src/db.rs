//! SQLite WAL + FTS5 storage layer (100% schema-compatible with frello Python v0.1.3).

use crate::capsule::{build_capsule, CapsuleData, CapsuleDeadPath, CapsuleDepInfo, CapsuleLease, CapsuleNode};
use crate::errors::{FrelloError, Result};
use crate::ir::{validate_node_id, validate_text_limit, VALID_KINDS, VALID_RELS};
use rusqlite::{params, Connection, OptionalExtension};
use serde_json::Value;
use sha2::{Digest, Sha256};
use std::collections::{HashSet, VecDeque};
use std::path::{Path, PathBuf};
use std::time::{SystemTime, UNIX_EPOCH};

pub const SCHEMA_SQL: &str = r#"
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
"#;

pub fn now_ms() -> i64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_millis() as i64)
        .unwrap_or(0)
}

pub fn fts_quote(term: &str) -> String {
    format!("\"{}\"", term.replace('"', "\"\""))
}

pub struct FrelloDB {
    pub db_path: PathBuf,
    pub conn: Connection,
}

impl FrelloDB {
    pub fn open(db_path: impl AsRef<Path>) -> Result<Self> {
        let p = db_path.as_ref().to_path_buf();
        if let Some(parent) = p.parent() {
            std::fs::create_dir_all(parent)?;
        }
        let conn = Connection::open(&p)?;
        conn.execute_batch(
            "PRAGMA busy_timeout = 5000;
             PRAGMA synchronous = NORMAL;
             PRAGMA journal_size_limit = 67108864;
             PRAGMA foreign_keys = ON;",
        )?;
        Ok(Self { db_path: p, conn })
    }

    pub fn init_schema(&self) -> Result<()> {
        self.conn.execute_batch("PRAGMA journal_mode = WAL;")?;
        self.conn.execute_batch(SCHEMA_SQL)?;
        self.conn.execute(
            "INSERT OR IGNORE INTO schema_migrations(version, applied_at) VALUES (1, ?1);",
            params![now_ms()],
        )?;
        Ok(())
    }

    pub fn next_seq(&self, name: &str) -> Result<i64> {
        let res: Option<i64> = self
            .conn
            .query_row(
                "UPDATE sequences SET val = val + 1 WHERE name = ?1 RETURNING val;",
                params![name],
                |r| r.get(0),
            )
            .optional()?;
        match res {
            Some(v) => Ok(v),
            None => {
                self.conn
                    .execute("INSERT INTO sequences(name, val) VALUES (?1, 1);", params![name])?;
                Ok(1)
            }
        }
    }

    pub fn check_idempotency(&self, actor_id: &str, key: Option<&str>) -> Result<Option<i64>> {
        let Some(k) = key else { return Ok(None) };
        let row = self
            .conn
            .query_row(
                "SELECT seq FROM events WHERE actor_id = ?1 AND idempotency_key = ?2;",
                params![actor_id, k],
                |r| r.get::<_, i64>(0),
            )
            .optional()?;
        Ok(row)
    }

    #[allow(clippy::too_many_arguments)]
    pub fn append_event(
        &self,
        node_id: &str,
        actor_id: &str,
        actor_role: &str,
        op: &str,
        payload: &Value,
        ts: i64,
        fencing_token: Option<i64>,
        idempotency_key: Option<&str>,
    ) -> Result<i64> {
        let raw = serde_json::to_string(payload).unwrap_or_else(|_| "{}".to_string());
        let seq: i64 = self.conn.query_row(
            "INSERT INTO events(schema_ver, node_id, actor_id, actor_role, op, fencing_token, idempotency_key, payload, ts)
             VALUES (1, ?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8) RETURNING seq;",
            params![node_id, actor_id, actor_role, op, fencing_token, idempotency_key, raw, ts],
            |r| r.get(0),
        )?;
        Ok(seq)
    }

    #[allow(clippy::too_many_arguments)]
    pub fn create_node(
        &self,
        node_id: &str,
        kind: &str,
        goal: &str,
        predicate: &str,
        kill_test: &str,
        constraints: &str,
        tags: &str,
        budget_tok: i64,
        risk: &str,
        required_caps: &str,
        ts: i64,
    ) -> Result<()> {
        validate_node_id(node_id)?;
        if !VALID_KINDS.contains(&kind) {
            return Err(FrelloError::new("ERR_DSL_SYNTAX", format!("invalid kind={kind}")));
        }
        validate_text_limit("goal", goal, 120)?;
        validate_text_limit("predicate", predicate, 240)?;
        validate_text_limit("kill_test", kill_test, 160)?;
        validate_text_limit("constraints", constraints, 160)?;
        self.conn.execute(
            "INSERT INTO nodes(id, kind, goal, predicate, kill_test, constraints, tags, budget_tok, risk, required_caps, computed_state, created_at, updated_at)
             VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9, ?10, 'forming', ?11, ?11);",
            params![node_id, kind, goal, predicate, kill_test, constraints, tags, budget_tok, risk, required_caps, ts],
        )?;
        self.conn.execute(
            "INSERT INTO nodes_fts(id, goal, constraints, tags) VALUES (?1, ?2, ?3, ?4);",
            params![node_id, goal, constraints, tags],
        )?;
        Ok(())
    }

    pub fn add_edge(&self, src_id: &str, dst_id: &str, rel: &str, meta: &str, ts: i64) -> Result<()> {
        if !VALID_RELS.contains(&rel) {
            return Err(FrelloError::new("ERR_DSL_SYNTAX", format!("invalid rel={rel}")));
        }
        if src_id == dst_id {
            return Err(FrelloError::new("ERR_CYCLE_DETECTED", format!("path={src_id}->{dst_id}")));
        }
        for nid in [src_id, dst_id] {
            let exists: Option<i64> = self
                .conn
                .query_row("SELECT 1 FROM nodes WHERE id = ?1;", params![nid], |r| r.get(0))
                .optional()?;
            if exists.is_none() {
                return Err(FrelloError::new("ERR_UNKNOWN_NODE", format!("id={nid}")));
            }
        }
        if let Some(path) = self.find_path(dst_id, src_id)? {
            let mut full = vec![src_id.to_string()];
            full.extend(path);
            return Err(FrelloError::new("ERR_CYCLE_DETECTED", format!("path={}", full.join("->"))));
        }
        self.conn.execute(
            "INSERT OR IGNORE INTO edges(src_id, dst_id, rel, meta, created_at) VALUES (?1, ?2, ?3, ?4, ?5);",
            params![src_id, dst_id, rel, meta, ts],
        )?;
        Ok(())
    }

    fn find_path(&self, start: &str, target: &str) -> Result<Option<Vec<String>>> {
        let mut q: VecDeque<(String, Vec<String>)> = VecDeque::new();
        q.push_back((start.to_string(), vec![start.to_string()]));
        let mut visited: HashSet<String> = HashSet::new();
        visited.insert(start.to_string());
        while let Some((cur, path)) = q.pop_front() {
            if cur == target {
                return Ok(Some(path));
            }
            let mut stmt = self
                .conn
                .prepare("SELECT dst_id FROM edges WHERE src_id = ?1 AND rel IN ('parent','depends_on','supersedes');")?;
            let rows = stmt.query_map(params![cur], |r| r.get::<_, String>(0))?;
            for r in rows {
                let nxt = r?;
                if nxt == target {
                    let mut p = path.clone();
                    p.push(nxt);
                    return Ok(Some(p));
                }
                if visited.insert(nxt.clone()) {
                    let mut p = path.clone();
                    p.push(nxt.clone());
                    q.push_back((nxt, p));
                }
            }
        }
        Ok(None)
    }

    pub fn compute_inputs_hash(&self, node_id: &str) -> Result<String> {
        let row: Option<(String, String, String)> = self
            .conn
            .query_row(
                "SELECT goal, predicate, constraints FROM nodes WHERE id = ?1;",
                params![node_id],
                |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?)),
            )
            .optional()?;
        let Some((goal, pred, cons)) = row else {
            return Ok(String::new());
        };
        let mut stmt = self.conn.prepare(
            "SELECT e.dst_id, n.computed_state,
                    COALESCE((SELECT sha256 FROM evidence ev WHERE ev.node_id = e.dst_id ORDER BY ev.created_at DESC, ev.id DESC LIMIT 1), '')
             FROM edges e JOIN nodes n ON n.id = e.dst_id
             WHERE e.src_id = ?1 AND e.rel = 'depends_on' ORDER BY e.dst_id;",
        )?;
        let deps: Vec<String> = stmt
            .query_map(params![node_id], |r| {
                Ok(format!(
                    "{}:{}:{}",
                    r.get::<_, String>(0)?,
                    r.get::<_, String>(1)?,
                    r.get::<_, String>(2)?
                ))
            })?
            .collect::<rusqlite::Result<Vec<_>>>()?;
        let raw = format!("{goal}|{pred}|{cons}|{}", deps.join(","));
        let mut hasher = Sha256::new();
        hasher.update(raw.as_bytes());
        Ok(format!("{:x}", hasher.finalize()))
    }

    pub fn recompute_node(&self, node_id: &str, cur_ms: i64) -> Result<String> {
        let (kind, goal, pred, risk, budget_tok, fail_count, created_at): (
            String, String, String, String, i64, i64, i64
        ) = self
            .conn
            .query_row(
                "SELECT kind, goal, predicate, risk, COALESCE(budget_tok, 50000), fail_count, created_at FROM nodes WHERE id = ?1;",
                params![node_id],
                |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?, r.get(3)?, r.get(4)?, r.get(5)?, r.get(6)?)),
            )
            .optional()?
            .ok_or_else(|| FrelloError::new("ERR_UNKNOWN_NODE", format!("id={node_id}")))?;

        let state = self.evaluate_state(node_id, &kind, &goal, &pred, fail_count, cur_ms)?;
        let prio = self.compute_priority(node_id, &kind, &risk, budget_tok, fail_count, created_at)?;
        self.conn.execute(
            "UPDATE nodes SET computed_state = ?1, priority_score = ?2, updated_at = ?3 WHERE id = ?4;",
            params![state, prio, cur_ms, node_id],
        )?;
        Ok(state)
    }

    fn evaluate_state(
        &self,
        nid: &str,
        kind: &str,
        goal: &str,
        pred: &str,
        fail_count: i64,
        cur_ms: i64,
    ) -> Result<String> {
        if self.has_row("SELECT 1 FROM events WHERE node_id = ?1 AND op = 'gc_prune' LIMIT 1;", nid)? {
            return Ok("archived".to_string());
        }
        if self.has_row("SELECT 1 FROM edges WHERE dst_id = ?1 AND rel = 'supersedes' LIMIT 1;", nid)? {
            return Ok("superseded".to_string());
        }
        if self.has_row("SELECT 1 FROM events WHERE node_id = ?1 AND op = 'abandon' LIMIT 1;", nid)? {
            return Ok("abandoned".to_string());
        }

        let last_claim: i64 = self.conn.query_row(
            "SELECT COALESCE(MAX(seq), 0) FROM events WHERE node_id = ?1 AND op IN ('claim','stale_cascade');",
            params![nid],
            |r| r.get(0),
        )?;
        let last_submit_seq: i64 = self
            .conn
            .query_row(
                "SELECT seq FROM events WHERE node_id = ?1 AND op = 'submit' ORDER BY seq DESC LIMIT 1;",
                params![nid],
                |r| r.get(0),
            )
            .optional()?
            .unwrap_or(0);
        let last_ver: Option<(i64, String)> = self
            .conn
            .query_row(
                "SELECT seq, payload FROM events WHERE node_id = ?1 AND op = 'verify' ORDER BY seq DESC LIMIT 1;",
                params![nid],
                |r| Ok((r.get(0)?, r.get(1)?)),
            )
            .optional()?;
        let last_ver_seq = last_ver.as_ref().map(|(s, _)| *s).unwrap_or(0);

        if last_submit_seq > last_claim && last_submit_seq > last_ver_seq {
            return Ok("verifying".to_string());
        }

        let lease_exp: Option<i64> = self
            .conn
            .query_row(
                "SELECT expires_at FROM leases WHERE node_id = ?1 AND lease_kind = 'work';",
                params![nid],
                |r| r.get(0),
            )
            .optional()?;
        if lease_exp.unwrap_or(0) > cur_ms {
            return Ok("claimed".to_string());
        }

        if let Some((vseq, vraw)) = last_ver {
            if vseq > last_claim {
                let vjson: Value = serde_json::from_str(&vraw).unwrap_or(Value::Null);
                let verdict = vjson.pointer("/args/verdict").and_then(|v| v.as_str()).unwrap_or("");
                if verdict == "pass" {
                    if self.has_unsealed_dep(nid)? {
                        return Ok("stale".to_string());
                    }
                    let ev_hash: Option<String> = self
                        .conn
                        .query_row(
                            "SELECT inputs_hash FROM evidence WHERE node_id = ?1 ORDER BY created_at DESC, id DESC LIMIT 1;",
                            params![nid],
                            |r| r.get(0),
                        )
                        .optional()?;
                    let rec_hash = ev_hash
                        .filter(|s| !s.is_empty())
                        .or_else(|| vjson.pointer("/args/inputs_hash").and_then(|v| v.as_str()).map(String::from))
                        .unwrap_or_default();
                    if !rec_hash.is_empty() && rec_hash != self.compute_inputs_hash(nid)? {
                        return Ok("stale".to_string());
                    }
                    return Ok("sealed".to_string());
                }
            }
        }

        if fail_count >= 3 || self.has_unsealed_dep(nid)? {
            return Ok("blocked".to_string());
        }

        if kind == "epic" || kind == "intent" {
            let (total_ch, sealed_ch): (i64, i64) = self.conn.query_row(
                "SELECT COUNT(*), COALESCE(SUM(CASE WHEN c.computed_state = 'sealed' THEN 1 ELSE 0 END), 0)
                 FROM edges e JOIN nodes c ON c.id = e.src_id
                 WHERE e.dst_id = ?1 AND e.rel = 'parent';",
                params![nid],
                |r| Ok((r.get(0)?, r.get(1)?)),
            )?;
            if total_ch > 0 && sealed_ch == total_ch {
                return Ok("sealed".to_string());
            }
            if total_ch == 0 && pred.is_empty() {
                return Ok("forming".to_string());
            }
        }

        if !goal.is_empty() && (!pred.is_empty() || kind == "epic" || kind == "intent") {
            return Ok("ready".to_string());
        }
        Ok("forming".to_string())
    }

    fn has_row(&self, sql: &str, nid: &str) -> Result<bool> {
        let r: Option<i64> = self.conn.query_row(sql, params![nid], |r| r.get(0)).optional()?;
        Ok(r.is_some())
    }

    fn has_unsealed_dep(&self, nid: &str) -> Result<bool> {
        self.has_row(
            "SELECT 1 FROM edges e JOIN nodes d ON d.id = e.dst_id
             WHERE e.src_id = ?1 AND e.rel = 'depends_on' AND d.computed_state != 'sealed' LIMIT 1;",
            nid,
        )
    }

    fn compute_priority(
        &self,
        nid: &str,
        kind: &str,
        risk: &str,
        budget_tok: i64,
        fail_count: i64,
        created_at: i64,
    ) -> Result<f64> {
        let blocked_cnt: i64 = self.conn.query_row(
            "SELECT COUNT(*) FROM edges WHERE dst_id = ?1 AND rel = 'depends_on';",
            params![nid],
            |r| r.get(0),
        )?;
        let scout_boost = if kind == "scout" { 25.0 } else { 0.0 };
        let risk_w = match risk {
            "med" => 3.0,
            "high" => 6.0,
            "critical" => 10.0,
            _ => 1.0,
        };
        Ok((blocked_cnt as f64 * 10.0) + scout_boost + risk_w
            - (created_at as f64 / 120_000.0)
            - (fail_count as f64 * 15.0)
            - (budget_tok as f64 / 10_000.0))
    }

    pub fn stale_cascade(&self, root_id: &str, actor_id: &str, cur_ms: i64) -> Result<Vec<String>> {
        let mut q = VecDeque::new();
        q.push_back(root_id.to_string());
        let mut visited = HashSet::new();
        visited.insert(root_id.to_string());
        let mut staled = Vec::new();
        while let Some(cur) = q.pop_front() {
            let mut stmt = self
                .conn
                .prepare("SELECT src_id FROM edges WHERE dst_id = ?1 AND rel = 'depends_on';")?;
            let deps: Vec<String> = stmt
                .query_map(params![cur], |r| r.get(0))?
                .collect::<rusqlite::Result<Vec<_>>>()?;
            for dep_nid in deps {
                if !visited.insert(dep_nid.clone()) {
                    continue;
                }
                let prev: Option<String> = self
                    .conn
                    .query_row(
                        "SELECT computed_state FROM nodes WHERE id = ?1;",
                        params![dep_nid],
                        |r| r.get(0),
                    )
                    .optional()?;
                if prev.as_deref() == Some("sealed") {
                    let ns = self.recompute_node(&dep_nid, cur_ms)?;
                    if ns == "stale" {
                        let p = serde_json::json!({"cause": cur});
                        self.append_event(&dep_nid, actor_id, "system", "stale_cascade", &p, cur_ms, None, None)?;
                        staled.push(dep_nid.clone());
                    }
                }
                q.push_back(dep_nid);
            }
        }
        Ok(staled)
    }

    pub fn build_capsule(&self, node_id: &str, max_tokens: usize, cur_ms: i64) -> Result<String> {
        let row = self
            .conn
            .query_row(
                "SELECT n.id, n.kind, n.computed_state, n.goal, n.predicate, n.constraints, n.kill_test, n.tags,
                        COALESCE(n.budget_tok, 50000), COALESCE(n.risk, 'low'),
                        l.holder_id, l.fencing_token, l.expires_at,
                        (SELECT dst_id FROM edges WHERE src_id = n.id AND rel = 'parent' LIMIT 1),
                        (SELECT dst_id FROM edges WHERE src_id = n.id AND rel = 'supersedes' LIMIT 1)
                 FROM nodes n
                 LEFT JOIN leases l ON l.node_id = n.id AND l.expires_at > ?1
                 WHERE n.id = ?2;",
                params![cur_ms, node_id],
                |r| {
                    Ok((
                        r.get::<_, String>(0)?,
                        r.get::<_, String>(1)?,
                        r.get::<_, String>(2)?,
                        r.get::<_, String>(3)?,
                        r.get::<_, String>(4)?,
                        r.get::<_, String>(5)?,
                        r.get::<_, String>(6)?,
                        r.get::<_, String>(7)?,
                        r.get::<_, i64>(8)?,
                        r.get::<_, String>(9)?,
                        r.get::<_, Option<String>>(10)?,
                        r.get::<_, Option<i64>>(11)?,
                        r.get::<_, Option<i64>>(12)?,
                        r.get::<_, Option<String>>(13)?,
                        r.get::<_, Option<String>>(14)?,
                    ))
                },
            )
            .optional()?
            .ok_or_else(|| FrelloError::new("ERR_UNKNOWN_NODE", format!("id={node_id}")))?;

        let (id, kind, state, goal, pred, cons, ktest, tags, btok, risk, lholder, lfence, lexp, pid, sid) = row;

        let mut dstmt = self.conn.prepare(
            "SELECT d.id, d.computed_state,
                    COALESCE((SELECT sha256 FROM evidence ev WHERE ev.node_id = d.id ORDER BY ev.created_at DESC, ev.id DESC LIMIT 1), ''),
                    COALESCE((SELECT summary FROM evidence ev WHERE ev.node_id = d.id ORDER BY ev.created_at DESC, ev.id DESC LIMIT 1), '')
             FROM edges e JOIN nodes d ON d.id = e.dst_id
             WHERE e.src_id = ?1 AND e.rel = 'depends_on' ORDER BY d.id;",
        )?;
        let deps: Vec<CapsuleDepInfo> = dstmt
            .query_map(params![node_id], |r| {
                Ok(CapsuleDepInfo {
                    node_id: r.get(0)?,
                    state: r.get(1)?,
                    evidence_sha: r.get(2)?,
                    summary: r.get(3)?,
                })
            })?
            .collect::<rusqlite::Result<Vec<_>>>()?;

        let parent = if let Some(ref p) = pid {
            self.conn
                .query_row(
                    "SELECT id, goal, predicate FROM nodes WHERE id = ?1;",
                    params![p],
                    |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?)),
                )
                .optional()?
        } else {
            None
        };

        let mut dpstmt = self.conn.prepare(
            "SELECT approach, failure_reason, evidence_sha FROM dead_paths WHERE node_id = ?1 ORDER BY created_at DESC LIMIT 3;",
        )?;
        let mut dead_paths: Vec<CapsuleDeadPath> = dpstmt
            .query_map(params![node_id], |r| {
                Ok(CapsuleDeadPath {
                    approach: r.get(0)?,
                    reason: r.get(1)?,
                    evidence_sha: r.get(2)?,
                })
            })?
            .collect::<rusqlite::Result<Vec<_>>>()?;

        if dead_paths.len() < 3 && !tags.is_empty() {
            let terms: Vec<String> = tags
                .split(',')
                .map(str::trim)
                .filter(|s| !s.is_empty())
                .map(fts_quote)
                .collect();
            if !terms.is_empty() {
                let q = terms.join(" OR ");
                if let Ok(mut fstmt) = self.conn.prepare(
                    "SELECT approach, failure_reason, '' FROM dead_paths_fts WHERE dead_paths_fts MATCH ?1 LIMIT 3;",
                ) {
                    if let Ok(rows) = fstmt.query_map(params![q], |r| {
                        Ok(CapsuleDeadPath {
                            approach: r.get(0)?,
                            reason: r.get(1)?,
                            evidence_sha: r.get(2)?,
                        })
                    }) {
                        let seen: HashSet<String> = dead_paths.iter().map(|d| d.approach.clone()).collect();
                        for r in rows.flatten() {
                            if !seen.contains(&r.approach) && dead_paths.len() < 3 {
                                dead_paths.push(r);
                            }
                        }
                    }
                }
            }
        }

        let lease = match (lholder, lfence, lexp) {
            (Some(h), Some(f), Some(e)) => Some(CapsuleLease {
                holder_id: h,
                fencing_token: f,
                ttl_min: ((e - cur_ms) / 60_000).max(0),
            }),
            _ => None,
        };

        let dep_ids = deps.iter().map(|d| d.node_id.clone()).collect();
        let data = CapsuleData {
            node: CapsuleNode {
                id,
                kind,
                state,
                goal,
                predicate: pred,
                constraints: cons,
                kill_test: ktest,
                budget_tok: btok,
                risk,
                parent_id: pid,
                dep_ids,
                supersedes_id: sid,
            },
            lease,
            parent,
            deps,
            dead_paths,
        };
        Ok(build_capsule(&data, max_tokens))
    }
}
