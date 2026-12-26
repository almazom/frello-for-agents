"""Token savings benchmark: frello CAPSULE v1 vs classic Issue JSON."""

from __future__ import annotations

import json
import sys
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


def main() -> None:
    classic_issue = {
        "id": "epic-3-task-7",
        "parent": "epic-3",
        "title": "Make OAuth token refresh idempotent across concurrent workers",
        "status": "in_progress",
        "assignee": "worker-2",
        "depends_on": [{"id": "epic-1-task-2", "status": "done", "summary": "token_store uses sqlite wal"}],
        "acceptance_criteria": ["pytest auth/refresh_test.py passes", "diff is under 120 lines"],
        "constraints": ["Do not modify database schema"],
        "failed_attempts": [
            {"approach": "in_mem_mutex", "reason": "deadlock_on_async", "artifact": "4b2e1109"},
            {"approach": "retry_no_jitter", "reason": "rate_limit_429", "artifact": "81c09d12"},
        ],
    }
    classic_str = json.dumps(classic_issue, indent=2)
    classic_tok = estimate_tokens(classic_str)

    capsule = CapsuleBuilder.build(
        CapsuleData(
            node=CapsuleNode(
                id="e3.t7",
                kind="task",
                state="claimed",
                goal="oauth_refresh_idempotent",
                predicate='cmd(["pytest","auth/refresh_test.py"])==0; diff<120L',
                constraints="no_schema_change",
                parent_id="e3",
                dep_ids=("e1.t2",),
            ),
            lease=CapsuleLease("w2", 3, 14),
            parent=("e3", "auth_resilience", "all_children_sealed"),
            deps=[CapsuleDepInfo("e1.t2", "sealed", "77ab2c10" * 8, "token_store uses sqlite wal")],
            dead_paths=[
                CapsuleDeadPath("in_mem_mutex", "deadlock_on_async", "4b2e1109" * 8),
                CapsuleDeadPath("retry_no_jitter", "rate_limit_429", "81c09d12" * 8),
            ],
        ),
        max_tokens=250,
    )
    frello_tok = estimate_tokens(capsule)
    ratio = classic_tok / max(1, frello_tok)
    print(f"Classic JSON: {classic_tok} est tokens | frello CAPSULE v1: {frello_tok} est tokens | Ratio: {ratio:.2f}x smaller")


if __name__ == "__main__":
    main()
