"""Tests for CAS, atomic leases, fencing tokens, idempotent submit, and verifier."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from frello.cas import CASStore
from frello.db import FrelloDB
from frello.errors import FrelloError
from frello.leases import (
    claim_node,
    heartbeat_node,
    next_tasks,
    submit_node,
    verify_node,
    yield_node,
)
from frello.verifier import AutoVerifier


class TestLeasesAndCAS(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.db = FrelloDB(self.root / ".frello" / "state.db")
        self.db.init_schema()
        self.cas = CASStore(self.root / ".frello" / "cas", self.root, max_artifact_bytes=1024, max_total_bytes=4096)
        self.db.create_node("t1", "task", "fix_bug", 'exists("ok.txt")', ts=1000)
        self.db.recompute_node("t1", 1000)

    def tearDown(self) -> None:
        self.db.close()
        self.tmp.cleanup()

    def test_claim_conflict_reenter_and_stale_fence(self) -> None:
        f1, cap = claim_node(self.db, "t1", "w1", ttl_sec=60, cur_ms=2000)
        self.assertEqual(f1, 1)
        self.assertIn("CAPSULE v1 t1", cap)

        # Same actor re-enters idempotently
        f1_again, _ = claim_node(self.db, "t1", "w1", ttl_sec=60, cur_ms=3000)
        self.assertEqual(f1_again, 1)

        # Different actor blocked while lease live
        with self.assertRaises(FrelloError) as ctx:
            claim_node(self.db, "t1", "w2", ttl_sec=60, cur_ms=4000)
        self.assertEqual(ctx.exception.code, "ERR_ALREADY_CLAIMED")

        # Heartbeat extends TTL
        new_exp = heartbeat_node(self.db, "t1", f1, extend_sec=120, cur_ms=5000)
        self.assertEqual(new_exp, 5000 + 120_000)

        # After TTL expires, w2 claims with new fence=2; zombie w1 gets ERR_STALE_FENCE
        f2, _ = claim_node(self.db, "t1", "w2", ttl_sec=60, cur_ms=new_exp + 1)
        self.assertEqual(f2, 2)
        sha = self.cas.put_bytes(self.db, b"proof log")
        with self.assertRaises(FrelloError) as ctx2:
            submit_node(self.db, "t1", f1, "w1", [sha], "zombie submit", cur_ms=new_exp + 2)
        self.assertEqual(ctx2.exception.code, "ERR_STALE_FENCE")

    def test_self_verify_forbidden_and_idempotent_submit(self) -> None:
        f1, _ = claim_node(self.db, "t1", "w1", cur_ms=2000)
        sha = self.cas.put_bytes(self.db, b"diff content")
        seq1 = submit_node(self.db, "t1", f1, "w1", [sha], "done", cur_ms=3000)
        # Idempotent retry of submit with same fence returns same seq
        seq2 = submit_node(self.db, "t1", f1, "w1", [sha], "done", cur_ms=3100)
        self.assertEqual(seq1, seq2)

        # w1 cannot verify own work
        with self.assertRaises(FrelloError) as ctx:
            verify_node(self.db, "t1", "w1", "pass", cur_ms=3200)
        self.assertEqual(ctx.exception.code, "ERR_SELF_VERIFY_FORBIDDEN")

        # Verifier role pulls t1 via next_tasks
        vq = next_tasks(self.db, actor_id="v1", role="verifier", cur_ms=3200)
        self.assertEqual([c.id for c in vq], ["t1"])

        # Independent verifier passes t1
        st = verify_node(self.db, "t1", "v1", "pass", expected_submit_seq=seq1, cur_ms=3300)
        self.assertEqual(st, "sealed")

    def test_verify_pass_unblocks_dependent_task(self) -> None:
        self.db.create_node("t2", "task", "downstream", 'judge("ok")', ts=1000)
        self.db.add_edge("t2", "t1", "depends_on", ts=1000)
        self.assertEqual(self.db.recompute_node("t2", 1000), "blocked")

        f1, _ = claim_node(self.db, "t1", "w1", cur_ms=2000)
        sha = self.cas.put_bytes(self.db, b"ok")
        seq1 = submit_node(self.db, "t1", f1, "w1", [sha], "done", cur_ms=2100)
        verify_node(self.db, "t1", "v1", "pass", expected_submit_seq=seq1, cur_ms=2200)

        # t2 must now be automatically unblocked -> ready!
        ready_ids = [c.id for c in next_tasks(self.db, cur_ms=2200)]
        self.assertIn("t2", ready_ids)

    def test_hb_yield_actor_guard_and_verify_self_claim_blocked(self) -> None:
        f1, _ = claim_node(self.db, "t1", "w1", cur_ms=2000)
        with self.assertRaises(FrelloError) as ctx_hb:
            heartbeat_node(self.db, "t1", f1, actor_id="w2", cur_ms=2100)
        self.assertEqual(ctx_hb.exception.code, "ERR_STALE_FENCE")

        with self.assertRaises(FrelloError) as ctx_y:
            yield_node(self.db, "t1", f1, actor_id="w2", cur_ms=2100)
        self.assertEqual(ctx_y.exception.code, "ERR_STALE_FENCE")

        sha = self.cas.put_bytes(self.db, b"proof")
        submit_node(self.db, "t1", f1, "w1", [sha], "done", cur_ms=2200)
        with self.assertRaises(FrelloError) as ctx_vc:
            claim_node(self.db, "t1", "w1", lease_kind="verify", cur_ms=2300)
        self.assertEqual(ctx_vc.exception.code, "ERR_SELF_VERIFY_FORBIDDEN")

    def test_cas_repo_jail_and_quota(self) -> None:
        with self.assertRaises(FrelloError) as ctx:
            self.cas.put_file(self.db, Path("/etc/hosts"))
        self.assertEqual(ctx.exception.code, "ERR_PATH_OUTSIDE_REPO")

        with self.assertRaises(FrelloError) as ctx2:
            self.cas.put_bytes(self.db, b"x" * 2048)
        self.assertEqual(ctx2.exception.code, "ERR_CAS_QUOTA_EXCEEDED")

    def test_autoverifier_exists_and_yield(self) -> None:
        (self.root / "ok.txt").write_text("hi")
        f1, _ = claim_node(self.db, "t1", "w1", cur_ms=2000)
        self.assertEqual(yield_node(self.db, "t1", f1, "w1", "reassigned", cur_ms=2100), "ready")
        f2, _ = claim_node(self.db, "t1", "w1", cur_ms=2200)
        sha = self.cas.put_bytes(self.db, b"ok")
        submit_node(self.db, "t1", f2, "w1", [sha], "ready for check", cur_ms=2300)

        av = AutoVerifier(self.root)
        st = av.run_and_verify(self.db, self.cas, "t1")
        self.assertEqual(st, "sealed")


if __name__ == "__main__":
    unittest.main()
