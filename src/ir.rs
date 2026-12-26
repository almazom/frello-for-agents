//! Canonical JSONL IR v1 validation and parsing.

use crate::errors::{FrelloError, Result};
use serde::{Deserialize, Serialize};
use serde_json::Value;

pub const VALID_OPS: &[&str] = &[
    "seed",
    "grow",
    "link",
    "claim",
    "yield",
    "submit",
    "verify",
    "supersede",
    "abandon",
    "dead",
    "human_choice",
    "gc_prune",
];

pub const VALID_KINDS: &[&str] = &["intent", "epic", "task", "scout", "question"];
pub const VALID_RELS: &[&str] = &["parent", "depends_on", "supersedes"];
pub const VALID_RISKS: &[&str] = &["low", "med", "high", "critical"];

pub fn validate_node_id(id: &str) -> Result<()> {
    let bytes = id.as_bytes();
    if bytes.is_empty() || bytes.len() > 32 {
        return Err(FrelloError::new("ERR_DSL_SYNTAX", format!("invalid node_id={id:?}")));
    }
    let first = bytes[0];
    if !(first.is_ascii_lowercase() || first.is_ascii_digit()) {
        return Err(FrelloError::new("ERR_DSL_SYNTAX", format!("invalid node_id={id:?}")));
    }
    if !bytes
        .iter()
        .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || matches!(b, b'.' | b'_' | b'-'))
    {
        return Err(FrelloError::new("ERR_DSL_SYNTAX", format!("invalid node_id={id:?}")));
    }
    Ok(())
}

pub fn validate_sha256(sha: &str) -> Result<()> {
    if sha.len() != 64 || !sha.bytes().all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b)) {
        return Err(FrelloError::new("ERR_DSL_SYNTAX", "invalid sha256"));
    }
    Ok(())
}

pub fn validate_text_limit(field: &str, val: &str, max_len: usize) -> Result<()> {
    if val.chars().any(|c| c.is_control()) {
        return Err(FrelloError::new(
            "ERR_DSL_SYNTAX",
            format!("{field} contains disallowed control char"),
        ));
    }
    if val.chars().count() > max_len {
        return Err(FrelloError::new(
            "ERR_GOAL_TOO_LONG",
            format!("{field} len={} max={max_len}", val.chars().count()),
        ));
    }
    Ok(())
}

pub fn validate_fields(map: &serde_json::Map<String, Value>) -> Result<()> {
    let limits = [
        ("goal", 120usize),
        ("summary", 160),
        ("predicate", 240),
        ("constraints", 160),
        ("kill_test", 160),
        ("approach", 100),
        ("reason", 100),
        ("idempotency_key", 64),
    ];
    for (k, max_l) in limits {
        if let Some(v) = map.get(k) {
            let s = v
                .as_str()
                .ok_or_else(|| FrelloError::new("ERR_DSL_SYNTAX", format!("{k} must be string")))?;
            validate_text_limit(k, s, max_l)?;
        }
    }
    if let Some(r) = map.get("risk").and_then(|v| v.as_str()) {
        if !VALID_RISKS.contains(&r) {
            return Err(FrelloError::new("ERR_DSL_SYNTAX", format!("invalid risk={r}")));
        }
    }
    if let Some(b) = map.get("budget_tok").and_then(|v| v.as_i64()) {
        if b < 0 {
            return Err(FrelloError::new("ERR_DSL_SYNTAX", "budget_tok must be >= 0"));
        }
    }
    Ok(())
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct IRCommand {
    #[serde(default = "default_schema_ver")]
    pub schema_ver: i64,
    pub op: String,
    pub node_id: String,
    #[serde(default)]
    pub actor_id: String,
    #[serde(default)]
    pub fence: Option<i64>,
    #[serde(default)]
    pub idempotency_key: Option<String>,
    #[serde(default)]
    pub args: serde_json::Map<String, Value>,
}

fn default_schema_ver() -> i64 {
    1
}

pub fn parse_jsonl_lines(input: &str) -> Result<Vec<IRCommand>> {
    let mut out = Vec::new();
    for (idx, line) in input.lines().enumerate() {
        let trimmed = line.trim();
        if trimmed.is_empty() || trimmed.starts_with('#') {
            continue;
        }
        let line_no = idx + 1;
        let cmd: IRCommand = serde_json::from_str(trimmed)
            .map_err(|e| FrelloError::new("ERR_DSL_SYNTAX", format!("line={line_no} invalid json: {e}")))?;
        if cmd.schema_ver != 1 {
            return Err(FrelloError::new("ERR_DSL_SYNTAX", format!("line={line_no} unsupported schema_ver={}", cmd.schema_ver)));
        }
        if !VALID_OPS.contains(&cmd.op.as_str()) {
            return Err(FrelloError::new("ERR_DSL_SYNTAX", format!("line={line_no} unknown op={}", cmd.op)));
        }
        validate_node_id(&cmd.node_id)?;
        if cmd.actor_id.chars().any(|c| c.is_control()) {
            return Err(FrelloError::new("ERR_DSL_SYNTAX", format!("line={line_no} invalid actor_id")));
        }
        if let Some(f) = cmd.fence {
            if f < 0 {
                return Err(FrelloError::new("ERR_DSL_SYNTAX", format!("line={line_no} invalid fence={f}")));
            }
        }
        if let Some(ref key) = cmd.idempotency_key {
            validate_text_limit("idempotency_key", key, 64)?;
        }
        validate_fields(&cmd.args)?;

        if cmd.op == "seed" {
            let g = cmd.args.get("goal").and_then(|v| v.as_str()).unwrap_or("").trim();
            if g.is_empty() {
                return Err(FrelloError::new("ERR_DSL_SYNTAX", format!("line={line_no} seed requires args.goal")));
            }
        }
        if cmd.op == "grow" {
            let children = cmd
                .args
                .get("children")
                .and_then(|v| v.as_array())
                .ok_or_else(|| FrelloError::new("ERR_DSL_SYNTAX", format!("line={line_no} grow requires args.children")))?;
            if children.is_empty() {
                return Err(FrelloError::new("ERR_DSL_SYNTAX", format!("line={line_no} empty args.children")));
            }
            for ch in children {
                let obj = ch
                    .as_object()
                    .ok_or_else(|| FrelloError::new("ERR_DSL_SYNTAX", format!("line={line_no} child must be object")))?;
                let cid = obj.get("id").and_then(|v| v.as_str()).unwrap_or("");
                validate_node_id(cid)?;
                let kind = obj.get("kind").and_then(|v| v.as_str()).unwrap_or("task");
                if !VALID_KINDS.contains(&kind) {
                    return Err(FrelloError::new("ERR_DSL_SYNTAX", format!("line={line_no} invalid kind={kind}")));
                }
                let goal = obj.get("goal").and_then(|v| v.as_str()).unwrap_or("").trim();
                if goal.is_empty() {
                    return Err(FrelloError::new("ERR_DSL_SYNTAX", format!("line={line_no} child goal required")));
                }
                validate_fields(obj)?;
            }
        }
        if cmd.op == "submit" {
            let ev = cmd
                .args
                .get("evidence_shas")
                .and_then(|v| v.as_array())
                .ok_or_else(|| FrelloError::new("ERR_EMPTY_EVIDENCE", format!("line={line_no} submit requires evidence_shas")))?;
            if ev.is_empty() {
                return Err(FrelloError::new("ERR_EMPTY_EVIDENCE", format!("line={line_no} empty evidence_shas")));
            }
            for item in ev {
                let s = item
                    .as_str()
                    .ok_or_else(|| FrelloError::new("ERR_DSL_SYNTAX", format!("line={line_no} evidence sha must be string")))?;
                validate_sha256(s)?;
            }
        }
        if cmd.op == "link" {
            let rel = cmd.args.get("rel").and_then(|v| v.as_str()).unwrap_or("");
            if !VALID_RELS.contains(&rel) {
                return Err(FrelloError::new("ERR_DSL_SYNTAX", format!("line={line_no} invalid rel={rel}")));
            }
            let dst = cmd.args.get("dst_id").and_then(|v| v.as_str()).unwrap_or("");
            validate_node_id(dst)?;
        }
        out.push(cmd);
    }
    Ok(out)
}
