//! Deep planning engine, dead paths, and human inbox (seed/ask/answer).

use crate::db::{now_ms, FrelloDB};
use crate::errors::{FrelloError, Result};
use crate::ir::{validate_text_limit, IRCommand};
use rusqlite::{params, OptionalExtension};
use serde_json::{json, Value};
use uuid::Uuid;

pub fn record_dead_path(
    db: &FrelloDB,
    node_id: &str,
    approach: &str,
    reason: &str,
    evidence_sha: &str,
    domain_tags: &str,
    actor_id: &str,
) -> Result<()> {
    validate_text_limit("approach", approach, 100)?;
    validate_text_limit("reason", reason, 100)?;
    validate_text_limit("domain_tags", domain_tags, 160)?;
    let t = now_ms();
    let tags = if domain_tags.is_empty() {
        db.conn
            .query_row("SELECT tags FROM nodes WHERE id = ?1;", params![node_id], |r| r.get(0))
            .unwrap_or_default()
    } else {
        domain_tags.to_string()
    };
    db.conn.execute(
        "INSERT OR IGNORE INTO dead_paths(node_id, domain_tags, approach, failure_reason, evidence_sha, created_at)
         VALUES (?1, ?2, ?3, ?4, ?5, ?6);",
        params![node_id, tags, approach, reason, evidence_sha, t],
    )?;
    db.conn.execute(
        "INSERT INTO dead_paths_fts(domain_tags, approach, failure_reason) VALUES (?1, ?2, ?3);",
        params![tags, approach, reason],
    )?;
    let p = json!({"args": {"approach": approach, "reason": reason, "evidence_sha": evidence_sha, "domain_tags": tags}});
    db.append_event(node_id, actor_id, "worker", "dead", &p, t, None, None)?;
    let did = Uuid::new_v4().to_string();
    let pl = json!({
        "schema_ver": 1, "delivery_id": did, "event": "on_dead_path",
        "intent_id": node_id, "pulse_lines": [format!("[DEAD {node_id}] {approach} -> {reason}")],
        "dsl_summary": format!("X:dead({approach} -> {reason})"),
        "dead_paths": [{"node_id": node_id, "approach": approach, "reason": reason}],
        "artifacts": []
    });
    db.conn.execute(
        "INSERT INTO outbox(delivery_id, hook_event, payload, status, attempts, next_retry_at, created_at)
         VALUES (?1, 'on_dead_path', ?2, 'pending', 0, ?3, ?3);",
        params![did, pl.to_string(), t],
    )?;
    Ok(())
}

pub fn execute_ir_commands(db: &FrelloDB, cmds: &[IRCommand]) -> Result<Vec<Value>> {
    let t = now_ms();
    db.conn.execute_batch("BEGIN IMMEDIATE;")?;
    let res = (|| -> Result<Vec<Value>> {
        let mut out = Vec::new();
        for cmd in cmds {
            let norm_actor = if cmd.actor_id.is_empty() {
                match cmd.op.as_str() {
                    "seed" => "human",
                    "dead" => "worker",
                    _ => "planner",
                }
            } else {
                cmd.actor_id.as_str()
            };
            let args = &cmd.args;
            let pay_for_hash = json!({"args": args});
            let req_hash = FrelloDB::canonical_request_hash(&cmd.op, &cmd.node_id, &pay_for_hash);
            if let Some(seq) = db.check_idempotency(norm_actor, cmd.idempotency_key.as_deref(), &req_hash)? {
                out.push(json!({"op": cmd.op, "node_id": cmd.node_id, "seq": seq, "dedup": true}));
                continue;
            }
            match cmd.op.as_str() {
                "seed" => {
                    let goal = args.get("goal").and_then(|v| v.as_str()).unwrap_or("");
                    let pred = args.get("predicate").and_then(|v| v.as_str()).unwrap_or("");
                    let ktest = args.get("kill_test").and_then(|v| v.as_str()).unwrap_or("");
                    let cons = args.get("constraints").and_then(|v| v.as_str()).unwrap_or("");
                    let tags = args.get("tags").and_then(|v| v.as_str()).unwrap_or("");
                    let kind = args.get("kind").and_then(|v| v.as_str()).unwrap_or("intent");
                    let risk = args.get("risk").and_then(|v| v.as_str()).unwrap_or("low");
                    let rcaps = args.get("required_caps").and_then(|v| v.as_str()).unwrap_or("");
                    let btok = args.get("budget_tok").and_then(|v| v.as_i64()).unwrap_or(50000);
                    db.create_node(&cmd.node_id, kind, goal, pred, ktest, cons, tags, btok, risk, rcaps, t)?;
                    let seq = db.append_event(&cmd.node_id, norm_actor, "human", "seed", &pay_for_hash, t, None, cmd.idempotency_key.as_deref())?;
                    db.record_idempotency(norm_actor, cmd.idempotency_key.as_deref(), &req_hash, seq, t)?;
                    db.recompute_node(&cmd.node_id, t)?;
                    out.push(json!({"op": "seed", "node_id": cmd.node_id, "seq": seq}));
                }
                "grow" => {
                    let children = args.get("children").and_then(|v| v.as_array()).unwrap();
                    let mut cids = Vec::new();
                    for ch in children {
                        let o = ch.as_object().unwrap();
                        let cid = o.get("id").and_then(|v| v.as_str()).unwrap();
                        let kind = o.get("kind").and_then(|v| v.as_str()).unwrap_or("task");
                        let ktest = o.get("kill_test").and_then(|v| v.as_str()).unwrap_or("");
                        if kind == "epic" && ktest.trim().is_empty() {
                            return Err(FrelloError::new("ERR_MISSING_KILL_TEST", format!("node={cid}")));
                        }
                        db.create_node(
                            cid,
                            kind,
                            o.get("goal").and_then(|v| v.as_str()).unwrap_or(""),
                            o.get("predicate").and_then(|v| v.as_str()).unwrap_or(""),
                            ktest,
                            o.get("constraints").and_then(|v| v.as_str()).unwrap_or(""),
                            o.get("tags").and_then(|v| v.as_str()).unwrap_or(""),
                            o.get("budget_tok").and_then(|v| v.as_i64()).unwrap_or(50000),
                            o.get("risk").and_then(|v| v.as_str()).unwrap_or("low"),
                            o.get("required_caps").and_then(|v| v.as_str()).unwrap_or(""),
                            t,
                        )?;
                        db.add_edge(cid, &cmd.node_id, "parent", "", t)?;
                        db.recompute_node(cid, t)?;
                        cids.push(cid.to_string());
                    }
                    let seq = db.append_event(&cmd.node_id, norm_actor, "planner", "grow", &pay_for_hash, t, None, cmd.idempotency_key.as_deref())?;
                    db.record_idempotency(norm_actor, cmd.idempotency_key.as_deref(), &req_hash, seq, t)?;
                    db.recompute_node(&cmd.node_id, t)?;
                    db.invalidate_dependents(&cmd.node_id, norm_actor, t)?;
                    out.push(json!({"op": "grow", "node_id": cmd.node_id, "children": cids, "seq": seq}));
                }
                "link" => {
                    let dst = args.get("dst_id").and_then(|v| v.as_str()).unwrap();
                    let rel = args.get("rel").and_then(|v| v.as_str()).unwrap();
                    let meta = args.get("meta").and_then(|v| v.as_str()).unwrap_or("");
                    db.add_edge(&cmd.node_id, dst, rel, meta, t)?;
                    let seq = db.append_event(&cmd.node_id, norm_actor, "planner", "link", &pay_for_hash, t, None, cmd.idempotency_key.as_deref())?;
                    db.record_idempotency(norm_actor, cmd.idempotency_key.as_deref(), &req_hash, seq, t)?;
                    db.recompute_node(&cmd.node_id, t)?;
                    let staled = db.invalidate_dependents(&cmd.node_id, norm_actor, t)?;
                    out.push(json!({"op": "link", "node_id": cmd.node_id, "staled": staled, "seq": seq}));
                }
                "dead" => {
                    record_dead_path(
                        db,
                        &cmd.node_id,
                        args.get("approach").and_then(|v| v.as_str()).unwrap_or(""),
                        args.get("reason").and_then(|v| v.as_str()).unwrap_or(""),
                        args.get("evidence_sha").and_then(|v| v.as_str()).unwrap_or(""),
                        args.get("domain_tags").and_then(|v| v.as_str()).unwrap_or(""),
                        norm_actor,
                    )?;
                    out.push(json!({"op": "dead", "node_id": cmd.node_id}));
                }
                "supersede" => {
                    let new_id = args.get("new_id").and_then(|v| v.as_str()).unwrap_or("");
                    let goal = args.get("goal").and_then(|v| v.as_str()).unwrap_or("");
                    let pred = args.get("predicate").and_then(|v| v.as_str()).unwrap_or("");
                    let reason = args.get("reason").and_then(|v| v.as_str()).unwrap_or("");
                    db.create_node(new_id, "task", goal, pred, "", "", "", 50000, "low", "", t)?;
                    db.add_edge(new_id, &cmd.node_id, "supersedes", reason, t)?;
                    let seq = db.append_event(&cmd.node_id, norm_actor, "planner", "supersede", &json!({"args": args}), t, None, cmd.idempotency_key.as_deref())?;
                    db.recompute_node(&cmd.node_id, t)?;
                    db.recompute_node(new_id, t)?;
                    let staled = db.stale_cascade(&cmd.node_id, norm_actor, t)?;
                    out.push(json!({"op": "supersede", "node_id": cmd.node_id, "new_id": new_id, "staled": staled, "seq": seq}));
                }
                "abandon" => {
                    let seq = db.append_event(&cmd.node_id, norm_actor, "planner", "abandon", &json!({"args": args}), t, None, cmd.idempotency_key.as_deref())?;
                    let st = db.recompute_node(&cmd.node_id, t)?;
                    out.push(json!({"op": "abandon", "node_id": cmd.node_id, "state": st, "seq": seq}));
                }
                other => return Err(FrelloError::new("ERR_DSL_SYNTAX", format!("op={other} requires dedicated CLI command"))),
            }
        }
        Ok(out)
    })();
    match res {
        Ok(v) => {
            db.conn.execute_batch("COMMIT;")?;
            Ok(v)
        }
        Err(e) => {
            let _ = db.conn.execute_batch("ROLLBACK;");
            Err(e)
        }
    }
}

pub fn seed_node(db: &FrelloDB, goal: &str, actor: &str, constraints: &str, budget_tok: i64, as_task: bool) -> Result<String> {
    validate_text_limit("goal", goal, 120)?;
    validate_text_limit("constraints", constraints, 160)?;
    let t = now_ms();
    db.conn.execute_batch("BEGIN IMMEDIATE;")?;
    let res = (|| -> Result<String> {
        let n = db.next_seq("node_seq")?;
        let nid = if as_task { format!("t{n}") } else { format!("i{n}") };
        let kind = if as_task { "task" } else { "intent" };
        let pred = if as_task { "judge(\"verified\")" } else { "" };
        db.create_node(&nid, kind, goal, pred, "", constraints, "", budget_tok, "low", "", t)?;
        let p = json!({"args": {"kind": kind, "goal": goal, "predicate": pred, "constraints": constraints, "budget_tok": budget_tok}});
        db.append_event(&nid, actor, "human", "seed", &p, t, None, None)?;
        db.recompute_node(&nid, t)?;
        Ok(nid)
    })();
    match res {
        Ok(nid) => {
            db.conn.execute_batch("COMMIT;")?;
            Ok(nid)
        }
        Err(e) => {
            let _ = db.conn.execute_batch("ROLLBACK;");
            Err(e)
        }
    }
}

pub fn ask_human(db: &FrelloDB, parent_task_id: &str, question: &str, cat: &str, opt: &str, actor: &str) -> Result<String> {
    if !matches!(cat, "taste" | "money" | "irreversible") {
        return Err(FrelloError::new("ERR_ASK_NEEDS_CATEGORY", format!("got category={cat:?}")));
    }
    validate_text_limit("goal", question, 120)?;
    validate_text_limit("constraints", opt, 160)?;
    let t = now_ms();
    db.conn.execute_batch("BEGIN IMMEDIATE;")?;
    let res = (|| -> Result<String> {
        let exists: Option<i64> = db
            .conn
            .query_row("SELECT 1 FROM nodes WHERE id = ?1;", params![parent_task_id], |r| r.get(0))
            .optional()?;
        if exists.is_none() {
            return Err(FrelloError::new("ERR_UNKNOWN_NODE", format!("id={parent_task_id}")));
        }
        let n = db.next_seq("node_seq")?;
        let qid = format!("q{n}");
        db.create_node(&qid, "question", question, "judge(\"human_answered\")", "", opt, cat, 50000, "low", "", t)?;
        db.add_edge(parent_task_id, &qid, "depends_on", &format!("human_choice:{cat}"), t)?;
        let p = json!({"args": {"parent_task_id": parent_task_id, "category": cat, "options": opt, "question_text": question}});
        db.append_event(&qid, actor, "planner", "human_choice", &p, t, None, None)?;
        db.recompute_node(&qid, t)?;
        db.recompute_node(parent_task_id, t)?;
        let did = Uuid::new_v4().to_string();
        let pl = json!({
            "schema_ver": 1, "delivery_id": did, "event": "on_human_choice",
            "intent_id": parent_task_id,
            "pulse_lines": [
                format!("[BLOCKED {qid}] {question} ({opt})"),
                format!("[ACTION] Reply: frello answer {qid} <choice>")
            ],
            "dsl_summary": format!("Q:{qid} cat={cat} {question}"),
            "dead_paths": [], "artifacts": []
        });
        db.conn.execute(
            "INSERT INTO outbox(delivery_id, hook_event, payload, status, attempts, next_retry_at, created_at)
             VALUES (?1, 'on_human_choice', ?2, 'pending', 0, ?3, ?3);",
            params![did, pl.to_string(), t],
        )?;
        Ok(qid)
    })();
    match res {
        Ok(qid) => {
            db.conn.execute_batch("COMMIT;")?;
            Ok(qid)
        }
        Err(e) => {
            let _ = db.conn.execute_batch("ROLLBACK;");
            Err(e)
        }
    }
}

pub fn answer_human(db: &FrelloDB, qid: &str, choice: &str, actor: &str) -> Result<Vec<String>> {
    let t = now_ms();
    db.conn.execute_batch("BEGIN IMMEDIATE;")?;
    let res = (|| -> Result<Vec<String>> {
        let kind: Option<String> = db
            .conn
            .query_row("SELECT kind FROM nodes WHERE id = ?1;", params![qid], |r| r.get(0))
            .optional()?;
        if kind.as_deref() != Some("question") {
            return Err(FrelloError::new("ERR_UNKNOWN_NODE", format!("question={qid}")));
        }
        db.append_event(qid, actor, "human", "submit", &json!({"args": {"choice": choice}}), t, None, None)?;
        db.append_event(qid, actor, "human", "verify", &json!({"args": {"verdict": "pass", "reason": format!("choice={choice}")}}), t, None, None)?;
        db.recompute_node(qid, t)?;
        let mut stmt = db.conn.prepare("SELECT src_id FROM edges WHERE dst_id = ?1 AND rel = 'depends_on';")?;
        let deps: Vec<String> = stmt.query_map(params![qid], |r| r.get(0))?.collect::<rusqlite::Result<_>>()?;
        let mut unblocked = Vec::new();
        for d in deps {
            if db.recompute_node(&d, t)? == "ready" {
                unblocked.push(d);
            }
        }
        Ok(unblocked)
    })();
    match res {
        Ok(u) => {
            db.conn.execute_batch("COMMIT;")?;
            Ok(u)
        }
        Err(e) => {
            let _ = db.conn.execute_batch("ROLLBACK;");
            Err(e)
        }
    }
}
