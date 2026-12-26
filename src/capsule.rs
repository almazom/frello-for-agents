//! Read-only CAPSULE v1 builder with conservative ASCII/UTF-8 token estimator.

pub fn estimate_tokens(text: &str) -> usize {
    let bytes = text.as_bytes();
    let ascii = bytes.iter().filter(|b| **b < 128).count();
    let non_ascii = bytes.len() - ascii;
    ((ascii as f64) / 3.5 + (non_ascii as f64) / 2.0).ceil() as usize
}

/// Sanitize single-line DSL field to prevent newline prompt injection (Kimi 3.1 Pro P0).
pub fn sanitize_dsl_field(s: &str) -> String {
    s.replace('\r', " ").replace('\n', " ")
}

#[derive(Debug, Clone)]
pub struct CapsuleNode {
    pub id: String,
    pub kind: String,
    pub state: String,
    pub goal: String,
    pub predicate: String,
    pub constraints: String,
    pub kill_test: String,
    pub budget_tok: i64,
    pub risk: String,
    pub parent_id: Option<String>,
    pub dep_ids: Vec<String>,
    pub supersedes_id: Option<String>,
}

#[derive(Debug, Clone)]
pub struct CapsuleLease {
    pub holder_id: String,
    pub fencing_token: i64,
    pub ttl_min: i64,
}

#[derive(Debug, Clone)]
pub struct CapsuleDepInfo {
    pub node_id: String,
    pub state: String,
    pub evidence_sha: String,
    pub summary: String,
}

#[derive(Debug, Clone)]
pub struct CapsuleDeadPath {
    pub approach: String,
    pub reason: String,
    pub evidence_sha: String,
}

#[derive(Debug, Clone)]
pub struct CapsuleData {
    pub node: CapsuleNode,
    pub lease: Option<CapsuleLease>,
    pub parent: Option<(String, String, String)>,
    pub deps: Vec<CapsuleDepInfo>,
    pub dead_paths: Vec<CapsuleDeadPath>,
}

pub fn build_capsule(data: &CapsuleData, max_tokens: usize) -> String {
    let n = &data.node;
    let mut links: Vec<String> = Vec::new();
    if let Some(ref pid) = n.parent_id {
        links.push(format!("^{pid}"));
    }
    for d in &n.dep_ids {
        links.push(format!("<{d}"));
    }
    if let Some(ref sid) = n.supersedes_id {
        links.push(format!("~>{sid}"));
    }

    let n_line = if links.is_empty() {
        format!("N:{}", n.id)
    } else {
        format!("N:{} {}", n.id, links.join(" "))
    };
    let mut state_line = format!("K:{} S:{}", n.kind, n.state);
    if let Some(ref l) = data.lease {
        state_line.push_str(&format!(
            " L:{}#v{} +{}m",
            sanitize_dsl_field(&l.holder_id),
            l.fencing_token,
            l.ttl_min
        ));
    }

    let mut header = vec![n_line, state_line, format!("G:{}", sanitize_dsl_field(&n.goal))];
    if !n.predicate.is_empty() {
        header.push(format!("P:{}", sanitize_dsl_field(&n.predicate)));
    }
    if !n.constraints.is_empty() {
        header.push(format!("C:{}", sanitize_dsl_field(&n.constraints)));
    }
    if !n.kill_test.is_empty() {
        header.push(format!("KTEST:{}", sanitize_dsl_field(&n.kill_test)));
    }
    header.push(format!("B:tok={}k risk={}", n.budget_tok / 1000, n.risk));

    let footer = "=== END CAPSULE ===";
    let mut selected: Vec<String> = Vec::new();
    let mut truncated = 0usize;

    let calc_toks = |hdr: &[String], extra: &[String]| -> usize {
        let mut all = hdr.to_vec();
        all.extend_from_slice(extra);
        all.push(footer.to_string());
        estimate_tokens(&all.join("\n")) + 12
    };

    if !data.dead_paths.is_empty() {
        let mut sec = vec!["--- DEAD PATHS ---".to_string()];
        for dp in data.dead_paths.iter().take(3) {
            let sha_part = if dp.evidence_sha.is_empty() {
                String::new()
            } else {
                format!("@sha:{}", &dp.evidence_sha[..dp.evidence_sha.len().min(8)])
            };
            let line = format!(
                "X:dead({} -> {}{})",
                sanitize_dsl_field(&dp.approach),
                sanitize_dsl_field(&dp.reason),
                sha_part
            );
            let mut probe = selected.clone();
            probe.extend(sec.clone());
            probe.push(line.clone());
            if calc_toks(&header, &probe) <= max_tokens {
                sec.push(line);
            } else {
                truncated += 1;
            }
        }
        if sec.len() > 1 {
            selected.extend(sec);
        }
        if data.dead_paths.len() > 3 {
            truncated += data.dead_paths.len() - 3;
        }
    }

    if !data.deps.is_empty() {
        let mut sec = vec!["--- DEPS ---".to_string()];
        for dep in &data.deps {
            let ev = if dep.evidence_sha.is_empty() {
                String::new()
            } else {
                format!(
                    " E:sha:{}(\"{}\")",
                    &dep.evidence_sha[..dep.evidence_sha.len().min(8)],
                    sanitize_dsl_field(&dep.summary)
                )
            };
            let line = format!("<{} [{}]{}", dep.node_id, dep.state, ev);
            let mut probe = selected.clone();
            probe.extend(sec.clone());
            probe.push(line.clone());
            if calc_toks(&header, &probe) <= max_tokens {
                sec.push(line);
            } else {
                truncated += 1;
            }
        }
        if sec.len() > 1 {
            selected.extend(sec);
        }
    }

    if let Some((ref pid, ref pgoal, ref ppred)) = data.parent {
        let pline = if ppred.is_empty() {
            format!("N:{pid} | G:{}", sanitize_dsl_field(pgoal))
        } else {
            format!(
                "N:{pid} | G:{} | P:{}",
                sanitize_dsl_field(pgoal),
                sanitize_dsl_field(ppred)
            )
        };
        let mut probe = selected.clone();
        probe.push("--- PARENT ---".to_string());
        probe.push(pline.clone());
        if calc_toks(&header, &probe) <= max_tokens {
            selected.push("--- PARENT ---".to_string());
            selected.push(pline);
        } else {
            truncated += 1;
        }
    }

    if truncated > 0 {
        selected.push(format!("...truncated(+{truncated}_items)"));
    }

    let mut body = header;
    body.extend(selected);
    body.push(footer.to_string());
    let joined = body.join("\n");
    let est = estimate_tokens(&format!("=== CAPSULE v1 {} (est: 999 tok) ===\n{}", n.id, joined));
    format!("=== CAPSULE v1 {} (est: {} tok) ===\n{}", n.id, est, joined)
}
