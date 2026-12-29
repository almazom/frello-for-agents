//! Single SSOT error registry matching frello v0.1.3 Python semantics 1:1.

use serde_json::json;
use std::fmt;

#[derive(Debug, Clone)]
pub struct FrelloError {
    pub code: &'static str,
    pub exit_code: i32,
    pub message: String,
    pub hint: &'static str,
}

impl FrelloError {
    pub fn new(code: &'static str, message: impl Into<String>) -> Self {
        let (exit_code, hint) = match code {
            "ERR_DSL_SYNTAX" => (2, "check JSONL schema_ver=1 and op"),
            "ERR_GOAL_TOO_LONG" => (2, "shorten field to allowed limit"),
            "ERR_UNKNOWN_NODE" => (1, "run `frello next --ids`"),
            "ERR_ALREADY_CLAIMED" => (1, "pick another node via `frello next`"),
            "ERR_STALE_FENCE" => (1, "run `frello claim <id> --actor <same_holder> --ttl 3600` to refresh lease"),
            "ERR_SELF_VERIFY_FORBIDDEN" => (1, "another actor must verify"),
            "ERR_CYCLE_DETECTED" => (1, "remove cyclic dependency"),
            "ERR_MISSING_KILL_TEST" => (1, "set --kill-test on epic"),
            "ERR_ASK_NEEDS_CATEGORY" => (1, "use --cat taste|money|irreversible"),
            "ERR_CAS_QUOTA_EXCEEDED" => (1, "run `frello gc <intent_id>` or prune blobs"),
            "ERR_PATH_OUTSIDE_REPO" => (1, "use regular file inside repo root"),
            "ERR_NOT_INITIALIZED" => (1, "run `frello init` first"),
            "ERR_FILE_NOT_FOUND" => (1, "check --file path exists"),
            "ERR_DUPLICATE_NODE" => (1, "use a unique node id"),
            "ERR_EMPTY_EVIDENCE" => (1, "submit at least one SHA-256 artifact"),
            "ERR_IDEMPOTENCY_CONFLICT" => (1, "use a new idempotency_key for a different payload"),
            "ERR_LEASE_OWNER_MISMATCH" => (1, "only the lease holder may act with this fence"),
            "ERR_VERIFY_LEASE_REQUIRED" => (1, "run `frello claim <id> --role verifier` first"),
            "ERR_CAS_CORRUPT" => (1, "artifact missing, evicted, or SHA-256 mismatch"),
            _ => (1, ""),
        };
        Self {
            code,
            exit_code,
            message: message.into(),
            hint,
        }
    }

    pub fn to_dsl(&self) -> String {
        if self.hint.is_empty() {
            format!("{} {}", self.code, self.message)
        } else {
            format!("{} {} | hint: {}", self.code, self.message, self.hint)
        }
    }

    pub fn to_json(&self) -> String {
        json!({
            "ok": false,
            "error": {
                "code": self.code,
                "message": self.message,
                "hint": self.hint
            }
        })
        .to_string()
    }
}

impl fmt::Display for FrelloError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{}", self.to_dsl())
    }
}

impl std::error::Error for FrelloError {}

impl From<rusqlite::Error> for FrelloError {
    fn from(e: rusqlite::Error) -> Self {
        let msg = e.to_string();
        if msg.contains("no such table") {
            return FrelloError::new("ERR_NOT_INITIALIZED", "database not initialized");
        }
        if msg.contains("UNIQUE constraint failed: nodes.id") {
            return FrelloError::new("ERR_DUPLICATE_NODE", msg);
        }
        FrelloError::new("ERR_INTERNAL", msg)
    }
}

impl From<std::io::Error> for FrelloError {
    fn from(e: std::io::Error) -> Self {
        FrelloError::new("ERR_IO", e.to_string())
    }
}

pub type Result<T> = std::result::Result<T, FrelloError>;
