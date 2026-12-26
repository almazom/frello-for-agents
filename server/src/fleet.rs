//! Only the adapter attaches committed source blobs. Keep them out of deck,
//! MCP responses and the append-only event stream.
use super::{Digest, Sha256, V};

fn routed(routes: &str, project: &str, repo: &str) -> bool {
    let digest = format!(
        "{:x}",
        Sha256::digest(format!("{project}\n{repo}").as_bytes())
    );
    routes.split_whitespace().any(|entry| entry == digest)
}

pub fn allowed(project: &str, card: &V) -> bool {
    let Some(repo) = card["fleet_repo"].as_str() else {
        return false;
    };
    routed(
        &std::env::var("CODE_FLEET").unwrap_or_default(),
        project,
        repo,
    )
}

fn valid(card: &V, s: &V) -> bool {
    let (Some(paths), Some(files), Some(base), Some(repo)) = (
        card["files"].as_array(),
        s["files"].as_object(),
        s["base"].as_str(),
        s["repo"].as_str(),
    ) else {
        return false;
    };
    !repo.is_empty()
        && repo.len() <= 128
        && base.len() == 40
        && base.bytes().all(|b| b.is_ascii_hexdigit())
        && paths.len() == files.len()
        && (1..=6).contains(&paths.len())
        && files.len() <= 6
        && files.values().all(|x| {
            x.as_str()
                .is_some_and(|text| text.ends_with('\n') && !text.contains('\0'))
        })
        && paths.iter().all(|p| {
            p.as_str().is_some_and(|n| {
                !n.is_empty()
                    && n.split('/').all(|c| !matches!(c, "" | "." | ".." | ".git"))
                    && files.contains_key(n)
            })
        })
        && s.to_string().len() <= 56000
}

pub fn attach(project: &str, card: &mut V, s: &V) -> Result<(), &'static str> {
    if !valid(card, s) {
        return Err("Expected an exact set of scoped source files");
    }
    card["fleet_repo"] = s["repo"].clone();
    if !allowed(project, card) {
        return Err("Fleet scope mismatch");
    }
    card["source_base"] = s["base"].clone();
    Ok(())
}
pub fn clear(card: &mut V) {
    if let Some(fields) = card.as_object_mut() {
        fields.remove("fleet_repo");
        fields.remove("source_base");
    }
}
pub fn event_args(a: &V) -> V {
    let mut copy = a.clone();
    if let Some(o) = copy.as_object_mut() {
        o.remove("_fleet");
    }
    copy
}
#[cfg(test)]
mod tests {
    use super::super::json;
    use super::*;
    #[test]
    fn bound_to_project() {
        let routes = format!("{:x}", Sha256::digest(b"scope\nrepo"));
        assert!(routed(&routes, "scope", "repo"));
        assert!(!routed(&routes, "scope", "other"));
        assert!(!routed(&routes, "other", "repo"));
    }
    #[test]
    fn exact_paths_only() {
        let mut s = json!({"repo":"test","base":"a".repeat(40),"files":{"a.rs":"fn f(){}\n"}});
        let card = json!({"files":["a.rs"]});
        assert!(valid(&card, &s));
        assert_eq!(event_args(&json!({"id":"1","_fleet":s})), json!({"id":"1"}));
        s["files"]["b.rs"] = json!("x\n");
        assert!(!valid(&card, &s));
        s["files"] = json!({"../b.rs":"x\n"});
        assert!(!valid(&json!({"files":["../b.rs"]}), &s));
    }
}
