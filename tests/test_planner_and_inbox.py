"""Tests for Epic 04 (deep planner, kill_test, dead_paths, supersede) & Epic 05 (seed, ask, pulse)."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from frello.db import FrelloDB
from frello.errors import FrelloError
from frello.inbox import answer_human, ask_human, format_pulse, seed_intent
from frello.ir import parse_jsonl_lines
from frello.planner import execute_ir_commands


class TestPlannerAndInbox(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db = FrelloDB(Path(self.tmp.name) / "state.db")
        self.db.init_schema()

    def tearDown(self) -> None:
        self.db.close()
        self.tmp.cleanup()

    def test_seed_dedup_and_5_epic_grow(self) -> None:
        nid, sim = seed_intent(self.db, "offline sync queue without data loss", cur_ms=1000)
        self.assertEqual(nid, "i1")
        self.assertEqual(sim, [])

        # Second similar seed detects active intent i1 via FTS5
        nid2, sim2 = seed_intent(self.db, "offline sync queue bug", cur_ms=1100)
        self.assertIn("i1", sim2)

        # Epic without kill_test is rejected
        bad_epic = parse_jsonl_lines([
            json.dumps({"schema_ver": 1, "op": "grow", "node_id": "i1", "args": {"children": [{"id": "e1", "kind": "epic", "goal": "no_kill"}]}})
        ])
        with self.assertRaises(FrelloError) as ctx:
            execute_ir_commands(self.db, bad_epic, cur_ms=1200)
        self.assertEqual(ctx.exception.code, "ERR_MISSING_KILL_TEST")

        # Valid 5-epic grow + contract artifact task
        cmds = parse_jsonl_lines([
            json.dumps({
                "schema_ver": 1,
                "op": "grow",
                "node_id": "i1",
                "actor_id": "planner",
                "args": {
                    "children": [
                        {"id": f"e{k}", "kind": "epic", "goal": f"epic_{k}", "kill_test": "abort_if_slow"}
                        for k in range(1, 6)
                    ] + [{"id": "c1", "kind": "task", "tags": "contract", "goal": "wal_schema", "predicate": 'exists("wal.json")'}]
                },
            }),
            json.dumps({"schema_ver": 1, "op": "link", "node_id": "e2", "actor_id": "planner", "args": {"rel": "depends_on", "dst_id": "c1"}}),
        ])
        res = execute_ir_commands(self.db, cmds, cur_ms=1300)
        self.assertEqual(len(res), 2)
        self.assertEqual(self.db.recompute_node("e2", 1300), "blocked")

    def test_ask_category_guard_and_answer_unblocks(self) -> None:
        self.db.create_node("i1", "intent", "clean_files", ts=1000)
        self.db.create_node("t1", "task", "delete_old_drafts", 'judge("ok")', ts=1000)
        self.db.recompute_node("t1", 1000)

        with self.assertRaises(FrelloError) as ctx:
            ask_human(self.db, "t1", "which db?", "technical", "A:sqlite,B:pg", cur_ms=1100)
        self.assertEqual(ctx.exception.code, "ERR_ASK_NEEDS_CATEGORY")

        qid = ask_human(self.db, "t1", "delete drafts >30d?", "irreversible", "A:delete,B:archive", cur_ms=1200)
        self.assertEqual(self.db.recompute_node("t1", 1200), "blocked")

        # Outbox has 1 pending pulse
        ob = self.db.conn.execute("SELECT hook_event, status FROM outbox;").fetchone()
        self.assertEqual(ob["hook_event"], "on_human_choice")
        self.assertEqual(ob["status"], "pending")

        unblocked = answer_human(self.db, qid, "B", cur_ms=1300)
        self.assertEqual(unblocked, ["t1"])

        pulse = format_pulse("i1", 4, 5, 180000, qid, "delete drafts?", "A/B")
        self.assertLessEqual(len(pulse), 3)


if __name__ == "__main__":
    unittest.main()
