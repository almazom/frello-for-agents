"""Human spore inbox (frello seed), Gardener FTS5 dedup, E:human_choice valve, and 3-line pulse."""

from __future__ import annotations

import json
import re
import uuid

from .db import FrelloDB, now_ms
from .errors import FrelloError
from .ir import validate_field_limits

VALID_ASK_CATEGORIES = frozenset({"taste", "money", "irreversible"})


def format_pulse(
    intent_id: str,
    done_epics: int,
    total_epics: int,
    tokens_used: int,
    question_id: str | None = None,
    question_text: str = "",
    options: str = "",
) -> list[str]:
    """Strictly <= 3 lines outbound pulse for the human."""
    tok_k = tokens_used // 1000
    line1 = f"[INTENT {intent_id}] {done_epics}/{total_epics} epics sealed ({tok_k}k tok)."
    if question_id is None:
        return [line1]
    line2 = f"[BLOCKED {question_id}] {question_text} ({options})"
    line3 = f"[ACTION] Reply: frello answer {question_id} <choice>"
    return [line1, line2, line3]


def seed_intent(
    db: FrelloDB,
    goal: str,
    actor_id: str = "human",
    constraints: str = "",
    budget_tok: int = 50000,
    cur_ms: int | None = None,
) -> tuple[str, list[str]]:
    """Create a root intent from raw human text + check FTS5 for active similar intents."""
    validate_field_limits({"goal": goal, "constraints": constraints})
    t = cur_ms if cur_ms is not None else now_ms()

    # Check FTS5 for similar active intents (quote each token safely for FTS5)
    words = [w for w in re.findall(r"[a-zA-Zа-яА-Я0-9_]{3,}", goal)][:5]
    similar: list[str] = []
    if words:
        query = " OR ".join(f'"{w}"' for w in words)
        rows = db.conn.execute(
            """
            SELECT n.id FROM nodes_fts f
            JOIN nodes n ON n.id = f.id
            WHERE nodes_fts MATCH ? AND n.kind = 'intent' AND n.computed_state NOT IN ('sealed', 'abandoned', 'archived')
            LIMIT 3;
            """,
            (query,),
        ).fetchall()
        similar = [r[0] for r in rows]

    db.conn.execute("BEGIN IMMEDIATE;")
    try:
        seq_num = db.next_seq("node_seq")
        nid = f"i{seq_num}"
        db.create_node(nid, "intent", goal, constraints=constraints, budget_tok=budget_tok, ts=t)
        db.append_event(
            nid,
            actor_id,
            "human",
            "seed",
            {"args": {"kind": "intent", "goal": goal, "constraints": constraints, "budget_tok": budget_tok}},
            t,
        )
        db.conn.execute("COMMIT;")
        return nid, similar
    except Exception:
        if db.conn.in_transaction:
            db.conn.execute("ROLLBACK;")
        raise


def ask_human(
    db: FrelloDB,
    parent_task_id: str,
    question_text: str,
    category: str,
    options: str,
    actor_id: str = "planner",
    cur_ms: int | None = None,
) -> str:
    """Block a branch with E:human_choice and enqueue a 3-line pulse into transactional outbox."""
    if category not in VALID_ASK_CATEGORIES:
        raise FrelloError("ERR_ASK_NEEDS_CATEGORY", f"got category={category!r}")
    validate_field_limits({"goal": question_text, "constraints": options})
    t = cur_ms if cur_ms is not None else now_ms()

    db.conn.execute("BEGIN IMMEDIATE;")
    try:
        if not db.conn.execute("SELECT 1 FROM nodes WHERE id = ?;", (parent_task_id,)).fetchone():
            raise FrelloError("ERR_UNKNOWN_NODE", f"id={parent_task_id}")

        qnum = db.next_seq("node_seq")
        qid = f"q{qnum}"
        db.create_node(qid, "question", question_text, predicate='judge("human_answered")', constraints=options, tags=category, ts=t)
        db.add_edge(parent_task_id, qid, "depends_on", meta=f"human_choice:{category}", ts=t)
        db.append_event(
            qid,
            actor_id,
            "planner",
            "human_choice",
            {"args": {"parent_task_id": parent_task_id, "category": category, "options": options, "question_text": question_text}},
            t,
        )
        db.recompute_node(qid, cur_ms=t)
        db.recompute_node(parent_task_id, cur_ms=t)

        did = str(uuid.uuid4())
        pulse = format_pulse("root", 0, 1, 0, question_id=qid, question_text=question_text, options=options)
        payload = json.dumps(
            {
                "schema_ver": 1,
                "delivery_id": did,
                "event": "on_human_choice",
                "intent_id": parent_task_id,
                "pulse_lines": pulse,
                "dsl_summary": f"Q:{qid} cat={category} {question_text}",
                "dead_paths": [],
                "artifacts": [],
            },
            ensure_ascii=False,
        )
        db.conn.execute(
            """
            INSERT INTO outbox(delivery_id, hook_event, payload, status, attempts, next_retry_at, created_at)
            VALUES (?, 'on_human_choice', ?, 'pending', 0, ?, ?);
            """,
            (did, payload, t, t),
        )
        db.conn.execute("COMMIT;")
        return qid
    except Exception:
        if db.conn.in_transaction:
            db.conn.execute("ROLLBACK;")
        raise


def answer_human(
    db: FrelloDB,
    question_id: str,
    choice: str,
    actor_id: str = "human",
    cur_ms: int | None = None,
) -> list[str]:
    """Record human answer, seal question_id, and unblock dependent tasks."""
    t = cur_ms if cur_ms is not None else now_ms()
    db.conn.execute("BEGIN IMMEDIATE;")
    try:
        qrow = db.conn.execute("SELECT id, kind FROM nodes WHERE id = ?;", (question_id,)).fetchone()
        if qrow is None or qrow["kind"] != "question":
            raise FrelloError("ERR_UNKNOWN_NODE", f"question={question_id}")

        db.append_event(question_id, actor_id, "human", "submit", {"args": {"choice": choice}}, t)
        db.append_event(question_id, actor_id, "human", "verify", {"args": {"verdict": "pass", "reason": f"choice={choice}"}}, t)
        db.recompute_node(question_id, cur_ms=t)

        dependents = db.conn.execute(
            "SELECT src_id FROM edges WHERE dst_id = ? AND rel = 'depends_on';",
            (question_id,),
        ).fetchall()
        unblocked: list[str] = []
        for row in dependents:
            st = db.recompute_node(row[0], cur_ms=t)
            if st == "ready":
                unblocked.append(row[0])
        db.conn.execute("COMMIT;")
        return unblocked
    except Exception:
        if db.conn.in_transaction:
            db.conn.execute("ROLLBACK;")
        raise
