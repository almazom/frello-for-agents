use super::{json, DB, V};
use tokio_postgres::Transaction;

pub const META:&str="kind phase parent depends_on supersedes sources tags story before after operator_checks checklist skills preconditions files checks constraints kill_test risk required_caps points budget_tok priority";
pub fn schema(k: &str) -> Option<V> {
    let choices = match k {
        "phase" => vec!["idea", "forming", "ready", "icebox", "cancelled"],
        "kind" => vec!["intent", "epic", "task"],
        "risk" => vec!["low", "medium", "high"],
        "priority" => return Some(json!({"type":"integer","minimum":1,"maximum":5})),
        "points" | "budget_tok" | "tokens_used" => {
            return Some(json!({"type":"integer","minimum":1,"maximum":1000000000}))
        }
        "depends_on" | "sources" | "tags" | "operator_checks" | "checklist" | "skills"
        | "preconditions" | "files" | "checks" | "constraints" | "required_caps" | "completed" => {
            return Some(json!({"type":"array","maxItems":32,"items":{"type":"string"}}))
        }
        _ => return None,
    };
    Some(json!({"type":"string","enum":choices}))
}

pub fn patch(card: &mut V, a: &V) -> Result<(), &'static str> {
    for k in META.split_whitespace() {
        if let Some(v) = a.get(k) {
            if let Some(xs) = v.as_array() {
                if xs
                    .iter()
                    .any(|x| x.as_str().unwrap_or("").trim().is_empty())
                    || xs.iter().collect::<std::collections::HashSet<_>>().len() != xs.len()
                {
                    return Err("Use distinct nonempty list entries");
                }
            }
            card[k] = v.clone();
        }
    }
    if a.get("checklist").is_some() {
        card["completed"] = json!([])
    }
    if card["kind"] == "epic" && card["kill_test"].as_str().unwrap_or("").trim().is_empty() {
        return Err("Epic requires kill_test");
    }
    if card["phase"] == "cancelled" && card["pending"] == true {
        return Err("Resolve the question first");
    }
    if card["phase"] == "ready" && a.get("phase").is_some() {
        card["consecutive_failures"] = json!(0)
    }
    Ok(())
}

pub fn progress(card: &mut V, a: &V, submit: bool) -> Result<(), &'static str> {
    let required = card["checklist"]
        .as_array()
        .map(Vec::as_slice)
        .unwrap_or_default();
    let done = a
        .get("completed")
        .unwrap_or(&card["completed"])
        .as_array()
        .map(Vec::as_slice)
        .unwrap_or_default();
    if done.iter().any(|v| !required.contains(v))
        || (submit && required.iter().any(|v| !done.contains(v)))
    {
        return Err("Use exact checklist entries and complete every item before submission");
    }
    if let Some(n) = a["tokens_used"].as_i64() {
        if n < card["tokens_used"].as_i64().unwrap_or(0) {
            return Err("tokens_used is cumulative");
        }
        card["tokens_used"] = json!(n);
    }
    if let Some(v) = a.get("completed") {
        card["completed"] = v.clone()
    }
    Ok(())
}

// All graph writes hold the same transaction-scoped lock for their project.
pub async fn validate(
    tx: &Transaction<'_>,
    project: &str,
    id: &str,
    card: &V,
) -> Result<(), &'static str> {
    let parent = card["parent"].as_str().unwrap_or("");
    let replaces = card["supersedes"].as_str().unwrap_or("");
    let deps: Vec<&str> = card["depends_on"]
        .as_array()
        .into_iter()
        .flatten()
        .filter_map(V::as_str)
        .collect();
    let mut refs = deps.clone();
    for x in [parent, replaces] {
        if !x.is_empty() {
            refs.push(x)
        }
    }
    if refs.contains(&id) {
        return Err("Self-reference");
    }
    let rows = tx
        .query(
            "SELECT id,card FROM cassettes WHERE project=$1 AND id=ANY($2::text[])",
            &[&project, &refs],
        )
        .await
        .map_err(|_| DB)?;
    if rows.len() != refs.len() {
        return Err("Missing, duplicate or unavailable relationship");
    }
    for row in rows {
        let target: V = row.get(1);
        if row.get::<_, String>(0) == parent
            && (!matches!(target["kind"].as_str(), Some("epic" | "intent"))
                || target["state"] != "open"
                || target["phase"] == "cancelled")
        {
            return Err("Parent must be an open intent or epic");
        }
    }
    if tx
        .query_one(
            "SELECT EXISTS(SELECT 1 FROM cassettes WHERE project=$1 AND card->>'parent'=$2)",
            &[&project, &id],
        )
        .await
        .map_err(|_| DB)?
        .get::<_, bool>(0)
        && (!matches!(card["kind"].as_str(), Some("epic" | "intent"))
            || card["phase"] == "cancelled")
    {
        return Err("Move children first");
    }
    // Called after the tentative write. Any new cycle crosses this card.
    if tx.query_one("WITH RECURSIVE links AS (
 SELECT dependent,prerequisite FROM cassette_edges WHERE project=$1
 UNION SELECT id,card->>'supersedes' FROM cassettes WHERE project=$1 AND card->>'supersedes'<>''
 ), walk(n) AS (SELECT prerequisite FROM links WHERE dependent=$2 UNION SELECT prerequisite FROM links JOIN walk ON dependent=n)
 SELECT EXISTS(SELECT 1 FROM walk WHERE n=$2)",&[&project,&id]).await.map_err(|_|DB)?.get::<_,bool>(0){return Err("Cyclic relationship")}
    Ok(())
}

pub async fn invalidate(
    tx: &Transaction<'_>,
    project: &str,
    id: &str,
    actor: &str,
) -> Result<(), &'static str> {
    let rows=tx.query("WITH RECURSIVE affected(id) AS (
 SELECT dependent FROM cassette_edges WHERE project=$1 AND prerequisite=$2
 UNION SELECT dependent FROM cassette_edges e JOIN affected a ON e.prerequisite=a.id WHERE e.project=$1)
 SELECT id,card FROM cassettes WHERE project=$1 AND id IN (SELECT id FROM affected) AND card->>'state'<>'open' FOR UPDATE",&[&project,&id]).await.map_err(|_|DB)?;
    for row in rows {
        let cid: String = row.get(0);
        let mut c: V = row.get(1);
        reset(&mut c);
        c["phase"] = json!("stale");
        c["revision"] = json!(c["revision"].as_i64().unwrap() + 1);
        let event = json!({"action":"cassette_invalidate","revision":c["revision"],"actor":actor,"arguments":{"source":id}});
        tx.execute("UPDATE cassettes SET card=$2,code_source=NULL,lease_until=NULL,updated_at=clock_timestamp() WHERE id=$1",&[&cid,&c]).await.map_err(|_|DB)?;
        tx.execute(
            "INSERT INTO events(cassette,event) VALUES($1,$2)",
            &[&cid, &event],
        )
        .await
        .map_err(|_| DB)?;
    }
    Ok(())
}

pub fn reset(card: &mut V) {
    for k in ["actor", "verifier", "verdict", "evidence", "sha256"] {
        card[k] = V::Null
    }
    card["retry_requested"] = json!(false);
    card["auto_review"] = json!(false);
    card["rework_pending"] = json!(false);
    card["state"] = json!("open");
    card["completed"] = json!([]);
}
pub fn reject(card: &mut V, verdict: &V, automatic: bool) {
    let fails = card["consecutive_failures"].as_i64().unwrap_or(0) + 1;
    card["consecutive_failures"] = json!(fails);
    card["last_rejection"] = verdict.clone();
    card["retry_requested"] = json!(automatic && fails < 3);
    if fails >= 3 {
        card["phase"] = json!("blocked");
        card["review_escalation"] = json!(true);
        card["pending"] = json!(true);
        card["question"] = json!("Три проверки подряд не пройдены. Что делать с задачей?");
        card["options"] = json!(["Отложить", "Вернуть исполнителю"]);
        card["recommendation"] = verdict.clone();
        card["decision"] = V::Null;
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn three_reviews_stop() {
        let mut c = json!({});
        for i in 1..=3 {
            reset(&mut c);
            reject(&mut c, &json!("needs evidence"), true);
            assert_eq!(c["retry_requested"], i < 3);
            assert_eq!(c["pending"] == true, i == 3);
        }
        assert_eq!(c["phase"], "blocked");
    }
    #[test]
    fn cannot_skip_checks() {
        let mut c = json!({"checklist":["one","two"]});
        assert!(progress(&mut c, &json!({"completed":["one"]}), true).is_err());
        assert!(progress(&mut c, &json!({"completed":["one","two"]}), true).is_ok());
        assert!(progress(&mut c, &json!({"completed":["other"]}), false).is_err());
    }
    #[test]
    fn epic_needs_exit_condition() {
        assert!(patch(&mut json!({}), &json!({"kind":"epic"})).is_err());
        assert!(patch(
            &mut json!({}),
            &json!({"kind":"epic","kill_test":"no demand"})
        )
        .is_ok());
    }
}
