//! Read-only CAPSULE v1 builder with KV-cache KNOWN/DELTA ordering and UTC anchors.

pub fn estimate_tokens(text: &str) -> usize {
    let mut ascii = 0usize;
    let mut cyrillic_or_latin_ext = 0usize;
    let mut other_unicode = 0usize;
    for c in text.chars() {
        if c.is_ascii() {
            ascii += 1;
        } else if ('\u{0080}'..='\u{04FF}').contains(&c) {
            cyrillic_or_latin_ext += 1;
        } else {
            other_unicode += 1;
        }
    }
    ((ascii as f64) / 3.5 + (cyrillic_or_latin_ext as f64) / 2.2 + (other_unicode as f64)).ceil() as usize
}

/// Sanitize single-line DSL field to prevent newline prompt injection (Kimi 3.1 Pro P0).
pub fn sanitize_dsl_field(s: &str) -> String {
    s.replace('\r', " ").replace('\n', " ")
}

/// Format unix milliseconds as compact absolute UTC anchor `@MM-DDTHH:MMZ` (zero deps).
pub fn format_utc_anchor(ms: i64) -> String {
    let secs = (ms.max(0)) / 1000;
    let days = secs / 86_400;
    let sod = secs % 86_400;
    let hour = sod / 3_600;
    let min = (sod % 3_600) / 60;
    // Howard Hinnant civil-from-days algorithm (UTC proleptic Gregorian).
    let z = days + 719_468;
    let era = if z >= 0 { z } else { z - 146_096 } / 146_097;
    let doe = (z - era * 146_097) as u64;
    let yoe = (doe - doe / 1460 + doe / 36524 - doe / 146_096) / 365;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let day = doy - (153 * mp + 2) / 5 + 1;
    let month = if mp < 10 { mp + 3 } else { mp - 9 };
    format!("@{month:02}-{day:02}T{hour:02}:{min:02}Z")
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
    pub expires_at_ms: i64,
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
pub struct CapsuleSubmission {
    pub submit_seq: i64,
    pub submitter: String,
    pub sha256: String,
    pub summary: String,
    pub kind: String,
}

#[derive(Debug, Clone)]
pub struct CapsuleData {
    pub node: CapsuleNode,
    pub lease: Option<CapsuleLease>,
    pub parent: Option<(String, String, String)>,
    pub deps: Vec<CapsuleDepInfo>,
    pub dead_paths: Vec<CapsuleDeadPath>,
    pub latest_submission: Option<CapsuleSubmission>,
}

/// Build CAPSULE v1 with static KNOWN prefix first (KV-cache friendly) and volatile DELTA tail last.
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

    // KNOWN prefix — stays byte-identical across lease, state, and TTL changes.
    let mut known = vec![
        format!("=== CAPSULE v1 {} ===", n.id),
        n_line,
        format!("K:{}", n.kind),
        format!("G:{}", sanitize_dsl_field(&n.goal)),
    ];
    if !n.predicate.is_empty() {
        known.push(format!("P:{}", sanitize_dsl_field(&n.predicate)));
    }
    if !n.constraints.is_empty() {
        known.push(format!("C:{}", sanitize_dsl_field(&n.constraints)));
    }
    if !n.kill_test.is_empty() {
        known.push(format!("KTEST:{}", sanitize_dsl_field(&n.kill_test)));
    }

    // DELTA tail — volatile state, lease anchor, budget, dead paths, estimate.
    let mut state_line = format!("S:{}", n.state);
    if let Some(ref l) = data.lease {
        state_line.push_str(&format!(
            " L:{}#v{} {}",
            sanitize_dsl_field(&l.holder_id),
            l.fencing_token,
            format_utc_anchor(l.expires_at_ms)
        ));
    }
    // Explicit `--- STATE ---` header prevents fresh readers from scoping S:/L:/B: to `--- PARENT ---`.
    let delta_head = vec![
        "--- STATE ---".to_string(),
        state_line,
        format!("B:tok={}k risk={}", n.budget_tok / 1000, n.risk),
    ];

    let footer_probe = "=== END CAPSULE (est: 999 tok) ===";
    let mut known_extra: Vec<String> = Vec::new();
    let mut delta_extra: Vec<String> = Vec::new();
    let mut truncated = 0usize;

    let calc_toks = |ke: &[String], de: &[String]| -> usize {
        let mut all = known.clone();
        all.extend_from_slice(ke);
        all.extend_from_slice(&delta_head);
        all.extend_from_slice(de);
        all.push(footer_probe.to_string());
        estimate_tokens(&all.join("\n"))
    };

    // Proof metadata MUST always be visible to verifiers before optional DEPS.
    if let Some(ref sub) = data.latest_submission {
        delta_extra.push("--- PROOF ---".to_string());
        delta_extra.push(format!(
            "SUB:seq={} by={} kind={} E:sha:{} (\"{}\")",
            sub.submit_seq,
            sanitize_dsl_field(&sub.submitter),
            sanitize_dsl_field(&sub.kind),
            sanitize_dsl_field(&sub.sha256),
            sanitize_dsl_field(&sub.summary)
        ));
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
        let mut probe = known_extra.clone();
        probe.push("--- PARENT ---".to_string());
        probe.push(pline.clone());
        if calc_toks(&probe, &delta_extra) <= max_tokens {
            known_extra.push("--- PARENT ---".to_string());
            known_extra.push(pline);
        } else {
            truncated += 1;
        }
    }

    // Reserve DEAD PATHS before DEPS so failed approaches are never crowded out first.
    if !data.dead_paths.is_empty() {
        let mut sec = vec!["--- DEAD PATHS ---".to_string()];
        for dp in data.dead_paths.iter().take(3) {
            let sha_part = if dp.evidence_sha.is_empty() {
                String::new()
            } else {
                format!("@sha:{}", &dp.evidence_sha[..dp.evidence_sha.len().min(8)])
            };
            // Use `:` instead of `->` inside X:dead(...) so `->` stays unique for graph edges.
            let line = format!(
                "X:dead({}: {}{})",
                sanitize_dsl_field(&dp.approach),
                sanitize_dsl_field(&dp.reason),
                sha_part
            );
            let mut probe = delta_extra.clone();
            probe.extend(sec.clone());
            probe.push(line.clone());
            if calc_toks(&known_extra, &probe) <= max_tokens {
                sec.push(line);
            } else {
                truncated += 1;
            }
        }
        if sec.len() > 1 {
            delta_extra.extend(sec);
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
            let mut probe = delta_extra.clone();
            probe.extend(sec.clone());
            probe.push(line.clone());
            if calc_toks(&known_extra, &probe) <= max_tokens {
                sec.push(line);
            } else {
                truncated += 1;
            }
        }
        if sec.len() > 1 {
            delta_extra.extend(sec);
        }
    }

    if truncated > 0 {
        delta_extra.push(format!("...truncated(+{truncated}_items)"));
    }

    let mut body = known;
    body.extend(known_extra);
    body.extend(delta_head);
    body.extend(delta_extra);
    let est = estimate_tokens(&format!("{}\n{}", body.join("\n"), footer_probe));
    body.push(format!("=== END CAPSULE (est: {est} tok) ==="));
    body.join("\n")
}
