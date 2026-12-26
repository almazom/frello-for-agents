//! Fast clap CLI entrypoint for frello (Rust v1.0.0-alpha.1).

mod capsule;
mod cas;
mod db;
mod errors;
mod ir;
mod leases;
mod planner;
mod predicates;

use crate::cas::CASStore;
use crate::db::{now_ms, FrelloDB};
use crate::errors::{FrelloError, Result};
use crate::ir::parse_jsonl_lines;
use crate::leases::{claim_node, heartbeat_node, next_tasks, submit_node, verify_node, yield_node};
use crate::planner::{answer_human, ask_human, execute_ir_commands, record_dead_path, seed_node};
use clap::{Parser, Subcommand};
use rusqlite::params;
use serde_json::json;
use std::fs;
use std::io::{self, Read};
use std::path::{Path, PathBuf};

const AGENTS_SNIPPET: &str = r#"Task tracking uses `frello` (no human board).
1. Run `frello next --caps <your_caps>` to find ready work.
2. Run `frello claim <id> --actor <your_id>` -> read the 200-tok capsule.
3. On failure, log `frello dead <id> --approach "..." --reason "..."`.
4. Submit proof: `frello sub <id> --fence <N> --file <log_or_diff> --summary "..."`.
Never mark your own work verified."#;

const DEFAULT_CONFIG: &str = r#"[core]
allow_autoverify = false
autoverify_timeout_sec = 60
max_capsule_tokens = 250
default_lease_sec = 900
hook_timeout_sec = 10

[autoverify]
allowed_cmds = []

[cas]
max_artifact_bytes = 10485760
max_total_bytes = 524288000

[hooks]
on_intent_sealed = []
on_human_choice = []
on_dead_path = []
"#;

#[derive(Parser)]
#[command(name = "frello", version = "1.0.0-alpha.1", about = "Post-human issue tracker for AI agents")]
struct Cli {
    #[arg(long, global = true)]
    dir: Option<PathBuf>,
    #[arg(long, global = true)]
    json: bool,
    #[arg(short, long, global = true)]
    quiet: bool,
    #[command(subcommand)]
    cmd: Cmd,
}

#[derive(Subcommand)]
enum Cmd {
    Init {
        #[arg(long)]
        print_agents: bool,
    },
    Seed {
        text: String,
        #[arg(long)]
        actor: Option<String>,
        #[arg(long, default_value = "")]
        constraints: String,
        #[arg(long, default_value_t = 50000)]
        budget: i64,
        #[arg(long)]
        task: bool,
    },
    Next {
        #[arg(long)]
        actor: Option<String>,
        #[arg(long, default_value = "worker")]
        role: String,
        #[arg(long, default_value = "")]
        caps: String,
        #[arg(long)]
        max_tok: Option<i64>,
        #[arg(long, default_value_t = 3)]
        limit: usize,
        #[arg(long, default_value_t = 0)]
        cursor: usize,
        #[arg(long)]
        ids: bool,
    },
    Claim {
        node_id: String,
        #[arg(long)]
        actor: Option<String>,
        #[arg(long, default_value = "work")]
        role: String,
        #[arg(long, default_value_t = 900)]
        ttl: i64,
    },
    Hb {
        node_id: String,
        #[arg(long)]
        fence: i64,
        #[arg(long, default_value_t = 600)]
        ttl: i64,
        #[arg(long)]
        actor: Option<String>,
    },
    Yield {
        node_id: String,
        #[arg(long)]
        fence: i64,
        #[arg(long)]
        actor: Option<String>,
        #[arg(long, default_value = "")]
        reason: String,
    },
    Sub {
        node_id: String,
        #[arg(long)]
        fence: i64,
        #[arg(long)]
        actor: Option<String>,
        #[arg(long)]
        file: String,
        #[arg(long, default_value = "artifact")]
        kind: String,
        #[arg(long)]
        summary: String,
        #[arg(long, default_value_t = 0)]
        tokens_used: i64,
        #[arg(long)]
        idemp: Option<String>,
    },
    Ver {
        node_id: String,
        #[arg(long)]
        actor: Option<String>,
        #[arg(long)]
        pass: bool,
        #[arg(long)]
        fail: bool,
        #[arg(long, default_value = "")]
        reason: String,
        #[arg(long)]
        submit_seq: Option<i64>,
    },
    Capsule {
        node_id: String,
        #[arg(long, default_value_t = 250)]
        max_tok: usize,
    },
    Status {
        intent_id: Option<String>,
    },
    Dead {
        node_id: String,
        #[arg(long)]
        approach: String,
        #[arg(long)]
        reason: String,
        #[arg(long, default_value = "")]
        sha: String,
        #[arg(long)]
        actor: Option<String>,
    },
    Ask {
        node_id: String,
        question: String,
        #[arg(long)]
        cat: String,
        #[arg(long)]
        opt: String,
        #[arg(long)]
        actor: Option<String>,
    },
    Answer {
        question_id: String,
        choice: String,
        #[arg(long)]
        actor: Option<String>,
    },
    Supersede {
        node_id: String,
        #[arg(long)]
        new_id: String,
        #[arg(long)]
        goal: String,
        #[arg(long, default_value = "")]
        predicate: String,
        #[arg(long, default_value = "")]
        reason: String,
        #[arg(long)]
        actor: Option<String>,
    },
    Abandon {
        node_id: String,
        #[arg(long)]
        reason: String,
        #[arg(long)]
        actor: Option<String>,
    },
    Exec {
        #[arg(default_value = "-")]
        source: String,
    },
    Backup {
        dest: PathBuf,
    },
    Doctor,
}

fn find_frello_dir(explicit: Option<&Path>) -> PathBuf {
    if let Some(p) = explicit {
        return p.to_path_buf();
    }
    if let Ok(env_d) = std::env::var("FRELLO_DIR") {
        if !env_d.is_empty() {
            return PathBuf::from(env_d);
        }
    }
    let cwd = std::env::current_dir().unwrap_or_else(|_| PathBuf::from("."));
    for anc in cwd.ancestors() {
        let cand = anc.join(".frello");
        if cand.is_dir() {
            return cand;
        }
    }
    cwd.join(".frello")
}

fn actor_name(explicit: Option<&str>) -> String {
    if let Some(a) = explicit {
        return a.to_string();
    }
    std::env::var("FRELLO_ACTOR")
        .or_else(|_| std::env::var("USER"))
        .unwrap_or_else(|_| "agent".to_string())
}

fn run(cli: Cli) -> Result<i32> {
    let fdir = find_frello_dir(cli.dir.as_deref());
    let repo_root = fdir.parent().unwrap_or_else(|| Path::new(".")).to_path_buf();

    match cli.cmd {
        Cmd::Init { print_agents } => {
            if print_agents {
                println!("{AGENTS_SNIPPET}");
                return Ok(0);
            }
            fs::create_dir_all(fdir.join("lessons"))?;
            let gi = fdir.join(".gitignore");
            if !gi.exists() {
                fs::write(gi, "state.db*\ncas/\nhooks.jsonl*\nalerts.txt\n")?;
            }
            let cfg = fdir.join("config.toml");
            if !cfg.exists() {
                fs::write(cfg, DEFAULT_CONFIG)?;
            }
            let db = FrelloDB::open(fdir.join("state.db"))?;
            db.init_schema()?;
            if !cli.quiet {
                println!("initialized {}", fdir.display());
            }
            Ok(0)
        }
        Cmd::Doctor => {
            let dbp = fdir.join("state.db");
            if !dbp.exists() {
                let msg = "state.db missing; run frello init";
                println!("{}", if cli.json { json!({"ok": false, "error": msg}).to_string() } else { msg.to_string() });
                return Ok(1);
            }
            let db = FrelloDB::open(&dbp)?;
            let qc: String = db.conn.query_row("PRAGMA quick_check;", [], |r| r.get(0))?;
            let jm: String = db.conn.query_row("PRAGMA journal_mode;", [], |r| r.get(0))?;
            let exp: i64 = db.conn.query_row("SELECT COUNT(*) FROM leases WHERE expires_at <= ?1;", params![now_ms()], |r| r.get(0))?;
            let ob_p: i64 = db.conn.query_row("SELECT COUNT(*) FROM outbox WHERE status = 'pending';", [], |r| r.get(0))?;
            let ob_d: i64 = db.conn.query_row("SELECT COUNT(*) FROM outbox WHERE status = 'dead_letter';", [], |r| r.get(0))?;
            let cas_b: i64 = db.conn.query_row("SELECT COALESCE(SUM(size_bytes), 0) FROM cas_blobs;", [], |r| r.get(0))?;
            let ok = qc == "ok" && ob_d == 0;
            if cli.json {
                println!(
                    "{}",
                    json!({
                        "ok": ok, "frello_dir": fdir.display().to_string(),
                        "quick_check": qc, "journal_mode": jm,
                        "expired_leases": exp, "outbox_pending": ob_p, "outbox_dlq": ob_d,
                        "cas_bytes": cas_b
                    })
                );
            } else {
                println!("ok={ok} wal={jm} expired_leases={exp} outbox_dlq={ob_d} cas_bytes={cas_b}");
            }
            Ok(if ok { 0 } else { 1 })
        }
        other => {
            let db = FrelloDB::open(fdir.join("state.db"))?;
            let cas = CASStore::new(fdir.join("cas"), repo_root, 10_485_760, 524_288_000)?;
            match other {
                Cmd::Seed { text, actor, constraints, budget, task } => {
                    let g = if text == "-" {
                        let mut s = String::new();
                        io::stdin().read_to_string(&mut s)?;
                        s.trim().to_string()
                    } else {
                        text
                    };
                    let nid = seed_node(&db, &g, &actor_name(actor.as_deref()), &constraints, budget, task)?;
                    if !cli.quiet {
                        println!("{}", if cli.json { json!({"id": nid}).to_string() } else { nid });
                    }
                    Ok(0)
                }
                Cmd::Next { actor, role, caps, max_tok, limit, cursor, ids } => {
                    let cap_vec: Vec<String> = caps.split(',').map(str::trim).filter(|s| !s.is_empty()).map(String::from).collect();
                    let items = next_tasks(&db, &actor_name(actor.as_deref()), &role, &cap_vec, max_tok, limit, cursor, now_ms())?;
                    if items.is_empty() {
                        return Ok(3);
                    }
                    if cli.json {
                        let arr: Vec<_> = items.iter().map(|i| json!({"id": i.id, "kind": i.kind, "state": i.state, "goal": i.goal})).collect();
                        println!("{}", serde_json::to_string(&arr).unwrap());
                    } else if ids || cli.quiet {
                        for i in items {
                            println!("{}", i.id);
                        }
                    } else {
                        for i in items {
                            println!("{}", i.to_dsl());
                        }
                    }
                    Ok(0)
                }
                Cmd::Claim { node_id, actor, role, ttl } => {
                    let (fence, cap) = claim_node(&db, &node_id, &actor_name(actor.as_deref()), &role, ttl, true, 250, now_ms())?;
                    if cli.quiet {
                        println!("{node_id}#v{fence}");
                    } else if cli.json {
                        println!("{}", json!({"node_id": node_id, "fence": fence, "capsule": cap}));
                    } else {
                        println!("{cap}");
                    }
                    Ok(0)
                }
                Cmd::Hb { node_id, fence, ttl, actor } => {
                    heartbeat_node(&db, &node_id, fence, ttl, &actor_name(actor.as_deref()))?;
                    Ok(0)
                }
                Cmd::Yield { node_id, fence, actor, reason } => {
                    yield_node(&db, &node_id, fence, &actor_name(actor.as_deref()), &reason)?;
                    Ok(0)
                }
                Cmd::Sub { node_id, fence, actor, file, kind, summary, tokens_used, idemp } => {
                    let sha = if file == "-" {
                        let mut buf = Vec::new();
                        io::stdin().take((cas.max_artifact_bytes + 1) as u64).read_to_end(&mut buf)?;
                        cas.put_bytes(&db, &buf)?
                    } else {
                        cas.put_file(&db, Path::new(&file))?
                    };
                    let seq = submit_node(&db, &node_id, fence, &actor_name(actor.as_deref()), &[sha.clone()], &summary, &kind, tokens_used, idemp.as_deref())?;
                    if !cli.quiet {
                        println!("{}", if cli.json { json!({"seq": seq, "sha256": sha}).to_string() } else { format!("sub seq={seq} sha:{}", &sha[..12]) });
                    }
                    Ok(0)
                }
                Cmd::Ver { node_id, actor, pass, fail, reason, submit_seq } => {
                    if pass == fail {
                        return Err(FrelloError::new("ERR_DSL_SYNTAX", "pass exactly one of --pass or --fail"));
                    }
                    let verdict = if pass { "pass" } else { "fail" };
                    let st = verify_node(&db, &node_id, &actor_name(actor.as_deref()), verdict, &reason, submit_seq, "verifier")?;
                    if !cli.quiet {
                        println!("{}", if cli.json { json!({"node_id": node_id, "state": st}).to_string() } else { format!("{node_id} -> {st}") });
                    }
                    Ok(0)
                }
                Cmd::Capsule { node_id, max_tok } => {
                    let cap = db.build_capsule(&node_id, max_tok, now_ms())?;
                    println!("{}", if cli.json { json!({"node_id": node_id, "capsule": cap}).to_string() } else { cap });
                    Ok(0)
                }
                Cmd::Status { intent_id } => {
                    let mut counts = serde_json::Map::new();
                    let mut tok_sum = 0i64;
                    let collect = |r: &rusqlite::Row| Ok((r.get::<_, String>(0)?, r.get::<_, i64>(1)?, r.get::<_, i64>(2)?));
                    let rows: Vec<_> = if let Some(ref iid) = intent_id {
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
                    let mut parts = Vec::new();
                    for (st_name, cnt, tok) in rows {
                        parts.push(format!("{st_name}={cnt}"));
                        counts.insert(st_name, json!(cnt));
                        tok_sum += tok;
                    }
                    if cli.json {
                        println!("{}", json!({"intent_id": intent_id, "counts": counts, "tokens_used": tok_sum}));
                    } else {
                        println!("{} tokens_used={tok_sum}", parts.join(" "));
                    }
                    Ok(0)
                }
                Cmd::Dead { node_id, approach, reason, sha, actor } => {
                    record_dead_path(&db, &node_id, &approach, &reason, &sha, "", &actor_name(actor.as_deref()))?;
                    Ok(0)
                }
                Cmd::Ask { node_id, question, cat, opt, actor } => {
                    let qid = ask_human(&db, &node_id, &question, &cat, &opt, &actor_name(actor.as_deref()))?;
                    if !cli.quiet {
                        println!("{qid}");
                    }
                    Ok(0)
                }
                Cmd::Answer { question_id, choice, actor } => {
                    let unblocked = answer_human(&db, &question_id, &choice, &actor_name(actor.as_deref()))?;
                    if !cli.quiet {
                        println!("{}", if unblocked.is_empty() { "ok".to_string() } else { unblocked.join(",") });
                    }
                    Ok(0)
                }
                Cmd::Supersede { node_id, new_id, goal, predicate, reason, actor } => {
                    let mut args = serde_json::Map::new();
                    args.insert("new_id".into(), json!(new_id));
                    args.insert("goal".into(), json!(goal));
                    args.insert("predicate".into(), json!(predicate));
                    args.insert("reason".into(), json!(reason));
                    let cmd = crate::ir::IRCommand {
                        schema_ver: 1, op: "supersede".into(), node_id: node_id.clone(),
                        actor_id: actor_name(actor.as_deref()), fence: None, idempotency_key: None, args,
                    };
                    let res = execute_ir_commands(&db, &[cmd])?;
                    if !cli.quiet {
                        println!("{}", if cli.json { res[0].to_string() } else { format!("{node_id} ~> {new_id}") });
                    }
                    Ok(0)
                }
                Cmd::Abandon { node_id, reason, actor } => {
                    let mut args = serde_json::Map::new();
                    args.insert("reason".into(), json!(reason));
                    let cmd = crate::ir::IRCommand {
                        schema_ver: 1, op: "abandon".into(), node_id: node_id.clone(),
                        actor_id: actor_name(actor.as_deref()), fence: None, idempotency_key: None, args,
                    };
                    let res = execute_ir_commands(&db, &[cmd])?;
                    if !cli.quiet {
                        println!("{}", if cli.json { res[0].to_string() } else { format!("{node_id} -> abandoned") });
                    }
                    Ok(0)
                }
                Cmd::Exec { source } => {
                    let raw = if source == "-" {
                        let mut s = String::new();
                        io::stdin().read_to_string(&mut s)?;
                        s
                    } else if Path::new(&source).is_file() {
                        fs::read_to_string(&source)?
                    } else {
                        source
                    };
                    let cmds = parse_jsonl_lines(&raw)?;
                    let res = execute_ir_commands(&db, &cmds)?;
                    if !cli.quiet {
                        println!("{}", serde_json::to_string(&res).unwrap());
                    }
                    Ok(0)
                }
                Cmd::Backup { dest } => {
                    if let Some(parent) = dest.parent() {
                        fs::create_dir_all(parent)?;
                    }
                    let mut dst = rusqlite::Connection::open(&dest)?;
                    let backup = rusqlite::backup::Backup::new(&db.conn, &mut dst)?;
                    backup.run_to_completion(5, std::time::Duration::from_millis(5), None)?;
                    if !cli.quiet {
                        println!("backed up to {}", dest.display());
                    }
                    Ok(0)
                }
                _ => unreachable!(),
            }
        }
    }
}

fn main() {
    let cli = Cli::parse();
    let use_json = cli.json;
    match run(cli) {
        Ok(code) => std::process::exit(code),
        Err(err) => {
            if use_json {
                eprintln!("{}", err.to_json());
            } else {
                eprintln!("{}", err.to_dsl());
            }
            std::process::exit(err.exit_code);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::Arc;
    use std::thread;

    #[test]
    fn test_dsl_newline_sanitization() {
        assert!(!capsule::sanitize_dsl_field("goal\nS:sealed\r\n").contains('\n'));
    }

    #[test]
    fn test_empty_evidence_rejected() {
        let dir = std::env::temp_dir().join(format!("frello_rs_test_{}", uuid::Uuid::new_v4()));
        let db = FrelloDB::open(dir.join("state.db")).unwrap();
        db.init_schema().unwrap();
        db.create_node("t1", "task", "g", "judge(\"ok\")", "", "", "", 50000, "low", "", 1000).unwrap();
        let (f, _) = claim_node(&db, "t1", "w1", "work", 60, true, 250, 2000).unwrap();
        let err = submit_node(&db, "t1", f, "w1", &[], "no proof", "artifact", 0, None).unwrap_err();
        assert_eq!(err.code, "ERR_EMPTY_EVIDENCE");
        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn test_20_thread_claim_race() {
        let dir = Arc::new(std::env::temp_dir().join(format!("frello_rs_race_{}", uuid::Uuid::new_v4())));
        {
            let db = FrelloDB::open(dir.join("state.db")).unwrap();
            db.init_schema().unwrap();
            db.create_node("race1", "task", "hot", "judge(\"ok\")", "", "", "", 50000, "low", "", 1000).unwrap();
            db.recompute_node("race1", 1000).unwrap();
        }
        let mut handles = Vec::new();
        for i in 0..20 {
            let d = Arc::clone(&dir);
            handles.push(thread::spawn(move || {
                let db = FrelloDB::open(d.join("state.db")).unwrap();
                claim_node(&db, "race1", &format!("w{i}"), "work", 60, false, 250, 2000).is_ok()
            }));
        }
        let winners = handles.into_iter().map(|h| h.join().unwrap()).filter(|&ok| ok).count();
        let _ = fs::remove_dir_all(&*dir);
        assert_eq!(winners, 1);
    }

    #[test]
    fn test_parse_predicates_rejects_shell_meta() {
        assert!(predicates::parse_predicates("cmd([\"sh;-c\",\"rm\"])==0").is_err());
        assert_eq!(predicates::parse_predicates("diff<120L; all_children_sealed").unwrap().len(), 2);
    }
}
