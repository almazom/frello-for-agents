"""Tests for SQLite WAL, Cycle Guard, transitive stale cascade, and deterministic event replay."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from frello.db import FrelloDB
from frello.errors import FrelloError


class TestDB(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db = FrelloDB(Path(self.tmp.name) / "state.db")
        self.db.init_schema()

    def tearDown(self) -> None:
        self.db.close()
        self.tmp.cleanup()

    def test_cycle_guard_rejects_cycles(self) -> None:
        self.db.create_node("a", "task", "goal_a", "all_children_sealed", ts=1000)
        self.db.create_node("b", "task", "goal_b", "all_children_sealed", ts=1000)
        self.db.create_node("c", "task", "goal_c", "all_children_sealed", ts=1000)
        self.db.add_edge("a", "b", "depends_on", ts=1000)
        self.db.add_edge("b", "c", "depends_on", ts=1000)
        with self.assertRaises(FrelloError) as ctx:
            self.db.add_edge("c", "a", "depends_on", ts=1000)
        self.assertEqual(ctx.exception.code, "ERR_CYCLE_DETECTED")

    def test_transitive_stale_cascade_diamond_dag(self) -> None:
        # Diamond: top (d) depends on b and c; both b and c depend on a
        for nid in ("a", "b", "c", "d"):
            self.db.create_node(nid, "task", f"goal_{nid}", 'judge("ok")', ts=1000)
        self.db.add_edge("b", "a", "depends_on", ts=1000)
        self.db.add_edge("c", "a", "depends_on", ts=1000)
        self.db.add_edge("d", "b", "depends_on", ts=1000)
        self.db.add_edge("d", "c", "depends_on", ts=1000)

        # Seal a -> b & c -> d in order
        sha = "a" * 64
        self.db.conn.execute(
            "INSERT INTO cas_blobs(sha256, uri, size_bytes, created_at) VALUES (?, ?, 10, 1000);",
            (sha, ".frello/cas/aa/aa"),
        )
        for nid in ("a", "b", "c", "d"):
            ihash = self.db.compute_inputs_hash(nid)
            self.db.append_event(nid, "w1", "worker", "submit", {"args": {"evidence_shas": [sha], "summary": "ok"}}, 1100)
            self.db.conn.execute(
                "INSERT INTO evidence(node_id, sha256, kind, summary, inputs_hash, created_by, created_at) VALUES (?, ?, 'artifact', 'ok', ?, 'w1', 1100);",
                (nid, sha, ihash),
            )
            self.db.append_event(nid, "v1", "verifier", "verify", {"args": {"verdict": "pass", "inputs_hash": ihash}}, 1200)
            self.assertEqual(self.db.recompute_node(nid, 1200), "sealed")

        # Now `a` is re-claimed -> becomes claimed, cascade should mark b, c, d stale!
        self.db.append_event("a", "w2", "worker", "claim", {"args": {"ttl_sec": 900}}, 1300, fencing_token=1)
        self.db.conn.execute(
            "INSERT INTO leases(node_id, holder_id, lease_kind, fencing_token, acquired_at, heartbeat_at, expires_at) VALUES ('a', 'w2', 'work', 1, 1300, 1300, 901300);"
        )
        self.assertEqual(self.db.recompute_node("a", 1300), "claimed")
        staled = self.db.stale_cascade("a", cur_ms=1300)
        self.assertEqual(set(staled), {"b", "c", "d"})

    def test_rebuild_projections_deterministic(self) -> None:
        self.db.create_node("i1", "intent", "root_goal", ts=1000)
        self.db.append_event("i1", "human", "human", "seed", {"args": {"kind": "intent", "goal": "root_goal"}}, 1000)
        self.db.create_node("t1", "task", "sub_task", 'judge("ok")', ts=1100)
        self.db.add_edge("t1", "i1", "parent", ts=1100)
        self.db.append_event(
            "i1",
            "planner",
            "planner",
            "grow",
            {"args": {"children": [{"id": "t1", "kind": "task", "goal": "sub_task", "predicate": 'judge("ok")'}]}},
            1100,
        )
        self.db.recompute_node("i1", 1100)
        self.db.recompute_node("t1", 1100)

        rebuilt = self.db.rebuild_projections(as_of_ts=1200)
        self.assertEqual(rebuilt["i1"], "ready")
        self.assertEqual(rebuilt["t1"], "ready")


if __name__ == "__main__":
    unittest.main()
