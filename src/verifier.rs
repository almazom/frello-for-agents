//! Sandboxed AutoVerifier (shell=false, symlink check before canonicalize, untracked diff<NL).

use crate::errors::{FrelloError, Result};
use crate::predicates::PredicateCheck;
use std::fs;
use std::path::Path;
use std::process::{Command, Stdio};

#[derive(Debug, Clone)]
pub struct VerifyOutcome {
    pub passed: bool,
    pub reason: String,
    #[allow(dead_code)]
    pub details: Vec<String>,
}

fn check_repo_file(repo_root: &Path, rel: &str) -> Result<std::path::PathBuf> {
    let candidate = repo_root.join(rel);
    let meta = fs::symlink_metadata(&candidate)
        .map_err(|_| FrelloError::new("ERR_FILE_NOT_FOUND", format!("missing: {rel}")))?;
    if meta.file_type().is_symlink() {
        return Err(FrelloError::new("ERR_PATH_OUTSIDE_REPO", format!("symlink rejected: {rel}")));
    }
    let root = repo_root.canonicalize().unwrap_or_else(|_| repo_root.to_path_buf());
    let resolved = candidate.canonicalize()?;
    if !resolved.starts_with(&root) {
        return Err(FrelloError::new("ERR_PATH_OUTSIDE_REPO", format!("outside repo: {rel}")));
    }
    Ok(resolved)
}

pub fn verify_commit_sha(repo_root: &Path, rev: &str) -> Result<String> {
    let out = Command::new("git")
        .args(["rev-parse", "--verify", rev])
        .current_dir(repo_root)
        .env_clear()
        .env("PATH", "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin")
        .output()
        .map_err(|e| FrelloError::new("ERR_IO", format!("git rev-parse failed: {e}")))?;
    if !out.status.success() {
        return Err(FrelloError::new("ERR_DSL_SYNTAX", format!("invalid commit_sha: {rev}")));
    }
    Ok(String::from_utf8_lossy(&out.stdout).trim().to_string())
}

fn count_diff_lines(repo_root: &Path, base_ref: Option<&str>) -> Result<usize> {
    let range_arg;
    let diff_args: Vec<&str> = if let Some(base) = base_ref {
        range_arg = format!("{base}..HEAD");
        vec!["diff", "--numstat", &range_arg]
    } else {
        vec!["diff", "--numstat"]
    };
    let tracked = Command::new("git")
        .args(&diff_args)
        .current_dir(repo_root)
        .env_clear()
        .env("PATH", "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin")
        .output();
    let mut total = 0usize;
    if let Ok(out) = tracked {
        if out.status.success() {
            for line in String::from_utf8_lossy(&out.stdout).lines() {
                let parts: Vec<&str> = line.split('\t').collect();
                if parts.len() >= 2 {
                    total += parts[0].parse::<usize>().unwrap_or(0);
                    total += parts[1].parse::<usize>().unwrap_or(0);
                }
            }
        }
    }
    // Include untracked files so AutoVerifier cannot bypass diff<NL budget (v0.1.3 parity).
    let untracked = Command::new("git")
        .args(["ls-files", "--others", "--exclude-standard"])
        .current_dir(repo_root)
        .env_clear()
        .env("PATH", "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin")
        .output();
    if let Ok(out) = untracked {
        if out.status.success() {
            for rel in String::from_utf8_lossy(&out.stdout).lines() {
                if rel.trim().is_empty() || rel.starts_with(".frello/") {
                    continue;
                }
                let p = repo_root.join(rel);
                if let Ok(meta) = fs::symlink_metadata(&p) {
                    if meta.is_file() && meta.len() < 1_048_576 {
                        if let Ok(content) = fs::read_to_string(&p) {
                            total += content.lines().count();
                        }
                    }
                }
            }
        }
    }
    Ok(total)
}

pub fn run_predicates(
    repo_root: &Path,
    predicates: &[PredicateCheck],
    allow_cmd: bool,
    base_ref: Option<&str>,
) -> VerifyOutcome {
    if predicates.is_empty() {
        return VerifyOutcome {
            passed: false,
            reason: "empty_predicate_requires_manual_verify".to_string(),
            details: vec!["FAIL empty predicate: ver --auto requires at least one predicate".to_string()],
        };
    }
    let mut details = Vec::new();
    for p in predicates {
        match p {
            PredicateCheck::Exists { path } => match check_repo_file(repo_root, path) {
                Ok(_) => details.push(format!("PASS exists({path})")),
                Err(e) => {
                    details.push(format!("FAIL exists({path}): {}", e.message));
                    return VerifyOutcome {
                        passed: false,
                        reason: format!("file_missing:{path}"),
                        details,
                    };
                }
            },
            PredicateCheck::Diff { max_lines } => {
                let actual = count_diff_lines(repo_root, base_ref).unwrap_or(usize::MAX);
                if actual < *max_lines {
                    details.push(format!("PASS diff<{max_lines} (actual={actual})"));
                } else {
                    details.push(format!("FAIL diff<{max_lines} (actual={actual})"));
                    return VerifyOutcome {
                        passed: false,
                        reason: format!("diff_exceeded:{actual}>={max_lines}"),
                        details,
                    };
                }
            }
            PredicateCheck::Cmd { argv, expected_rc } => {
                if !allow_cmd {
                    details.push("SKIP cmd (allow_autoverify=false)".to_string());
                    return VerifyOutcome {
                        passed: false,
                        reason: "autoverify_cmd_disabled".to_string(),
                        details,
                    };
                }
                let prog = &argv[0];
                let status = Command::new(prog)
                    .args(&argv[1..])
                    .current_dir(repo_root)
                    .env_clear()
                    .env("PATH", "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin")
                    .stdin(Stdio::null())
                    .stdout(Stdio::piped())
                    .stderr(Stdio::piped())
                    .status();
                match status {
                    Ok(st) if st.code() == Some(*expected_rc) => details.push(format!("PASS cmd({prog})")),
                    Ok(st) => {
                        details.push(format!("FAIL cmd({prog}) code={:?} expected={expected_rc}", st.code()));
                        return VerifyOutcome {
                            passed: false,
                            reason: format!("cmd_failed:{prog}"),
                            details,
                        };
                    }
                    Err(e) => {
                        details.push(format!("FAIL cmd({prog}) err={e}"));
                        return VerifyOutcome {
                            passed: false,
                            reason: format!("cmd_spawn_err:{prog}"),
                            details,
                        };
                    }
                }
            }
            PredicateCheck::AllChildrenSealed => {
                details.push("PASS all_children_sealed (checked by graph state)".to_string());
            }
            PredicateCheck::Judge { rubric } => {
                details.push(format!("MANUAL judge({rubric}) requires verifier"));
                return VerifyOutcome {
                    passed: false,
                    reason: "requires_manual_verifier".to_string(),
                    details,
                };
            }
        }
    }
    VerifyOutcome {
        passed: true,
        reason: "all_predicates_passed".to_string(),
        details,
    }
}
