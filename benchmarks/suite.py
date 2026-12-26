"""Reproducible benchmark suite: frello vs Official Trello/GitHub REST JSON payloads (zero external keys)."""

from __future__ import annotations

import json
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from frello.capsule import (
    CapsuleBuilder,
    CapsuleData,
    CapsuleDeadPath,
    CapsuleDepInfo,
    CapsuleLease,
    CapsuleNode,
    estimate_tokens,
)
from frello.cas import CASStore
from frello.db import FrelloDB
from frello.inbox import seed_intent
from frello.ir import parse_jsonl_lines
from frello.leases import claim_node, next_tasks, submit_node, verify_node
from frello.planner import execute_ir_commands


def official_trello_card_json(idx: int) -> dict[str, object]:
    """Minimal subset of official Trello REST API v1 GET /1/boards/{id}/cards response."""
    return {
        "id": f"676c00000000000000000{idx:03d}",
        "name": f"[TASK] Implement module {idx}",
        "desc": (
            "## Definition of Done\n"
            "1. Functional criteria: module passes unit tests\n"
            "2. Auto-check: python3 -m unittest -> exit 0\n"
            "3. Proof: git diff <= 120L + test log\n"
            "4. Independent verifier != worker\n"
        ),
        "closed": False,
        "idBoard": "676b00000000000000000001",
        "idList": "676b00000000000000000002",
        "idMembers": ["676a00000000000000000009"],
        "labels": [{"id": "lbl1", "name": "backend", "color": "blue"}],
        "pos": 16384 * (idx + 1),
        "shortLink": f"abCD{idx:04d}",
        "url": f"https://trello.com/c/abCD{idx:04d}/task-{idx}",
        "dateLastActivity": "2026-12-26T08:00:00.000Z",
        "badges": {"comments": 1, "attachments": 0, "checkItems": 4, "checkItemsChecked": 0},
    }


def bench_3_task_pilot() -> dict[str, object]:
    cards = [official_trello_card_json(i) for i in range(3)]
    # 1 board list-cards read + 3 card reads
    trello_tok = estimate_tokens(json.dumps(cards)) + sum(estimate_tokens(json.dumps(c)) for c in cards)

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        db = FrelloDB(root / ".frello" / "state.db")
        db.init_schema()
        cas = CASStore(root / ".frello" / "cas", root)
        seed_intent(db, "add frello status command")
        execute_ir_commands(db, parse_jsonl_lines([
            json.dumps({
                "schema_ver": 1, "op": "grow", "node_id": "i1", "actor_id": "planner",
                "args": {"children": [
                    {"id": "s1", "kind": "scout", "goal": "audit_cli_for_status", "predicate": 'exists("src/frello/cli.py")'},
                    {"id": "t1", "kind": "task", "goal": "impl_frello_status_cmd", "predicate": 'cmd(["python3","-m","unittest"])==0; diff<100L'},
                    {"id": "t2", "kind": "task", "goal": "add_tests_frello_status", "predicate": 'cmd(["python3","-m","unittest"])==0'},
                ]},
            }),
        ]))
        sha = cas.put_bytes(db, b"Ran 21 tests - OK")
        t0 = time.monotonic()
        frello_tok = 0
        for nid in ("s1", "t1", "t2"):
            cands = next_tasks(db, role="worker", limit=3)
            frello_tok += estimate_tokens("\n".join(c.id for c in cands))
            fence, cap = claim_node(db, nid, "w1")
            frello_tok += estimate_tokens(cap)
            submit_node(db, nid, fence, "w1", [sha], "ok")
            verify_node(db, nid, "v1", "pass")
        ms = (time.monotonic() - t0) * 1000.0
        db.close()

    return {"trello_rest_tok": trello_tok, "frello_tok": frello_tok, "savings": round(trello_tok / max(1, frello_tok), 2), "frello_ms": round(ms, 2)}


def bench_25_task_graph() -> dict[str, object]:
    cards = [official_trello_card_json(i) for i in range(25)]
    trello_poll_tok = estimate_tokens(json.dumps(cards))
    trello_read_tok = sum(estimate_tokens(json.dumps(c)) for c in cards)
    trello_total_tok = trello_poll_tok * 5 + trello_read_tok

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        db = FrelloDB(root / ".frello" / "state.db")
        db.init_schema()
        cas = CASStore(root / ".frello" / "cas", root)
        seed_intent(db, "build 5-epic distributed feature")
        children = []
        for e in range(1, 6):
            children.append({"id": f"e{e}", "kind": "epic", "goal": f"epic_{e}_core", "kill_test": "abort_if_blocked"})
            for t in range(1, 6):
                children.append({"id": f"e{e}.t{t}", "kind": "task", "goal": f"impl_mod_{e}_{t}", "predicate": 'cmd(["python3","-m","unittest"])==0; diff<120L'})
        execute_ir_commands(db, parse_jsonl_lines([
            json.dumps({"schema_ver": 1, "op": "grow", "node_id": "i1", "actor_id": "planner", "args": {"children": children}})
        ]))
        sha = cas.put_bytes(db, b"unittest ok")
        t0 = time.monotonic()
        frello_tok = 0
        for e in range(1, 6):
            cands = next_tasks(db, role="worker", limit=5)
            frello_tok += estimate_tokens("\n".join(c.id for c in cands))
            for t in range(1, 6):
                tid = f"e{e}.t{t}"
                fence, cap = claim_node(db, tid, "w1")
                frello_tok += estimate_tokens(cap)
                submit_node(db, tid, fence, "w1", [sha], "ok")
                verify_node(db, tid, "v1", "pass")
        ms = (time.monotonic() - t0) * 1000.0
        db.close()

    return {"trello_rest_tok": trello_total_tok, "frello_tok": frello_tok, "savings": round(trello_total_tok / max(1, frello_tok), 2), "frello_ms": round(ms, 2)}


def bench_single_capsule() -> dict[str, object]:
    classic_tok = estimate_tokens(json.dumps(official_trello_card_json(7), indent=2))
    cap = CapsuleBuilder.build(
        CapsuleData(
            node=CapsuleNode(
                id="e3.t7", kind="task", state="claimed", goal="oauth_refresh_idempotent",
                predicate='cmd(["pytest","auth/refresh_test.py"])==0; diff<120L',
                constraints="no_schema_change", parent_id="e3", dep_ids=("e1.t2",),
            ),
            lease=CapsuleLease("w2", 3, 14),
            parent=("e3", "auth_resilience", "all_children_sealed"),
            deps=[CapsuleDepInfo("e1.t2", "sealed", "77ab2c10" * 8, "token_store uses sqlite wal")],
            dead_paths=[CapsuleDeadPath("in_mem_mutex", "deadlock_on_async", "4b2e1109" * 8)],
        ),
        max_tokens=250,
    )
    frello_tok = estimate_tokens(cap)
    return {"trello_rest_tok": classic_tok, "frello_tok": frello_tok, "savings": round(classic_tok / max(1, frello_tok), 2)}


def main() -> None:
    print("1. 3-Task Pilot:", json.dumps(bench_3_task_pilot()))
    print("2. 25-Task Graph:", json.dumps(bench_25_task_graph()))
    print("3. Single Read:", json.dumps(bench_single_capsule()))


if __name__ == "__main__":
    main()
