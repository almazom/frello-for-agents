//! Outbox hook dispatcher with lease recovery, spawn-error retry/DLQ, and soft-GC (Kimi #8).

use crate::db::{now_ms, FrelloDB};
use crate::errors::{FrelloError, Result};
use rusqlite::{params, OptionalExtension};
use serde_json::{json, Value};
use std::fs;
use std::io::Write;
use std::path::Path;
use std::process::{Command, Stdio};
use std::time::Duration;
use uuid::Uuid;

const MAX_ATTEMPTS: i64 = 5;
const PROCESSING_LEASE_MS: i64 = 30_000;

#[derive(Debug, Clone)]
pub struct OutboxStats {
    pub recovered: usize,
    pub sent: usize,
    pub retried: usize,
    pub dead_lettered: usize,
}

/// Recover outbox rows stuck in `processing` past `processing_until` (crash recovery, Kimi #8).
pub fn recover_stale_processing(db: &FrelloDB, cur_ms: i64) -> Result<usize> {
    let changed = db.conn.execute(
        "UPDATE outbox
         SET status = 'pending', processing_owner = NULL, processing_until = NULL,
             last_error = CASE WHEN last_error = '' THEN 'processing_lease_expired' ELSE last_error END
         WHERE status = 'processing' AND (processing_until IS NULL OR processing_until <= ?1);",
        params![cur_ms],
    )?;
    Ok(changed)
}

pub fn load_hook_cmds(frello_dir: &Path, event: &str) -> Vec<Vec<String>> {
    let cfg_path = frello_dir.join("config.toml");
    let Ok(raw) = fs::read_to_string(&cfg_path) else {
        return Vec::new();
    };
    let mut in_hooks = false;
    let mut out = Vec::new();
    for line in raw.lines() {
        let trimmed = line.trim();
        if trimmed.starts_with('[') && trimmed.ends_with(']') {
            in_hooks = trimmed == "[hooks]";
            continue;
        }
        if !in_hooks || !trimmed.starts_with(event) {
            continue;
        }
        if let Some((_, rhs)) = trimmed.split_once('=') {
            let rhs = rhs.trim();
            if let Ok(Value::Array(items)) = serde_json::from_str::<Value>(rhs) {
                for item in items {
                    if let Value::Array(argv) = item {
                        let vec: Vec<String> = argv
                            .into_iter()
                            .filter_map(|v| v.as_str().map(String::from))
                            .collect();
                        if !vec.is_empty() {
                            out.push(vec);
                        }
                    } else if let Value::String(s) = item {
                        let parts: Vec<String> = s.split_whitespace().map(String::from).collect();
                        if !parts.is_empty() {
                            out.push(parts);
                        }
                    }
                }
            }
        }
    }
    out
}

fn dispatch_command(argv: &[String], payload: &str, timeout_sec: u64) -> std::result::Result<(), String> {
    if argv.is_empty() {
        return Err("empty hook command".to_string());
    }
    let mut child = Command::new(&argv[0])
        .args(&argv[1..])
        .stdin(Stdio::piped())
        .stdout(Stdio::null())
        .stderr(Stdio::piped())
        .spawn()
        .map_err(|e| format!("spawn_error:{}:{e}", argv[0]))?;

    if let Some(mut stdin) = child.stdin.take() {
        let _ = stdin.write_all(payload.as_bytes());
    }
    let deadline = std::time::Instant::now() + Duration::from_secs(timeout_sec.max(1));
    loop {
        match child.try_wait() {
            Ok(Some(status)) => {
                return if status.success() {
                    Ok(())
                } else {
                    Err(format!("exit_code:{:?}", status.code()))
                };
            }
            Ok(None) => {
                if std::time::Instant::now() >= deadline {
                    let _ = child.kill();
                    let _ = child.wait();
                    return Err("hook_timeout".to_string());
                }
                std::thread::sleep(Duration::from_millis(20));
            }
            Err(e) => return Err(format!("wait_error:{e}")),
        }
    }
}

/// Atomically claim and flush pending outbox rows. Handles missing binaries / OSError cleanly (Kimi #8).
pub fn flush_outbox(
    db: &FrelloDB,
    frello_dir: &Path,
    override_cmds: Option<&[Vec<String>]>,
    timeout_sec: u64,
    cur_ms: i64,
) -> Result<OutboxStats> {
    let recovered = recover_stale_processing(db, cur_ms)?;
    let owner = format!("worker-{}", Uuid::new_v4());
    let until = cur_ms + PROCESSING_LEASE_MS;

    let mut stmt = db.conn.prepare(
        "SELECT id, hook_event, payload, attempts
         FROM outbox
         WHERE status = 'pending' AND next_retry_at <= ?1
         ORDER BY id ASC LIMIT 50;",
    )?;
    let candidates: Vec<(i64, String, String, i64)> = stmt
        .query_map(params![cur_ms], |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?, r.get(3)?)))?
        .collect::<rusqlite::Result<Vec<_>>>()?;

    let mut stats = OutboxStats {
        recovered,
        sent: 0,
        retried: 0,
        dead_lettered: 0,
    };

    for (id, event, payload, attempts) in candidates {
        let claimed = db.conn.execute(
            "UPDATE outbox
             SET status = 'processing', processing_owner = ?1, processing_until = ?2
             WHERE id = ?3 AND status = 'pending';",
            params![owner, until, id],
        )?;
        if claimed == 0 {
            continue;
        }

        let cmds: Vec<Vec<String>> = match override_cmds {
            Some(c) => c.to_vec(),
            None => load_hook_cmds(frello_dir, &event),
        };

        let mut last_err: Option<String> = None;
        for argv in &cmds {
            if let Err(err) = dispatch_command(argv, &payload, timeout_sec) {
                last_err = Some(err);
                break;
            }
        }

        if let Some(err) = last_err {
            let next_attempts = attempts + 1;
            if next_attempts >= MAX_ATTEMPTS {
                db.conn.execute(
                    "UPDATE outbox
                     SET status = 'dead_letter', attempts = ?1, last_error = ?2,
                         processing_owner = NULL, processing_until = NULL
                     WHERE id = ?3 AND processing_owner = ?4;",
                    params![next_attempts, err, id, owner],
                )?;
                stats.dead_lettered += 1;
            } else {
                let backoff_ms = 5_000i64 * (1i64 << next_attempts.min(6));
                db.conn.execute(
                    "UPDATE outbox
                     SET status = 'pending', attempts = ?1, next_retry_at = ?2, last_error = ?3,
                         processing_owner = NULL, processing_until = NULL
                     WHERE id = ?4 AND processing_owner = ?5;",
                    params![next_attempts, cur_ms + backoff_ms, err, id, owner],
                )?;
                stats.retried += 1;
            }
        } else {
            db.conn.execute(
                "UPDATE outbox
                 SET status = 'sent', last_error = '',
                     processing_owner = NULL, processing_until = NULL
                 WHERE id = ?1 AND processing_owner = ?2;",
                params![id, owner],
            )?;
            stats.sent += 1;
        }
    }
    Ok(stats)
}

pub fn retry_dlq(db: &FrelloDB) -> Result<usize> {
    let changed = db.conn.execute(
        "UPDATE outbox
         SET status = 'pending', attempts = 0, next_retry_at = ?1,
             processing_owner = NULL, processing_until = NULL
         WHERE status = 'dead_letter';",
        params![now_ms()],
    )?;
    Ok(changed)
}

/// Soft-archive a sealed intent (never deletes events or node rows).
pub fn gc_archive_intent(db: &FrelloDB, intent_id: &str, actor: &str) -> Result<usize> {
    let state: Option<String> = db
        .conn
        .query_row("SELECT computed_state FROM nodes WHERE id = ?1;", params![intent_id], |r| r.get(0))
        .optional()?;
    match state.as_deref() {
        Some("sealed") => {}
        Some(other) => {
            return Err(FrelloError::new(
                "ERR_DSL_SYNTAX",
                format!("gc requires sealed intent, {intent_id} is {other}"),
            ));
        }
        None => return Err(FrelloError::new("ERR_UNKNOWN_NODE", format!("id={intent_id}"))),
    }
    let t = now_ms();
    let mut stmt = db.conn.prepare(
        "WITH RECURSIVE sub(id) AS (
            SELECT id FROM nodes WHERE id = ?1
            UNION ALL
            SELECT e.src_id FROM edges e JOIN sub s ON e.dst_id = s.id WHERE e.rel = 'parent'
        )
        SELECT id FROM sub;",
    )?;
    let ids: Vec<String> = stmt.query_map(params![intent_id], |r| r.get(0))?.collect::<rusqlite::Result<_>>()?;
    for id in &ids {
        db.append_event(
            id,
            actor,
            "system",
            "gc_prune",
            &json!({"args": {"intent_id": intent_id}}),
            t,
            None,
            None,
        )?;
        db.recompute_node(id, t)?;
    }
    Ok(ids.len())
}
