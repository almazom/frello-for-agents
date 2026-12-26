"""Multi-scale benchmark suite: Frello vs Classic JSON / Human Tracker across 3 scales."""

from __future__ import annotations

import json
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from frello.capsule import estimate_tokens
from frello.cas import CASStore
from frello.db import FrelloDB
from frello.inbox import seed_intent
from frello.ir import parse_jsonl_lines
from frello.leases import claim_node, next_tasks, submit_node, verify_node
from frello.planner import execute_ir_commands


def bench_25_task_graph() -> dict[str, object]:
    """Compare polling + claiming + submitting + verifying 25 tasks across 5 epics."""
    # Classic REST JSON representation of 25 cards with strict DoD
    classic_cards = [
        {
            "id": f"card-e{(i // 5) + 1}-t{(i % 5) + 1}",
            "name": f"[TASK] Implement module {i}",
            "list": "Backlog",
            "labels": ["backend", "python"],
            "depends_on": [f"card-e{((i - 1) // 5) + 1}-t{((i - 1) % 5) + 1}"] if i > 0 else [],
            "desc": (
                "## Definition of Done\n"
                "1. Functional criteria: module passes unit tests\n"
                "2. Auto-check: python3 -m unittest -> exit 0\n"
                "3. Proof: git diff <= 120L + test log\n"
                "4. Independent verifier != worker\n"
            ),
            "comments": [{"author": "planner", "text": "Do not break existing CLI flags."}],
        }
        for i in range(25)
    ]
    # In a classic tracker, an agent polls the board (25 cards) before each of 25 claims + reads card
    classic_poll_tok = estimate_tokens(json.dumps(classic_cards, indent=2))
    classic_read_tok = sum(estimate_tokens(json.dumps(c, indent=2)) for c in classic_cards)
    classic_total_tok = classic_poll_tok * 5 + classic_read_tok  # 5 poll rounds + 25 card reads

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
                tid = f"e{e}.t{t}"
                children.append({
                    "id": tid,
                    "kind": "task",
                    "goal": f"impl_mod_{e}_{t}",
                    "predicate": 'cmd(["python3","-m","unittest"])==0; diff<120L',
                    "constraints": "stdlib_only",
                })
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
        elapsed_ms = (time.monotonic() - t0) * 1000.0
        db.close()

    return {
        "classic_tok": classic_total_tok,
        "frello_tok": frello_tok,
        "savings": round(classic_total_tok / max(1, frello_tok), 2),
        "frello_ms": round(elapsed_ms, 1),
    }


def main() -> None:
    res = bench_25_task_graph()
    print("25-task (5-epic) benchmark:", json.dumps(res))


if __name__ == "__main__":
    main()
