"""Deep planning engine: PlanningPolicy, grow/link/supersede/dead/abandon, and IR batch executor."""

from __future__ import annotations

from dataclasses import dataclass

from .db import FrelloDB, now_ms
from .errors import FrelloError
from .ir import IRCommand
from .leases import claim_node, submit_node, verify_node, yield_node


@dataclass(frozen=True, slots=True)
class PlanningPolicy:
    max_depth: int = 3
    require_kill_test_on_epic: bool = True
    max_planner_budget_ratio: float = 0.20


def _node_depth(db: FrelloDB, node_id: str) -> int:
    depth = 1
    cur = node_id
    seen = {cur}
    while True:
        row = db.conn.execute(
            "SELECT dst_id FROM edges WHERE src_id = ? AND rel = 'parent' LIMIT 1;",
            (cur,),
        ).fetchone()
        if row is None:
            break
        nxt = row[0]
        if nxt in seen:
            break
        seen.add(nxt)
        depth += 1
        cur = nxt
    return depth


def record_dead_path(
    db: FrelloDB,
    node_id: str,
    approach: str,
    reason: str,
    evidence_sha: str = "",
    domain_tags: str = "",
    actor_id: str = "worker",
    cur_ms: int | None = None,
) -> None:
    t = cur_ms if cur_ms is not None else now_ms()
    tags = domain_tags
    if not tags:
        row = db.conn.execute("SELECT tags FROM nodes WHERE id = ?;", (node_id,)).fetchone()
        tags = row["tags"] if row else ""
    db.conn.execute(
        """
        INSERT OR IGNORE INTO dead_paths(node_id, domain_tags, approach, failure_reason, evidence_sha, created_at)
        VALUES (?, ?, ?, ?, ?, ?);
        """,
        (node_id, tags, approach, reason, evidence_sha, t),
    )
    db.conn.execute(
        "INSERT INTO dead_paths_fts(domain_tags, approach, failure_reason) VALUES (?, ?, ?);",
        (tags, approach, reason),
    )
    db.append_event(
        node_id,
        actor_id,
        "worker",
        "dead",
        {"args": {"approach": approach, "reason": reason, "evidence_sha": evidence_sha, "domain_tags": tags}},
        t,
    )
    import json as _json
    import uuid as _uuid
    did = str(_uuid.uuid4())
    payload = _json.dumps(
        {
            "schema_ver": 1,
            "delivery_id": did,
            "event": "on_dead_path",
            "intent_id": node_id,
            "pulse_lines": [f"[DEAD {node_id}] {approach} -> {reason}"],
            "dsl_summary": f"X:dead({approach} -> {reason})",
            "dead_paths": [{"node_id": node_id, "approach": approach, "reason": reason}],
            "artifacts": [],
        },
        ensure_ascii=False,
    )
    db.conn.execute(
        "INSERT INTO outbox(delivery_id, hook_event, payload, status, attempts, next_retry_at, created_at) VALUES (?, 'on_dead_path', ?, 'pending', 0, ?, ?);",
        (did, payload, t, t),
    )


def execute_ir_commands(
    db: FrelloDB,
    commands: list[IRCommand],
    policy: PlanningPolicy | None = None,
    cur_ms: int | None = None,
) -> list[dict[str, object]]:
    """Execute a batch of JSONL IR v1 commands atomically."""
    pol = policy or PlanningPolicy()
    t = cur_ms if cur_ms is not None else now_ms()
    results: list[dict[str, object]] = []

    db.conn.execute("BEGIN IMMEDIATE;")
    try:
        for cmd in commands:
            existing_seq = db._check_idempotency(cmd.actor_id, cmd.idempotency_key)
            if existing_seq is not None:
                results.append({"op": cmd.op, "node_id": cmd.node_id, "seq": existing_seq, "dedup": True})
                continue

            args = cmd.args
            if cmd.op == "seed":
                db.create_node(
                    cmd.node_id,
                    args.get("kind", "intent"),
                    args["goal"],
                    args.get("predicate", ""),
                    constraints=args.get("constraints", ""),
                    budget_tok=int(args.get("budget_tok", 50000)),
                    ts=t,
                )
                seq = db.append_event(
                    cmd.node_id, cmd.actor_id or "human", "human", "seed", {"args": args}, t, idempotency_key=cmd.idempotency_key
                )
                db.recompute_node(cmd.node_id, cur_ms=t)
                results.append({"op": "seed", "node_id": cmd.node_id, "seq": seq})

            elif cmd.op == "grow":
                parent_row = db.conn.execute("SELECT id, kind, budget_tok, tokens_used FROM nodes WHERE id = ?;", (cmd.node_id,)).fetchone()
                if parent_row is None:
                    raise FrelloError("ERR_UNKNOWN_NODE", f"id={cmd.node_id}")
                if parent_row["kind"] == "intent" and int(parent_row["budget_tok"] or 0) > 0:
                    max_plan_tok = int(int(parent_row["budget_tok"]) * pol.max_planner_budget_ratio)
                    if int(parent_row["tokens_used"] or 0) > max_plan_tok:
                        raise FrelloError("ERR_CAS_QUOTA_EXCEEDED", f"planner tokens_used>{max_plan_tok}")
                parent_depth = _node_depth(db, cmd.node_id)
                created_ids: list[str] = []
                for ch in args["children"]:
                    kind = ch.get("kind", "task")
                    if kind != "question" and parent_depth + 1 > pol.max_depth:
                        raise FrelloError("ERR_DSL_SYNTAX", f"max_depth={pol.max_depth} exceeded at {ch['id']}")
                    if kind == "epic" and pol.require_kill_test_on_epic and not ch.get("kill_test", "").strip():
                        raise FrelloError("ERR_MISSING_KILL_TEST", f"node={ch['id']}")
                    db.create_node(
                        ch["id"],
                        kind,
                        ch["goal"],
                        ch.get("predicate", ""),
                        ch.get("kill_test", ""),
                        ch.get("constraints", ""),
                        ch.get("tags", ""),
                        int(ch.get("budget_tok", 50000)),
                        ch.get("risk", "low"),
                        ch.get("required_caps", ""),
                        ts=t,
                    )
                    db.add_edge(ch["id"], cmd.node_id, "parent", ts=t)
                    db.recompute_node(ch["id"], cur_ms=t)
                    created_ids.append(ch["id"])
                seq = db.append_event(
                    cmd.node_id, cmd.actor_id or "planner", "planner", "grow", {"args": args}, t, idempotency_key=cmd.idempotency_key
                )
                db.recompute_node(cmd.node_id, cur_ms=t)
                results.append({"op": "grow", "node_id": cmd.node_id, "children": created_ids, "seq": seq})

            elif cmd.op == "link":
                db.add_edge(cmd.node_id, args["dst_id"], args["rel"], args.get("meta", ""), ts=t)
                seq = db.append_event(
                    cmd.node_id, cmd.actor_id or "planner", "planner", "link", {"args": args}, t, idempotency_key=cmd.idempotency_key
                )
                db.recompute_node(cmd.node_id, cur_ms=t)
                db.refresh_1hop_ancestors(cmd.node_id, cur_ms=t)
                results.append({"op": "link", "node_id": cmd.node_id, "seq": seq})

            elif cmd.op == "dead":
                record_dead_path(
                    db,
                    cmd.node_id,
                    args["approach"],
                    args["reason"],
                    args.get("evidence_sha", ""),
                    args.get("domain_tags", ""),
                    actor_id=cmd.actor_id or "worker",
                    cur_ms=t,
                )
                results.append({"op": "dead", "node_id": cmd.node_id})

            elif cmd.op == "supersede":
                new_id = args["new_id"]
                db.create_node(
                    new_id,
                    args.get("kind", "task"),
                    args["goal"],
                    args.get("predicate", ""),
                    tags=args.get("tags", ""),
                    ts=t,
                )
                db.add_edge(new_id, cmd.node_id, "supersedes", args.get("reason", ""), ts=t)
                seq = db.append_event(
                    cmd.node_id, cmd.actor_id or "planner", "planner", "supersede", {"args": args}, t, idempotency_key=cmd.idempotency_key
                )
                db.recompute_node(cmd.node_id, cur_ms=t)
                db.recompute_node(new_id, cur_ms=t)
                staled = db.stale_cascade(cmd.node_id, actor_id=cmd.actor_id or "system", cur_ms=t)
                results.append({"op": "supersede", "node_id": cmd.node_id, "new_id": new_id, "staled": staled, "seq": seq})

            elif cmd.op == "abandon":
                seq = db.append_event(
                    cmd.node_id, cmd.actor_id or "planner", "planner", "abandon", {"args": args}, t, idempotency_key=cmd.idempotency_key
                )
                st = db.recompute_node(cmd.node_id, cur_ms=t)
                results.append({"op": "abandon", "node_id": cmd.node_id, "state": st, "seq": seq})

            else:
                raise FrelloError("ERR_DSL_SYNTAX", f"op={cmd.op} requires dedicated CLI command")

        db.conn.execute("COMMIT;")
        return results
    except Exception:
        if db.conn.in_transaction:
            db.conn.execute("ROLLBACK;")
        raise
