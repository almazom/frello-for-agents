"""Unit tests for CAPSULE v1 builder and token budget control."""

import sys
import unittest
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


class TestCapsule(unittest.TestCase):
    def test_standard_capsule_under_220_tokens(self) -> None:
        data = CapsuleData(
            node=CapsuleNode(
                id="e3.t7",
                kind="task",
                state="claimed",
                goal="oauth_refresh_idempotent",
                predicate='cmd(["pytest","auth/refresh_test.py"])==0; diff<120L',
                constraints="no_schema_change",
                budget_tok=40000,
                risk="low",
                parent_id="e3",
                dep_ids=("e1.t2",),
            ),
            lease=CapsuleLease(holder_id="w2", fencing_token=3, ttl_min=14),
            parent=("e3", "auth_resilience", "all_children_sealed"),
            deps=[CapsuleDepInfo("e1.t2", "sealed", "77ab2c10" * 8, "token_store uses sqlite wal")],
            dead_paths=[
                CapsuleDeadPath("in_mem_mutex", "deadlock_on_async", "4b2e1109" * 8),
                CapsuleDeadPath("retry_no_jitter", "rate_limit_429", "81c09d12" * 8),
            ],
        )
        out = CapsuleBuilder.build(data, max_tokens=250)
        toks = estimate_tokens(out)
        self.assertLessEqual(toks, 220)
        self.assertIn("=== CAPSULE v1 e3.t7", out)
        self.assertIn("X:dead(in_mem_mutex -> deadlock_on_async@sha:4b2e1109)", out)
        self.assertIn("L:w2#v3 +14m", out)

    def test_overflow_truncates_gracefully(self) -> None:
        data = CapsuleData(
            node=CapsuleNode(id="e1.t1", kind="task", state="ready", goal="test_truncation"),
            deps=[CapsuleDepInfo(f"d{i}", "sealed", "a" * 64, "some summary text") for i in range(10)],
            dead_paths=[CapsuleDeadPath(f"app{i}", "failed_reason", "b" * 64) for i in range(5)],
        )
        out = CapsuleBuilder.build(data, max_tokens=90)
        self.assertIn("G:test_truncation", out)
        self.assertIn("...truncated(+", out)


if __name__ == "__main__":
    unittest.main()
