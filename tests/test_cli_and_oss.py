"""End-to-end CLI, 20-worker concurrency stress, hooks/outbox, and doctor tests."""

import concurrent.futures
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from frello.cli import main as cli_main
from frello.db import FrelloDB
from frello.hooks import distill_and_gc_intent
from frello.leases import claim_node


class TestCLIAndOSS(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.old_cwd = Path.cwd()
        os.chdir(self.root)

    def tearDown(self) -> None:
        os.chdir(self.old_cwd)
        self.tmp.cleanup()

    def test_full_cli_lifecycle_and_upward_discovery(self) -> None:
        self.assertEqual(cli_main(["init", "-q"]), 0)
        self.assertTrue((self.root / ".frello" / ".gitignore").exists())

        # Upward discovery from nested subdir
        sub = self.root / "packages" / "api"
        sub.mkdir(parents=True)
        os.chdir(sub)

        self.assertEqual(cli_main(["seed", "--actor", "almazom", "build offline sync"]), 0)

        db = FrelloDB(self.root / ".frello" / "state.db")
        try:
            db.create_node("t1", "task", "write_wal", 'judge("ok")', ts=1000)
            db.add_edge("t1", "i1", "parent", ts=1000)
            db.recompute_node("t1", 1000)
        finally:
            db.close()

        self.assertEqual(cli_main(["next", "--ids"]), 0)
        self.assertEqual(cli_main(["capsule", "t1"]), 0)
        self.assertEqual(cli_main(["status", "--json"]), 0)
        self.assertEqual(cli_main(["claim", "t1", "--actor", "w1", "-q"]), 0)

        proof = self.root / "proof.log"
        proof.write_text("all tests green")
        self.assertEqual(cli_main(["sub", "t1", "--fence", "1", "--actor", "w1", "--file", str(proof), "--summary", "green"]), 0)
        self.assertEqual(cli_main(["ver", "t1", "--actor", "v1", "--pass", "--reason", "verified"]), 0)

        # Parent i1 auto-sealed when t1 sealed!
        db_chk = FrelloDB(self.root / ".frello" / "state.db")
        try:
            self.assertEqual(db_chk.conn.execute("SELECT computed_state FROM nodes WHERE id='i1';").fetchone()[0], "sealed")
        finally:
            db_chk.close()

        # Backup, doctor & gc CLI
        bak = self.root / "backup.db"
        self.assertEqual(cli_main(["backup", str(bak), "-q"]), 0)
        self.assertTrue(bak.exists())
        self.assertEqual(cli_main(["--json", "doctor"]), 0)
        self.assertEqual(cli_main(["gc", "i1", "-q"]), 0)
        db2 = FrelloDB(self.root / ".frello" / "state.db")
        try:
            st = db2.conn.execute("SELECT computed_state FROM nodes WHERE id = 't1';").fetchone()[0]
            self.assertEqual(st, "archived")
        finally:
            db2.close()

    def test_seed_task_flag_and_fts5_hyphen_safety(self) -> None:
        self.assertEqual(cli_main(["init", "-q"]), 0)
        self.assertEqual(cli_main(["seed", "--task", "fix oauth-refresh bug"]), 0)
        self.assertEqual(cli_main(["next", "--ids"]), 0)
        self.assertEqual(cli_main(["seed", "fix oauth-refresh bug"]), 0)

    def test_supersede_abandon_exec_file_and_status_subtree(self) -> None:
        self.assertEqual(cli_main(["init", "-q"]), 0)
        plan_file = self.root / "plan.jsonl"
        plan_file.write_text(
            "\n".join([
                json.dumps({"schema_ver": 1, "op": "seed", "node_id": "i1", "args": {"goal": "root"}}),
                json.dumps({"schema_ver": 1, "op": "grow", "node_id": "i1", "args": {"children": [
                    {"id": "t1", "kind": "task", "goal": "old_task", "predicate": 'judge("ok")'},
                    {"id": "t2", "kind": "task", "goal": "abandoned_task", "predicate": 'judge("ok")'},
                ]}}),
            ]),
            encoding="utf-8",
        )
        self.assertEqual(cli_main(["exec", str(plan_file), "-q"]), 0)
        self.assertEqual(cli_main(["supersede", "t1", "--new-id", "t1_v2", "--goal", "new_task", "-q"]), 0)
        self.assertEqual(cli_main(["abandon", "t2", "--reason", "kill_test_hit", "-q"]), 0)
        self.assertEqual(cli_main(["status", "i1"]), 0)
        self.assertEqual(cli_main(["backup", str(self.root / "nested" / "dir" / "bak.db"), "-q"]), 0)
        self.assertTrue((self.root / "nested" / "dir" / "bak.db").exists())

    def test_20_parallel_workers_claim_race(self) -> None:
        self.assertEqual(cli_main(["init", "-q"]), 0)
        db = FrelloDB(self.root / ".frello" / "state.db")
        db.create_node("race1", "task", "hot_task", 'judge("ok")', ts=1000)
        db.recompute_node("race1", 1000)
        db.close()

        def try_claim(idx: int) -> bool:
            conn_db = FrelloDB(self.root / ".frello" / "state.db")
            try:
                claim_node(conn_db, "race1", f"worker-{idx}", reenter=False)
                return True
            except Exception:
                return False
            finally:
                conn_db.close()

        with concurrent.futures.ThreadPoolExecutor(max_workers=20) as pool:
            results = list(pool.map(try_claim, range(20)))
        self.assertEqual(sum(results), 1)


if __name__ == "__main__":
    unittest.main()
