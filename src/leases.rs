//! Atomic leases, fencing tokens, role-aware pull queue, and independent verification.

use crate::cas::CASStore;
use crate::db::{now_ms, FrelloDB};
use crate::errors::{FrelloError, Result};
use crate::ir::{validate_sha256, validate_text_limit};
use rusqlite::{params, OptionalExtension};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use uuid::Uuid;

#[derive(Debug, Clone)]
pub struct NextCandidate {
    pub id: String,
    pub kind: String,
    pub state: String,
    pub priority_score: f64,
    pub goal: String,
}

impl NextCandidate {
    pub fn to_dsl(&self) -> String {
        format!(
            "N:{} K:{} S:{} PRIO:{:.1} G:{}",
            self.id,
            self.kind,
            self.state,
            self.priority_score,
            crate::capsule::sanitize_dsl_field(&self.goal)
        )
    }
}

pub fn next_tasks(
    db: &FrelloDB,
    actor_id: &str,
    role: &str,
    caps: &[String],
    max_tok: Option<i64>,
    limit: usize,
    cursor: usize,
    cur_ms: i64,
) -> Result<Vec<NextCandidate>> {
    let clamped = limit.clamp(1, 20);
    let mut stmt = match role {
        "worker" => db.conn.prepare(
            "SELECT n.id, n.kind, n.computed_state, n.priority_score, n.goal, n.required_caps, COALESCE(n.budget_tok, 50000)
             FROM nodes n LEFT JOIN leases l ON l.node_id = n.id
             WHERE n.kind IN ('task','scout')
               AND (n.computed_state IN ('ready','stale') OR (n.computed_state = 'claimed' AND l.expires_at IS NOT NULL AND l.expires_at <= ?1))
             ORDER BY n.priority_score DESC, n.created_at ASC;",
        )?,
        "verifier" => db.conn.prepare(
            "SELECT n.id, n.kind, n.computed_state, n.priority_score, n.goal, n.required_caps, COALESCE(n.budget_tok, 50000)
             FROM nodes n LEFT JOIN leases l ON l.node_id = n.id AND l.lease_kind = 'verify' AND l.expires_at > ?1
             WHERE n.computed_state = 'verifying' AND l.node_id IS NULL
               AND COALESCE((SELECT actor_id FROM events e WHERE e.node_id = n.id AND e.op = 'submit' ORDER BY e.seq DESC LIMIT 1), '') != ?2
             ORDER BY n.priority_score DESC, n.created_at ASC;",
        )?,
        "planner" => db.conn.prepare(
            "SELECT n.id, n.kind, n.computed_state, n.priority_score, n.goal, n.required_caps, COALESCE(n.budget_tok, 50000)
             FROM nodes n
             WHERE (n.computed_state = 'blocked' AND n.fail_count >= 3)
                OR (n.computed_state = 'forming' AND NOT EXISTS (
                    SELECT 1 FROM edges e JOIN nodes d ON d.id = e.dst_id
                    WHERE e.src_id = n.id AND e.rel = 'depends_on' AND d.computed_state != 'sealed'
                ))
             ORDER BY n.priority_score DESC, n.created_at ASC;",
        )?,
        _ => return Err(FrelloError::new("ERR_DSL_SYNTAX", format!("unknown role={role}"))),
    };

    let collect = |r: &rusqlite::Row| {
        Ok((
            r.get::<_, String>(0)?,
            r.get::<_, String>(1)?,
            r.get::<_, String>(2)?,
            r.get::<_, f64>(3)?,
            r.get::<_, String>(4)?,
            r.get::<_, String>(5)?,
            r.get::<_, i64>(6)?,
        ))
    };

    let raw_rows: Vec<_> = match role {
        "worker" => stmt.query_map(params![cur_ms], collect)?.collect::<rusqlite::Result<_>>()?,
        "verifier" => stmt.query_map(params![cur_ms, actor_id], collect)?.collect::<rusqlite::Result<_>>()?,
        _ => stmt.query_map([], collect)?.collect::<rusqlite::Result<_>>()?,
    };

    let mut filtered = Vec::new();
    for (id, kind, state, prio, goal, req_caps, btok) in raw_rows {
        if role == "worker" && !caps.is_empty() {
            let ok = req_caps
                .split(',')
                .map(str::trim)
                .filter(|s| !s.is_empty())
                .all(|req| caps.iter().any(|c| c == req));
            if !ok {
                continue;
            }
        }
        if let Some(mt) = max_tok {
            if btok > mt {
                continue;
            }
        }
        filtered.push(NextCandidate {
            id,
            kind,
            state,
            priority_score: prio,
            goal,
        });
    }
    Ok(filtered.into_iter().skip(cursor).take(clamped).collect())
}

pub fn canonical_lease_kind(raw: &str) -> Result<&'static str> {
    match raw.trim() {
        "work" | "worker" => Ok("work"),
        "verify" | "verifier" => Ok("verify"),
        other => Err(FrelloError::new(
            "ERR_DSL_SYNTAX",
            format!("invalid lease role={other:?}; expected work|worker|verify|verifier"),
        )),
    }
}

pub fn claim_node(
    db: &FrelloDB,
    node_id: &str,
    actor_id: &str,
    lease_kind: &str,
    ttl_sec: i64,
    reenter: bool,
    max_capsule_tokens: usize,
    cur_ms: i64,
) -> Result<(i64, String)> {
    let lease_kind = canonical_lease_kind(lease_kind)?;
    if ttl_sec <= 0 {
        return Err(FrelloError::new("ERR_DSL_SYNTAX", format!("ttl must be > 0, got {ttl_sec}")));
    }
    let ttl_ms = ttl_sec * 1000;
    db.conn.execute_batch("BEGIN IMMEDIATE;")?;
    let res = (|| -> Result<i64> {
        let exists: Option<i64> = db
            .conn
            .query_row("SELECT 1 FROM nodes WHERE id = ?1;", params![node_id], |r| r.get(0))
            .optional()?;
        if exists.is_none() {
            return Err(FrelloError::new("ERR_UNKNOWN_NODE", format!("id={node_id}")));
        }
        let existing: Option<(String, String, i64, i64)> = db
            .conn
            .query_row(
                "SELECT holder_id, lease_kind, fencing_token, expires_at FROM leases WHERE node_id = ?1;",
                params![node_id],
                |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?, r.get(3)?)),
            )
            .optional()?;
        if let Some((holder, lkind, fence, exp)) = existing {
            if exp > cur_ms {
                if reenter && holder == actor_id && lkind == lease_kind {
                    return Ok(fence);
                }
                let rem = ((exp - cur_ms) / 1000).max(1);
                return Err(FrelloError::new("ERR_ALREADY_CLAIMED", format!("holder={holder} ttl={rem}s")));
            }
            let p = json!({"args": {"expired_fence": fence}});
            db.append_event(node_id, &holder, "system", "lease_expired", &p, cur_ms, None, None)?;
            db.conn.execute("DELETE FROM leases WHERE node_id = ?1;", params![node_id])?;
        }
        let state = db.recompute_node(node_id, cur_ms)?;
        let ok_state = if lease_kind == "work" {
            state == "ready" || state == "stale"
        } else {
            state == "verifying"
        };
        if !ok_state {
            return Err(FrelloError::new("ERR_ALREADY_CLAIMED", format!("node={node_id} state={state}")));
        }
        if lease_kind == "verify" {
            let sub_actor: Option<String> = db
                .conn
                .query_row(
                    "SELECT actor_id FROM events WHERE node_id = ?1 AND op = 'submit' ORDER BY seq DESC LIMIT 1;",
                    params![node_id],
                    |r| r.get(0),
                )
                .optional()?;
            if sub_actor.as_deref() == Some(actor_id) {
                return Err(FrelloError::new("ERR_SELF_VERIFY_FORBIDDEN", format!("node={node_id} actor={actor_id}")));
            }
        }
        let fence = db.next_seq("fence")?;
        db.conn.execute(
            "INSERT INTO leases(node_id, holder_id, lease_kind, fencing_token, acquired_at, heartbeat_at, expires_at)
             VALUES (?1, ?2, ?3, ?4, ?5, ?5, ?6);",
            params![node_id, actor_id, lease_kind, fence, cur_ms, cur_ms + ttl_ms],
        )?;
        let role = if lease_kind == "work" { "worker" } else { "verifier" };
        let p = json!({"args": {"ttl_sec": ttl_sec, "lease_kind": lease_kind}});
        db.append_event(node_id, actor_id, role, "claim", &p, cur_ms, Some(fence), None)?;
        db.recompute_node(node_id, cur_ms)?;
        Ok(fence)
    })();

    match res {
        Ok(fence) => {
            db.conn.execute_batch("COMMIT;")?;
            let cap = db.build_capsule(node_id, max_capsule_tokens, cur_ms)?;
            Ok((fence, cap))
        }
        Err(e) => {
            let _ = db.conn.execute_batch("ROLLBACK;");
            Err(e)
        }
    }
}

pub fn heartbeat_node(db: &FrelloDB, node_id: &str, fence: i64, extend_sec: i64, actor_id: &str) -> Result<i64> {
    if extend_sec <= 0 {
        return Err(FrelloError::new("ERR_DSL_SYNTAX", format!("ttl must be > 0, got {extend_sec}")));
    }
    let t = now_ms();
    let new_exp = t + extend_sec * 1000;
    let changed = db.conn.execute(
        "UPDATE leases SET heartbeat_at = ?1, expires_at = ?2
         WHERE node_id = ?3 AND fencing_token = ?4 AND holder_id = ?5 AND expires_at > ?1;",
        params![t, new_exp, node_id, fence, actor_id],
    )?;
    if changed == 0 {
        return Err(FrelloError::new("ERR_STALE_FENCE", format!("node={node_id} got=v{fence}")));
    }
    // Persist heartbeat event so replay restores extended lease TTL (Kimi #4).
    let p = json!({"args": {"extend_sec": extend_sec, "expires_at": new_exp}});
    db.append_event(node_id, actor_id, "worker", "heartbeat", &p, t, Some(fence), None)?;
    Ok(new_exp)
}

pub fn yield_node(db: &FrelloDB, node_id: &str, fence: i64, actor_id: &str, reason: &str) -> Result<String> {
    validate_text_limit("reason", reason, 100)?;
    let t = now_ms();
    db.conn.execute_batch("BEGIN IMMEDIATE;")?;
    let res = (|| -> Result<String> {
        let row: Option<(i64, String)> = db
            .conn
            .query_row(
                "SELECT fencing_token, holder_id FROM leases WHERE node_id = ?1;",
                params![node_id],
                |r| Ok((r.get(0)?, r.get(1)?)),
            )
            .optional()?;
        match row {
            Some((f, h)) if f == fence && h == actor_id => {}
            _ => return Err(FrelloError::new("ERR_STALE_FENCE", format!("node={node_id} got=v{fence}"))),
        }
        db.conn.execute("DELETE FROM leases WHERE node_id = ?1;", params![node_id])?;
        let p = json!({"args": {"reason": reason}});
        db.append_event(node_id, actor_id, "worker", "yield", &p, t, Some(fence), None)?;
        db.recompute_node(node_id, t)
    })();
    match res {
        Ok(st) => {
            db.conn.execute_batch("COMMIT;")?;
            Ok(st)
        }
        Err(e) => {
            let _ = db.conn.execute_batch("ROLLBACK;");
            Err(e)
        }
    }
}

#[allow(clippy::too_many_arguments)]
pub fn submit_node(
    db: &FrelloDB,
    node_id: &str,
    fence: i64,
    actor_id: &str,
    evidence_shas: &[String],
    summary: &str,
    kind: &str,
    tokens_used: i64,
    idemp: Option<&str>,
    cas: Option<&CASStore>,
) -> Result<i64> {
    if evidence_shas.is_empty() {
        return Err(FrelloError::new("ERR_EMPTY_EVIDENCE", format!("node={node_id}")));
    }
    validate_text_limit("summary", summary, 160)?;
    for s in evidence_shas {
        validate_sha256(s)?;
    }
    let t = now_ms();
    let payload_for_hash = json!({"args": {"evidence_shas": evidence_shas, "summary": summary, "kind": kind}});
    let req_hash = FrelloDB::canonical_request_hash("submit", node_id, &payload_for_hash);

    db.conn.execute_batch("BEGIN IMMEDIATE;")?;
    let res = (|| -> Result<i64> {
        // Kimi #3: check idempotency strictly by (actor_id, key, request_hash) — never by bare fence.
        if let Some(prev_seq) = db.check_idempotency(actor_id, idemp, &req_hash)? {
            return Ok(prev_seq);
        }
        let lease: Option<(i64, String, i64)> = db
            .conn
            .query_row(
                "SELECT fencing_token, holder_id, expires_at FROM leases WHERE node_id = ?1 AND lease_kind = 'work';",
                params![node_id],
                |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?)),
            )
            .optional()?;
        match lease {
            Some((f, h, exp)) if f == fence && exp > t => {
                if h != actor_id {
                    return Err(FrelloError::new(
                        "ERR_LEASE_OWNER_MISMATCH",
                        format!("node={node_id} holder={h} actor={actor_id}"),
                    ));
                }
            }
            _ => return Err(FrelloError::new("ERR_STALE_FENCE", format!("node={node_id} got=v{fence}"))),
        }
        // Kimi #2: verify every referenced CAS blob exists (and matches size + SHA-256 on disk).
        for sha in evidence_shas {
            if let Some(store) = cas {
                store.verify_blob_file(db, sha)?;
            } else {
                let exists: Option<i64> = db
                    .conn
                    .query_row(
                        "SELECT 1 FROM cas_blobs WHERE sha256 = ?1 AND evicted_at IS NULL;",
                        params![sha],
                        |r| r.get(0),
                    )
                    .optional()?;
                if exists.is_none() {
                    return Err(FrelloError::new("ERR_CAS_CORRUPT", format!("missing or evicted cas blob: {sha}")));
                }
            }
        }
        db.conn.execute("DELETE FROM leases WHERE node_id = ?1 AND lease_kind = 'work';", params![node_id])?;
        if tokens_used > 0 {
            db.conn.execute(
                "UPDATE nodes SET tokens_used = tokens_used + ?1 WHERE id = ?2;",
                params![tokens_used, node_id],
            )?;
        }
        let ihash = db.compute_inputs_hash(node_id)?;
        for sha in evidence_shas {
            db.conn.execute(
                "INSERT INTO evidence(node_id, sha256, kind, summary, inputs_hash, created_by, created_at)
                 VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7)
                 ON CONFLICT(node_id, sha256) DO UPDATE SET kind = excluded.kind, summary = excluded.summary, inputs_hash = excluded.inputs_hash, created_by = excluded.created_by, created_at = excluded.created_at;",
                params![node_id, sha, kind, summary, ihash, actor_id, t],
            )?;
        }
        let p = json!({"args": {"evidence_shas": evidence_shas, "summary": summary, "kind": kind, "inputs_hash": ihash}});
        let seq = db.append_event(node_id, actor_id, "worker", "submit", &p, t, Some(fence), idemp)?;
        db.record_idempotency(actor_id, idemp, &req_hash, seq, t)?;
        db.recompute_node(node_id, t)?;
        Ok(seq)
    })();
    match res {
        Ok(seq) => {
            db.conn.execute_batch("COMMIT;")?;
            Ok(seq)
        }
        Err(e) => {
            let _ = db.conn.execute_batch("ROLLBACK;");
            Err(e)
        }
    }
}

#[allow(clippy::too_many_arguments)]
pub fn verify_node(
    db: &FrelloDB,
    node_id: &str,
    actor_id: &str,
    verdict: &str,
    reason: &str,
    expected_submit_seq: Option<i64>,
    verify_fence: Option<i64>,
    actor_role: &str,
    commit_sha: Option<&str>,
) -> Result<String> {
    if verdict != "pass" && verdict != "fail" {
        return Err(FrelloError::new("ERR_DSL_SYNTAX", format!("invalid verdict={verdict}")));
    }
    validate_text_limit("reason", reason, 100)?;
    let t = now_ms();
    db.conn.execute_batch("BEGIN IMMEDIATE;")?;
    let res = (|| -> Result<String> {
        let (cur_state, pred_text): (String, String) = db
            .conn
            .query_row("SELECT computed_state, predicate FROM nodes WHERE id = ?1;", params![node_id], |r| {
                Ok((r.get(0)?, r.get(1)?))
            })
            .optional()?
            .ok_or_else(|| FrelloError::new("ERR_UNKNOWN_NODE", format!("id={node_id}")))?;
        let mut phasher = Sha256::new();
        phasher.update(pred_text.as_bytes());
        let predicate_hash = format!("{:x}", phasher.finalize());

        if cur_state != "verifying" {
            return Err(FrelloError::new(
                "ERR_STALE_FENCE",
                format!("node={node_id} state={cur_state} expected=verifying"),
            ));
        }

        let sub_row: Option<(i64, String, String)> = db
            .conn
            .query_row(
                "SELECT seq, actor_id, payload FROM events WHERE node_id = ?1 AND op = 'submit' ORDER BY seq DESC LIMIT 1;",
                params![node_id],
                |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?)),
            )
            .optional()?;
        let Some((sub_seq, sub_actor, sub_raw)) = sub_row else {
            return Err(FrelloError::new("ERR_DSL_SYNTAX", format!("node={node_id} has no submit")));
        };
        let sub_json: Value = serde_json::from_str(&sub_raw).unwrap_or(Value::Null);
        let sub_shas: Vec<String> = sub_json
            .pointer("/args/evidence_shas")
            .and_then(|v| v.as_array())
            .map(|arr| arr.iter().filter_map(|x| x.as_str().map(String::from)).collect())
            .unwrap_or_default();
        if sub_shas.is_empty() {
            return Err(FrelloError::new("ERR_EMPTY_EVIDENCE", format!("submit seq={sub_seq} has no evidence")));
        }

        // Kimi #1: compare-and-swap against expected submit_seq.
        if let Some(exp_seq) = expected_submit_seq {
            if sub_seq != exp_seq {
                return Err(FrelloError::new("ERR_STALE_FENCE", format!("expected_submit_seq={exp_seq} cur={sub_seq}")));
            }
        }
        // Only one final verdict per submit_seq.
        let already_verified: Option<i64> = db
            .conn
            .query_row(
                "SELECT seq FROM events WHERE node_id = ?1 AND op = 'verify' AND seq > ?2 LIMIT 1;",
                params![node_id, sub_seq],
                |r| r.get(0),
            )
            .optional()?;
        if already_verified.is_some() {
            return Err(FrelloError::new("ERR_STALE_FENCE", format!("submit seq={sub_seq} already verified")));
        }

        // Post-human invariant: disjoint_actors — no role exemption (v1.0.0-alpha.2).
        if sub_actor == actor_id {
            return Err(FrelloError::new("ERR_SELF_VERIFY_FORBIDDEN", format!("node={node_id} actor={actor_id}")));
        }

        // Require active verify-lease with matching holder and fencing_token — no role bypass.
        let vlease: Option<(String, i64, i64)> = db
            .conn
            .query_row(
                "SELECT holder_id, fencing_token, expires_at FROM leases WHERE node_id = ?1 AND lease_kind = 'verify';",
                params![node_id],
                |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?)),
            )
            .optional()?;
        match vlease {
            Some((vh, vf, vexp)) if vexp > t => {
                if vh != actor_id {
                    return Err(FrelloError::new("ERR_LEASE_OWNER_MISMATCH", format!("verify_holder={vh}")));
                }
                if let Some(req_f) = verify_fence {
                    if req_f != vf {
                        return Err(FrelloError::new("ERR_STALE_FENCE", format!("expected_fence=v{vf} got=v{req_f}")));
                    }
                }
            }
            _ => {
                return Err(FrelloError::new(
                    "ERR_VERIFY_LEASE_REQUIRED",
                    format!("node={node_id} actor={actor_id}"),
                ));
            }
        }
        db.conn.execute("DELETE FROM leases WHERE node_id = ?1 AND lease_kind = 'verify';", params![node_id])?;
        let ihash = db.compute_inputs_hash(node_id)?;
        if verdict == "fail" {
            db.conn.execute("UPDATE nodes SET fail_count = fail_count + 1 WHERE id = ?1;", params![node_id])?;
            let approach = format!("submit_seq_{sub_seq}");
            let rtext = if reason.is_empty() { "verify_fail" } else { reason };
            let tags: String = db
                .conn
                .query_row("SELECT tags FROM nodes WHERE id = ?1;", params![node_id], |r| r.get(0))
                .unwrap_or_default();
            db.conn.execute(
                "INSERT OR IGNORE INTO dead_paths(node_id, domain_tags, approach, failure_reason, evidence_sha, created_at)
                 VALUES (?1, ?2, ?3, ?4, ?5, ?6);",
                params![node_id, tags, approach, rtext, sub_shas[0], t],
            )?;
            db.conn.execute(
                "INSERT INTO dead_paths_fts(domain_tags, approach, failure_reason) VALUES (?1, ?2, ?3);",
                params![tags, approach, rtext],
            )?;
        } else {
            // Bind inputs_hash strictly to the verified submit's evidence blobs (Kimi #2).
            for sha in &sub_shas {
                db.conn.execute(
                    "UPDATE evidence SET inputs_hash = ?1 WHERE node_id = ?2 AND sha256 = ?3;",
                    params![ihash, node_id, sha],
                )?;
            }
        }
        let mut args_obj = serde_json::Map::new();
        args_obj.insert("verdict".into(), json!(verdict));
        args_obj.insert("reason".into(), json!(reason));
        args_obj.insert("inputs_hash".into(), json!(ihash));
        args_obj.insert("predicate_hash".into(), json!(predicate_hash));
        args_obj.insert("submit_seq".into(), json!(sub_seq));
        args_obj.insert("evidence_shas".into(), json!(sub_shas));
        if let Some(cs) = commit_sha {
            args_obj.insert("commit_sha".into(), json!(cs));
        }
        let p = json!({"args": args_obj});
        db.append_event(node_id, actor_id, actor_role, "verify", &p, t, verify_fence, None)?;
        let st = db.recompute_node(node_id, t)?;
        // Kimi #7: always transitively recompute dependents on BOTH pass and fail.
        db.invalidate_dependents(node_id, actor_id, t)?;
        if verdict == "pass" {
            let mut cur = node_id.to_string();
            for _ in 0..5 {
                let pid: Option<String> = db
                    .conn
                    .query_row("SELECT dst_id FROM edges WHERE src_id = ?1 AND rel = 'parent' LIMIT 1;", params![cur], |r| r.get(0))
                    .optional()?;
                let Some(p_id) = pid else { break };
                let pst = db.recompute_node(&p_id, t)?;
                if pst == "sealed" {
                    let pinfo: Option<(String, String)> = db
                        .conn
                        .query_row("SELECT kind, goal FROM nodes WHERE id = ?1;", params![p_id], |r| Ok((r.get(0)?, r.get(1)?)))
                        .optional()?;
                    if let Some((pk, pg)) = pinfo {
                        if pk == "intent" {
                            let did = Uuid::new_v4().to_string();
                            // Structured event only — no hardcoded English prose in core (v1.0.0-alpha.2).
                            let pl = json!({
                                "schema_ver": 1, "delivery_id": did, "event": "on_intent_sealed",
                                "intent_id": p_id, "state": "sealed", "goal": pg, "ts": t
                            });
                            db.conn.execute(
                                "INSERT INTO outbox(delivery_id, hook_event, payload, status, attempts, next_retry_at, created_at)
                                 VALUES (?1, 'on_intent_sealed', ?2, 'pending', 0, ?3, ?3);",
                                params![did, pl.to_string(), t],
                            )?;
                        }
                    }
                }
                cur = p_id;
            }
        }
        Ok(st)
    })();
    match res {
        Ok(st) => {
            db.conn.execute_batch("COMMIT;")?;
            Ok(st)
        }
        Err(e) => {
            let _ = db.conn.execute_batch("ROLLBACK;");
            Err(e)
        }
    }
}
