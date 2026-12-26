//! Zero-dependency stdio JSON-RPC 2.0 MCP server for frello (v1.1.0).
//!
//! Exposes pure graph/lease/CAS physics tools — no hardcoded human workflows.

use crate::cas::CASStore;
use crate::db::{now_ms, FrelloDB};
use crate::errors::{FrelloError, Result};
use crate::leases::{claim_node, next_tasks, submit_node, verify_node};
use crate::planner::record_dead_path;
use rusqlite::params;
use serde_json::{json, Value};
use std::io::{BufRead, Write};

const PROTOCOL_VERSION: &str = "2024-11-05";

pub fn tool_definitions() -> Value {
    json!([
        {
            "name": "frello_next",
            "description": "Pull ready candidate node IDs for a role (worker|verifier|planner). Returns compact list or empty.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "role": { "type": "string", "enum": ["worker", "verifier", "planner"], "default": "worker" },
                    "actor": { "type": "string", "default": "mcp-agent" },
                    "caps": { "type": "string", "default": "" },
                    "limit": { "type": "integer", "default": 5 }
                }
            }
        },
        {
            "name": "frello_claim",
            "description": "Atomically acquire a fencing-token lease on a node and receive its KV-cache-ordered CAPSULE v1.",
            "inputSchema": {
                "type": "object",
                "required": ["node_id", "actor"],
                "properties": {
                    "node_id": { "type": "string" },
                    "actor": { "type": "string" },
                    "role": { "type": "string", "enum": ["work", "verify"], "default": "work" },
                    "ttl": { "type": "integer", "default": 900 },
                    "max_tok": { "type": "integer", "default": 250 }
                }
            }
        },
        {
            "name": "frello_sub",
            "description": "Store proof content in SHA-256 CAS and submit it for independent verification using the active work fencing token.",
            "inputSchema": {
                "type": "object",
                "required": ["node_id", "fence", "actor", "content", "summary"],
                "properties": {
                    "node_id": { "type": "string" },
                    "fence": { "type": "integer" },
                    "actor": { "type": "string" },
                    "content": { "type": "string" },
                    "summary": { "type": "string" },
                    "kind": { "type": "string", "default": "artifact" },
                    "tokens_used": { "type": "integer", "default": 0 },
                    "idemp": { "type": "string" }
                }
            }
        },
        {
            "name": "frello_ver",
            "description": "Record an independent pass/fail verdict (actor must differ from submitter and hold an active verify lease).",
            "inputSchema": {
                "type": "object",
                "required": ["node_id", "actor", "verdict", "fence", "submit_seq"],
                "properties": {
                    "node_id": { "type": "string" },
                    "actor": { "type": "string" },
                    "verdict": { "type": "string", "enum": ["pass", "fail"] },
                    "fence": { "type": "integer" },
                    "submit_seq": { "type": "integer" },
                    "reason": { "type": "string", "default": "" },
                    "commit_sha": { "type": "string" }
                }
            }
        },
        {
            "name": "frello_capsule",
            "description": "Read the compact CAPSULE v1 view for a node without acquiring a lease.",
            "inputSchema": {
                "type": "object",
                "required": ["node_id"],
                "properties": {
                    "node_id": { "type": "string" },
                    "max_tok": { "type": "integer", "default": 250 }
                }
            }
        },
        {
            "name": "frello_status",
            "description": "Return state counts and token usage for the whole database or one intent subtree.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "intent_id": { "type": "string" }
                }
            }
        },
        {
            "name": "frello_dead",
            "description": "Record a failed approach so future agents do not repeat the same dead end.",
            "inputSchema": {
                "type": "object",
                "required": ["node_id", "approach", "reason"],
                "properties": {
                    "node_id": { "type": "string" },
                    "approach": { "type": "string" },
                    "reason": { "type": "string" },
                    "sha": { "type": "string", "default": "" },
                    "actor": { "type": "string", "default": "mcp-agent" }
                }
            }
        },
        {
            "name": "frello_cas_get",
            "description": "Read verified proof content from local SHA-256 CAS so verifiers can inspect submitted evidence before passing or failing.",
            "inputSchema": {
                "type": "object",
                "required": ["sha256"],
                "properties": {
                    "sha256": { "type": "string" },
                    "max_bytes": { "type": "integer", "default": 16384 }
                }
            }
        }
    ])
}

fn call_tool(db: &FrelloDB, cas: &CASStore, name: &str, args: &Value) -> Result<String> {
    let s = |k: &str| args.get(k).and_then(|v| v.as_str()).unwrap_or("");
    let i = |k: &str, def: i64| args.get(k).and_then(|v| v.as_i64()).unwrap_or(def);

    match name {
        "frello_next" => {
            let role = if s("role").is_empty() { "worker" } else { s("role") };
            let actor = if s("actor").is_empty() { "mcp-agent" } else { s("actor") };
            let caps: Vec<String> = s("caps")
                .split(',')
                .map(str::trim)
                .filter(|x| !x.is_empty())
                .map(String::from)
                .collect();
            let limit = i("limit", 5).clamp(1, 20) as usize;
            let items = next_tasks(db, actor, role, &caps, None, limit, 0, now_ms())?;
            let out: Vec<Value> = items
                .into_iter()
                .map(|it| json!({"id": it.id, "kind": it.kind, "state": it.state, "goal": it.goal}))
                .collect();
            Ok(serde_json::to_string(&out).unwrap_or_else(|_| "[]".to_string()))
        }
        "frello_claim" => {
            let node_id = s("node_id");
            let actor = s("actor");
            let role = if s("role").is_empty() { "work" } else { s("role") };
            let ttl = i("ttl", 900);
            let max_tok = i("max_tok", 250).max(50) as usize;
            let (fence, capsule) = claim_node(db, node_id, actor, role, ttl, true, max_tok, now_ms())?;
            let sub = db.latest_submission(node_id)?.map(|sub| {
                json!({
                    "submit_seq": sub.submit_seq,
                    "submitter": sub.submitter,
                    "sha256": sub.sha256,
                    "summary": sub.summary,
                    "kind": sub.kind
                })
            });
            Ok(json!({"node_id": node_id, "fence": fence, "capsule": capsule, "submission": sub}).to_string())
        }
        "frello_sub" => {
            let node_id = s("node_id");
            let fence = i("fence", -1);
            let actor = s("actor");
            let content = s("content");
            let summary = s("summary");
            let kind = if s("kind").is_empty() { "artifact" } else { s("kind") };
            let tokens_used = i("tokens_used", 0);
            let idemp = args.get("idemp").and_then(|v| v.as_str());
            let sha = cas.put_bytes(db, content.as_bytes())?;
            let seq = submit_node(
                db,
                node_id,
                fence,
                actor,
                &[sha.clone()],
                summary,
                kind,
                tokens_used,
                idemp,
                Some(cas),
            )?;
            Ok(json!({"node_id": node_id, "seq": seq, "sha256": sha}).to_string())
        }
        "frello_ver" => {
            let node_id = s("node_id");
            let actor = s("actor");
            let verdict = s("verdict");
            let fence = args.get("fence").and_then(|v| v.as_i64());
            let submit_seq = args.get("submit_seq").and_then(|v| v.as_i64());
            let reason = s("reason");
            let commit_sha = args.get("commit_sha").and_then(|v| v.as_str());
            let state = verify_node(db, node_id, actor, verdict, reason, submit_seq, fence, "verifier", commit_sha)?;
            Ok(json!({"node_id": node_id, "state": state, "verdict": verdict}).to_string())
        }
        "frello_capsule" => {
            let node_id = s("node_id");
            let max_tok = i("max_tok", 250).max(50) as usize;
            db.build_capsule(node_id, max_tok, now_ms())
        }
        "frello_status" => {
            let intent_id = args.get("intent_id").and_then(|v| v.as_str()).filter(|x| !x.is_empty());
            let mut counts = serde_json::Map::new();
            let mut tok_sum = 0i64;
            let collect = |r: &rusqlite::Row| Ok((r.get::<_, String>(0)?, r.get::<_, i64>(1)?, r.get::<_, i64>(2)?));
            let rows: Vec<_> = if let Some(iid) = intent_id {
                let mut st = db.conn.prepare(
                    "WITH RECURSIVE sub(id) AS (
                        SELECT id FROM nodes WHERE id = ?1
                        UNION ALL
                        SELECT e.src_id FROM edges e JOIN sub s ON e.dst_id = s.id WHERE e.rel = 'parent'
                    )
                    SELECT n.computed_state, COUNT(*), COALESCE(SUM(n.tokens_used), 0)
                    FROM nodes n JOIN sub s ON s.id = n.id GROUP BY n.computed_state ORDER BY n.computed_state;",
                )?;
                let x = st.query_map(params![iid], collect)?.collect::<rusqlite::Result<_>>()?;
                x
            } else {
                let mut st = db.conn.prepare(
                    "SELECT computed_state, COUNT(*), COALESCE(SUM(tokens_used), 0) FROM nodes GROUP BY computed_state ORDER BY computed_state;",
                )?;
                let x = st.query_map([], collect)?.collect::<rusqlite::Result<_>>()?;
                x
            };
            for (st_name, cnt, tok) in rows {
                counts.insert(st_name, json!(cnt));
                tok_sum += tok;
            }
            Ok(json!({"intent_id": intent_id, "counts": counts, "tokens_used": tok_sum}).to_string())
        }
        "frello_dead" => {
            let node_id = s("node_id");
            let approach = s("approach");
            let reason = s("reason");
            let sha = s("sha");
            let actor = if s("actor").is_empty() { "mcp-agent" } else { s("actor") };
            record_dead_path(db, node_id, approach, reason, sha, "", actor)?;
            Ok(json!({"ok": true, "node_id": node_id, "approach": approach}).to_string())
        }
        "frello_cas_get" => {
            let sha256 = s("sha256");
            let max_bytes = i("max_bytes", 16384).clamp(64, 262_144) as usize;
            let size_bytes = cas.verify_blob_file(db, sha256)?;
            let path = cas.blob_path(sha256)?;
            let raw = std::fs::read(&path)?;
            let truncated = raw.len() > max_bytes;
            let slice = if truncated { &raw[..max_bytes] } else { &raw[..] };
            let content = String::from_utf8_lossy(slice).into_owned();
            Ok(json!({
                "sha256": sha256,
                "size_bytes": size_bytes,
                "truncated": truncated,
                "content": content
            })
            .to_string())
        }
        other => Err(FrelloError::new("ERR_DSL_SYNTAX", format!("unknown mcp tool: {other}"))),
    }
}

pub fn handle_request(db: &FrelloDB, cas: &CASStore, req: &Value) -> Option<Value> {
    let method = req.get("method").and_then(|v| v.as_str()).unwrap_or("");
    let id = req.get("id").cloned();

    // JSON-RPC notifications have no id and expect no response.
    if id.is_none() || method.starts_with("notifications/") {
        return None;
    }
    let id_val = id.unwrap();

    match method {
        "initialize" => Some(json!({
            "jsonrpc": "2.0",
            "id": id_val,
            "result": {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": { "tools": {} },
                "serverInfo": { "name": "frello", "version": env!("CARGO_PKG_VERSION") }
            }
        })),
        "ping" => Some(json!({ "jsonrpc": "2.0", "id": id_val, "result": {} })),
        "tools/list" => Some(json!({
            "jsonrpc": "2.0",
            "id": id_val,
            "result": { "tools": tool_definitions() }
        })),
        "tools/call" => {
            let params_obj = req.get("params").cloned().unwrap_or_else(|| json!({}));
            let tool_name = params_obj.get("name").and_then(|v| v.as_str()).unwrap_or("");
            let tool_args = params_obj.get("arguments").cloned().unwrap_or_else(|| json!({}));
            match call_tool(db, cas, tool_name, &tool_args) {
                Ok(text) => Some(json!({
                    "jsonrpc": "2.0",
                    "id": id_val,
                    "result": {
                        "content": [{ "type": "text", "text": text }],
                        "isError": false
                    }
                })),
                Err(e) => Some(json!({
                    "jsonrpc": "2.0",
                    "id": id_val,
                    "result": {
                        "content": [{ "type": "text", "text": e.to_dsl() }],
                        "isError": true
                    }
                })),
            }
        }
        other => Some(json!({
            "jsonrpc": "2.0",
            "id": id_val,
            "error": { "code": -32601, "message": format!("method not found: {other}") }
        })),
    }
}

pub fn serve_stdio<R: BufRead, W: Write>(db: &FrelloDB, cas: &CASStore, reader: R, mut writer: W) -> Result<()> {
    for line in reader.lines() {
        let raw = line?;
        let trimmed = raw.trim();
        if trimmed.is_empty() {
            continue;
        }
        let req: Value = match serde_json::from_str(trimmed) {
            Ok(v) => v,
            Err(e) => {
                let err = json!({
                    "jsonrpc": "2.0",
                    "id": Value::Null,
                    "error": { "code": -32700, "message": format!("parse error: {e}") }
                });
                writeln!(writer, "{err}")?;
                writer.flush()?;
                continue;
            }
        };
        if let Some(resp) = handle_request(db, cas, &req) {
            writeln!(writer, "{resp}")?;
            writer.flush()?;
        }
    }
    Ok(())
}
