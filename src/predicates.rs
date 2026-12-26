//! Flat done_when (P:) predicate parser and serializer.

use crate::errors::{FrelloError, Result};

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum PredicateCheck {
    Cmd { argv: Vec<String>, expected_rc: i32 },
    Exists { path: String },
    Diff { max_lines: usize },
    AllChildrenSealed,
    Judge { rubric: String },
}

fn split_semicolons(expr: &str) -> Result<Vec<String>> {
    let mut parts = Vec::new();
    let mut buf = String::new();
    let mut in_quotes = false;
    let mut escaped = false;
    for ch in expr.chars() {
        if escaped {
            buf.push(ch);
            escaped = false;
            continue;
        }
        if ch == '\\' && in_quotes {
            buf.push(ch);
            escaped = true;
            continue;
        }
        if ch == '"' {
            in_quotes = !in_quotes;
            buf.push(ch);
            continue;
        }
        if ch == ';' && !in_quotes {
            let t = buf.trim().to_string();
            if !t.is_empty() {
                parts.push(t);
            }
            buf.clear();
            continue;
        }
        buf.push(ch);
    }
    if in_quotes {
        return Err(FrelloError::new("ERR_DSL_SYNTAX", "unterminated quote in predicate"));
    }
    let tail = buf.trim().to_string();
    if !tail.is_empty() {
        parts.push(tail);
    }
    Ok(parts)
}

fn has_shell_meta(s: &str) -> bool {
    s.chars().any(|c| matches!(c, '&' | '|' | ';' | '$' | '`' | '>' | '<'))
}

pub fn parse_predicates(expr: &str) -> Result<Vec<PredicateCheck>> {
    let expr = expr.trim();
    if expr.is_empty() {
        return Ok(Vec::new());
    }
    if expr.chars().count() > 240 {
        return Err(FrelloError::new("ERR_GOAL_TOO_LONG", format!("predicate len={} max=240", expr.chars().count())));
    }
    let mut out = Vec::new();
    for part in split_semicolons(expr)? {
        if part == "all_children_sealed" {
            out.push(PredicateCheck::AllChildrenSealed);
            continue;
        }
        if let Some(rest) = part.strip_prefix("cmd(") {
            if let Some((argv_str, rc_str)) = rest.rsplit_once(")==") {
                let argv: Vec<String> = serde_json::from_str(argv_str)
                    .map_err(|e| FrelloError::new("ERR_DSL_SYNTAX", format!("invalid cmd argv: {e}")))?;
                if argv.is_empty() || argv.iter().any(|a| a.is_empty()) {
                    return Err(FrelloError::new("ERR_DSL_SYNTAX", "cmd argv must be non-empty list[str]"));
                }
                if has_shell_meta(&argv[0]) {
                    return Err(FrelloError::new("ERR_DSL_SYNTAX", format!("disallowed shell chars in {}", argv[0])));
                }
                let expected_rc: i32 = rc_str
                    .parse()
                    .map_err(|_| FrelloError::new("ERR_DSL_SYNTAX", format!("invalid rc={rc_str}")))?;
                out.push(PredicateCheck::Cmd { argv, expected_rc });
                continue;
            }
        }
        if let Some(inner) = part.strip_prefix("exists(\"").and_then(|s| s.strip_suffix("\")")) {
            if inner.starts_with('/') || inner.split('/').any(|seg| seg == "..") || inner.contains('\\') {
                return Err(FrelloError::new("ERR_PATH_OUTSIDE_REPO", format!("invalid exists path={inner:?}")));
            }
            out.push(PredicateCheck::Exists { path: inner.to_string() });
            continue;
        }
        if let Some(num_str) = part.strip_prefix("diff<").and_then(|s| s.strip_suffix('L')) {
            let max_lines: usize = num_str
                .parse()
                .map_err(|_| FrelloError::new("ERR_DSL_SYNTAX", format!("invalid diff limit={num_str}")))?;
            if max_lines == 0 {
                return Err(FrelloError::new("ERR_DSL_SYNTAX", "diff line limit must be > 0"));
            }
            out.push(PredicateCheck::Diff { max_lines });
            continue;
        }
        if let Some(rubric) = part.strip_prefix("judge(\"").and_then(|s| s.strip_suffix("\")")) {
            out.push(PredicateCheck::Judge { rubric: rubric.to_string() });
            continue;
        }
        return Err(FrelloError::new("ERR_DSL_SYNTAX", format!("unknown predicate={part:?}")));
    }
    Ok(out)
}
