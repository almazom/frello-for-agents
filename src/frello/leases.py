"""Atomic leases, fencing tokens, role-aware read-only pull queue, and verification."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .db import FrelloDB, now_ms
from .errors import FrelloError
from .ir import validate_field_limits, validate_sha256


@dataclass(frozen=True, slots=True)
class NextCandidate:
    id: str
    kind: str
    state: str
    priority_score: float
    goal: str

    def to_dsl(self) -> str:
        return f"N:{self.id} K:{self.kind} S:{self.state} PRIO:{self.priority_score:.1f} G:{self.goal}"


def next_tasks(
    db: FrelloDB,
    actor_id: str = "",
    role: str = "worker",
    caps: tuple[str, ...] = (),
    max_tok: int | None = None,
    limit: int = 3,
    cursor: int = 0,
    cur_ms: int | None = None,
) -> list[NextCandidate]:
    """Purely read-only pull-queue query (never takes a write lock)."""
    t = cur_ms if cur_ms is not None else now_ms()
    clamped_limit = max(1, min(limit, 20))
    cap_set = {c.strip() for c in caps if c.strip()}

    if role == "worker":
        rows = db.conn.execute(
            """
            SELECT n.id, n.kind, n.computed_state, n.priority_score, n.goal, n.required_caps, n.budget_tok
            FROM nodes n
            LEFT JOIN leases l ON l.node_id = n.id
            WHERE n.kind IN ('task', 'scout')
              AND (
                n.computed_state IN ('ready', 'stale')
                OR (n.computed_state = 'claimed' AND l.expires_at IS NOT NULL AND l.expires_at <= ?)
              )
            ORDER BY n.priority_score DESC, n.created_at ASC;
            """,
            (t,),
        ).fetchall()
    elif role == "verifier":
        rows = db.conn.execute(
            """
            SELECT n.id, n.kind, n.computed_state, n.priority_score, n.goal, n.required_caps, n.budget_tok
            FROM nodes n
            LEFT JOIN leases l ON l.node_id = n.id AND l.lease_kind = 'verify' AND l.expires_at > ?
            WHERE n.computed_state = 'verifying'
              AND l.node_id IS NULL
              AND COALESCE((
                SELECT actor_id FROM events e
                WHERE e.node_id = n.id AND e.op = 'submit'
                ORDER BY e.seq DESC LIMIT 1
              ), '') != ?
            ORDER BY n.priority_score DESC, n.created_at ASC;
            """,
            (t, actor_id),
        ).fetchall()
    elif role == "planner":
        rows = db.conn.execute(
            """
            SELECT n.id, n.kind, n.computed_state, n.priority_score, n.goal, n.required_caps, n.budget_tok
            FROM nodes n
            WHERE (n.computed_state = 'blocked' AND n.fail_count >= 3)
               OR (n.computed_state = 'forming' AND NOT EXISTS (
                    SELECT 1 FROM edges e
                    JOIN nodes d ON d.id = e.dst_id
                    WHERE e.src_id = n.id AND e.rel = 'depends_on' AND d.computed_state != 'sealed'
                  ))
            ORDER BY n.priority_score DESC, n.created_at ASC;
            """
        ).fetchall()
    else:
        raise FrelloError("ERR_DSL_SYNTAX", f"unknown role={role}")

    filtered: list[NextCandidate] = []
    for r in rows:
        if role == "worker" and cap_set:
            req = {c.strip() for c in (r["required_caps"] or "").split(",") if c.strip()}
            if req and not req.issubset(cap_set):
                continue
        if max_tok is not None and int(r["budget_tok"] or 0) > max_tok:
            continue
        filtered.append(
            NextCandidate(
                id=r["id"],
                kind=r["kind"],
                state=r["computed_state"],
                priority_score=float(r["priority_score"]),
                goal=r["goal"],
            )
        )

    return filtered[cursor : cursor + clamped_limit]


def claim_node(
    db: FrelloDB,
    node_id: str,
    actor_id: str,
    lease_kind: str = "work",
    ttl_sec: int = 900,
    reenter: bool = True,
    max_capsule_tokens: int = 250,
    cur_ms: int | None = None,
) -> tuple[int, str]:
    """Atomically claim a node, returning (fencing_token, capsule_text)."""
    t = cur_ms if cur_ms is not None else now_ms()
    ttl_ms = ttl_sec * 1000

    db.conn.execute("BEGIN IMMEDIATE;")
    try:
        node = db.conn.execute("SELECT * FROM nodes WHERE id = ?;", (node_id,)).fetchone()
        if node is None:
            raise FrelloError("ERR_UNKNOWN_NODE", f"id={node_id}")

        existing = db.conn.execute("SELECT * FROM leases WHERE node_id = ?;", (node_id,)).fetchone()
        if existing is not None:
            if int(existing["expires_at"]) > t:
                if reenter and existing["holder_id"] == actor_id and existing["lease_kind"] == lease_kind:
                    fence = int(existing["fencing_token"])
                    db.conn.execute("COMMIT;")
                    return fence, db.build_capsule(node_id, max_tokens=max_capsule_tokens, cur_ms=t)
                rem_sec = max(1, (int(existing["expires_at"]) - t) // 1000)
                raise FrelloError(
                    "ERR_ALREADY_CLAIMED",
                    f"holder={existing['holder_id']} ttl={rem_sec}s",
                )
            # Materialize expired lease before deleting
            db.append_event(
                node_id,
                existing["holder_id"],
                "system",
                "lease_expired",
                {"args": {"expired_fence": int(existing["fencing_token"])}},
                t,
            )
            db.conn.execute("DELETE FROM leases WHERE node_id = ?;", (node_id,))

        state = db.recompute_node(node_id, cur_ms=t)
        allowed = {"ready", "stale"} if lease_kind == "work" else {"verifying"}
        if state not in allowed:
            raise FrelloError("ERR_ALREADY_CLAIMED", f"node={node_id} state={state}")
        if lease_kind == "verify":
            sub_row = db.conn.execute(
                "SELECT actor_id FROM events WHERE node_id = ? AND op = 'submit' ORDER BY seq DESC LIMIT 1;",
                (node_id,),
            ).fetchone()
            if sub_row is not None and sub_row["actor_id"] == actor_id:
                raise FrelloError("ERR_SELF_VERIFY_FORBIDDEN", f"node={node_id} actor={actor_id}")

        fence = db.next_seq("fence")
        db.conn.execute(
            """
            INSERT INTO leases(node_id, holder_id, lease_kind, fencing_token, acquired_at, heartbeat_at, expires_at)
            VALUES (?, ?, ?, ?, ?, ?, ?);
            """,
            (node_id, actor_id, lease_kind, fence, t, t, t + ttl_ms),
        )
        role = "worker" if lease_kind == "work" else "verifier"
        db.append_event(
            node_id,
            actor_id,
            role,
            "claim",
            {"args": {"ttl_sec": ttl_sec, "lease_kind": lease_kind}},
            t,
            fencing_token=fence,
        )
        db.recompute_node(node_id, cur_ms=t)
        db.conn.execute("COMMIT;")
    except Exception:
        if db.conn.in_transaction:
            db.conn.execute("ROLLBACK;")
        raise

    return fence, db.build_capsule(node_id, max_tokens=max_capsule_tokens, cur_ms=t)


def heartbeat_node(
    db: FrelloDB,
    node_id: str,
    fencing_token: int,
    extend_sec: int = 600,
    actor_id: str | None = None,
    cur_ms: int | None = None,
) -> int:
    """Fast lease extension without touching events or recomputing state."""
    if extend_sec <= 0:
        raise FrelloError("ERR_DSL_SYNTAX", f"ttl must be > 0, got {extend_sec}")
    t = cur_ms if cur_ms is not None else now_ms()
    new_exp = t + extend_sec * 1000
    if actor_id:
        cur = db.conn.execute(
            """
            UPDATE leases SET heartbeat_at = ?, expires_at = ?
            WHERE node_id = ? AND fencing_token = ? AND holder_id = ? AND expires_at > ?;
            """,
            (t, new_exp, node_id, fencing_token, actor_id, t),
        )
    else:
        cur = db.conn.execute(
            """
            UPDATE leases SET heartbeat_at = ?, expires_at = ?
            WHERE node_id = ? AND fencing_token = ? AND expires_at > ?;
            """,
            (t, new_exp, node_id, fencing_token, t),
        )
    if cur.rowcount == 0:
        row = db.conn.execute("SELECT fencing_token, holder_id FROM leases WHERE node_id = ?;", (node_id,)).fetchone()
        cur_f = int(row["fencing_token"]) if row else 0
        raise FrelloError("ERR_STALE_FENCE", f"node={node_id} got=v{fencing_token} cur=v{cur_f}")
    return new_exp


def yield_node(
    db: FrelloDB,
    node_id: str,
    fencing_token: int,
    actor_id: str,
    reason: str = "",
    cur_ms: int | None = None,
) -> str:
    t = cur_ms if cur_ms is not None else now_ms()
    validate_field_limits({"reason": reason})
    db.conn.execute("BEGIN IMMEDIATE;")
    try:
        lease = db.conn.execute("SELECT * FROM leases WHERE node_id = ?;", (node_id,)).fetchone()
        if lease is None or int(lease["fencing_token"]) != fencing_token or lease["holder_id"] != actor_id:
            cur_f = int(lease["fencing_token"]) if lease else 0
            raise FrelloError("ERR_STALE_FENCE", f"node={node_id} got=v{fencing_token} cur=v{cur_f}")
        db.conn.execute("DELETE FROM leases WHERE node_id = ?;", (node_id,))
        db.append_event(node_id, actor_id, "worker", "yield", {"args": {"reason": reason}}, t, fencing_token=fencing_token)
        state = db.recompute_node(node_id, cur_ms=t)
        db.conn.execute("COMMIT;")
        return state
    except Exception:
        if db.conn.in_transaction:
            db.conn.execute("ROLLBACK;")
        raise


def submit_node(
    db: FrelloDB,
    node_id: str,
    fencing_token: int,
    actor_id: str,
    evidence_shas: list[str],
    summary: str,
    kind: str = "artifact",
    tokens_used: int = 0,
    idempotency_key: str | None = None,
    cur_ms: int | None = None,
) -> int:
    """Idempotent submit: replays recorded submit_seq if same (node_id, fencing_token, evidence_shas)."""
    t = cur_ms if cur_ms is not None else now_ms()
    validate_field_limits({"summary": summary})
    for sha in evidence_shas:
        validate_sha256(sha)

    db.conn.execute("BEGIN IMMEDIATE;")
    try:
        # Check idempotent replay by (node_id, fencing_token)
        prev = db.conn.execute(
            "SELECT seq, payload FROM events WHERE node_id = ? AND op = 'submit' AND fencing_token = ? ORDER BY seq DESC LIMIT 1;",
            (node_id, fencing_token),
        ).fetchone()
        if prev is not None:
            db.conn.execute("COMMIT;")
            return int(prev["seq"])

        lease = db.conn.execute("SELECT * FROM leases WHERE node_id = ? AND lease_kind = 'work';", (node_id,)).fetchone()
        if lease is None or int(lease["fencing_token"]) != fencing_token or int(lease["expires_at"]) <= t:
            cur_f = int(lease["fencing_token"]) if lease else 0
            raise FrelloError("ERR_STALE_FENCE", f"node={node_id} got=v{fencing_token} cur=v{cur_f}")

        db.conn.execute("DELETE FROM leases WHERE node_id = ? AND lease_kind = 'work';", (node_id,))
        if tokens_used > 0:
            db.conn.execute("UPDATE nodes SET tokens_used = tokens_used + ? WHERE id = ?;", (tokens_used, node_id))

        ihash = db.compute_inputs_hash(node_id)
        for sha in evidence_shas:
            db.conn.execute(
                """
                INSERT OR IGNORE INTO evidence(node_id, sha256, kind, summary, inputs_hash, created_by, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?);
                """,
                (node_id, sha, kind, summary, ihash, actor_id, t),
            )

        seq = db.append_event(
            node_id,
            actor_id,
            "worker",
            "submit",
            {"args": {"evidence_shas": evidence_shas, "summary": summary, "kind": kind, "inputs_hash": ihash}},
            t,
            fencing_token=fencing_token,
            idempotency_key=idempotency_key,
        )
        db.recompute_node(node_id, cur_ms=t)
        db.conn.execute("COMMIT;")
        return seq
    except Exception:
        if db.conn.in_transaction:
            db.conn.execute("ROLLBACK;")
        raise


def verify_node(
    db: FrelloDB,
    node_id: str,
    actor_id: str,
    verdict: str,
    reason: str = "",
    expected_submit_seq: int | None = None,
    actor_role: str = "verifier",
    cur_ms: int | None = None,
) -> str:
    if verdict not in ("pass", "fail"):
        raise FrelloError("ERR_DSL_SYNTAX", f"invalid verdict={verdict}")
    validate_field_limits({"reason": reason})
    t = cur_ms if cur_ms is not None else now_ms()

    db.conn.execute("BEGIN IMMEDIATE;")
    try:
        sub_row = db.conn.execute(
            "SELECT seq, actor_id FROM events WHERE node_id = ? AND op = 'submit' ORDER BY seq DESC LIMIT 1;",
            (node_id,),
        ).fetchone()
        if sub_row is None:
            raise FrelloError("ERR_DSL_SYNTAX", f"node={node_id} has no submit to verify")

        if expected_submit_seq is not None and int(sub_row["seq"]) != expected_submit_seq:
            raise FrelloError("ERR_STALE_FENCE", f"expected_submit_seq={expected_submit_seq} cur={sub_row['seq']}")

        if actor_role != "runner" and sub_row["actor_id"] == actor_id:
            raise FrelloError("ERR_SELF_VERIFY_FORBIDDEN", f"node={node_id} actor={actor_id}")

        vlease = db.conn.execute(
            "SELECT holder_id, expires_at FROM leases WHERE node_id = ? AND lease_kind = 'verify';",
            (node_id,),
        ).fetchone()
        if vlease is not None and int(vlease["expires_at"]) > t and vlease["holder_id"] != actor_id:
            raise FrelloError("ERR_ALREADY_CLAIMED", f"verify_holder={vlease['holder_id']}")

        db.conn.execute("DELETE FROM leases WHERE node_id = ? AND lease_kind = 'verify';", (node_id,))

        ihash = db.compute_inputs_hash(node_id)
        if verdict == "fail":
            db.conn.execute("UPDATE nodes SET fail_count = fail_count + 1 WHERE id = ?;", (node_id,))
            approach = f"submit_seq_{sub_row['seq']}"
            fail_reason = reason or "verify_fail"
            tags_row = db.conn.execute("SELECT tags FROM nodes WHERE id = ?;", (node_id,)).fetchone()
            tags_val = tags_row["tags"] if tags_row else ""
            db.conn.execute(
                """
                INSERT OR IGNORE INTO dead_paths(node_id, domain_tags, approach, failure_reason, evidence_sha, created_at)
                VALUES (?, ?, ?, ?, '', ?);
                """,
                (node_id, tags_val, approach, fail_reason, t),
            )
            db.conn.execute(
                "INSERT INTO dead_paths_fts(domain_tags, approach, failure_reason) VALUES (?, ?, ?);",
                (tags_val, approach, fail_reason),
            )
        else:
            db.conn.execute("UPDATE evidence SET inputs_hash = ? WHERE node_id = ?;", (ihash, node_id))

        db.append_event(
            node_id,
            actor_id,
            actor_role,
            "verify",
            {"args": {"verdict": verdict, "reason": reason, "inputs_hash": ihash}},
            t,
        )
        new_state = db.recompute_node(node_id, cur_ms=t)
        if verdict == "pass":
            dependents = db.conn.execute(
                "SELECT src_id FROM edges WHERE dst_id = ? AND rel = 'depends_on';",
                (node_id,),
            ).fetchall()
            for dep_row in dependents:
                db.recompute_node(dep_row[0], cur_ms=t)
            db.stale_cascade(node_id, actor_id=actor_id, cur_ms=t)
            # Propagate upward to parent epic/intent (auto-seal when all children sealed)
            cur_id = node_id
            for _ in range(5):
                prow = db.conn.execute(
                    "SELECT dst_id FROM edges WHERE src_id = ? AND rel = 'parent' LIMIT 1;",
                    (cur_id,),
                ).fetchone()
                if prow is None:
                    break
                pid = prow[0]
                p_state = db.recompute_node(pid, cur_ms=t)
                if p_state == "sealed":
                    pnode = db.conn.execute("SELECT kind, goal FROM nodes WHERE id = ?;", (pid,)).fetchone()
                    if pnode and pnode["kind"] == "intent":
                        import json as _json
                        import uuid as _uuid
                        did = str(_uuid.uuid4())
                        payload = _json.dumps(
                            {
                                "schema_ver": 1,
                                "delivery_id": did,
                                "event": "on_intent_sealed",
                                "intent_id": pid,
                                "pulse_lines": [f"[INTENT {pid}] Sealed: {pnode['goal']}"],
                                "dsl_summary": f"I:{pid} S:sealed G:{pnode['goal']}",
                                "dead_paths": [],
                                "artifacts": [],
                            },
                            ensure_ascii=False,
                        )
                        db.conn.execute(
                            "INSERT INTO outbox(delivery_id, hook_event, payload, status, attempts, next_retry_at, created_at) VALUES (?, 'on_intent_sealed', ?, 'pending', 0, ?, ?);",
                            (did, payload, t, t),
                        )
                cur_id = pid
        db.refresh_1hop_ancestors(node_id, cur_ms=t)
        db.conn.execute("COMMIT;")
        return new_state
    except Exception:
        if db.conn.in_transaction:
            db.conn.execute("ROLLBACK;")
        raise
