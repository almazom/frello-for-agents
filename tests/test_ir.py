"""Unit & fuzz tests for frello JSONL IR v1 and error registry."""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from frello.errors import ERROR_REGISTRY, FrelloError
from frello.ir import VALID_OPS, parse_ir_dict, parse_jsonl_lines


class TestIR(unittest.TestCase):
    def test_valid_all_ops(self) -> None:
        lines = []
        for op in sorted(VALID_OPS):
            args = {}
            if op == "grow":
                args = {"children": [{"id": "t1", "kind": "task", "goal": "do_x"}]}
            elif op == "link":
                args = {"rel": "depends_on", "dst_id": "t1"}
            elif op == "submit":
                args = {"evidence_shas": ["a" * 64], "summary": "ok"}
            elif op == "dead":
                args = {"approach": "x", "reason": "y", "evidence_sha": "b" * 64}
            lines.append(json.dumps({"schema_ver": 1, "op": op, "node_id": "e1.t1", "actor_id": "w1", "args": args}))

        cmds = parse_jsonl_lines(lines)
        self.assertEqual(len(cmds), len(VALID_OPS))
        for cmd in cmds:
            roundtrip = parse_ir_dict(json.loads(cmd.to_payload_json()))
            self.assertEqual(roundtrip, cmd)

    def test_skips_comments_and_blank_lines(self) -> None:
        lines = ["", "   # comment", json.dumps({"schema_ver": 1, "op": "seed", "node_id": "i1", "args": {"goal": "x"}})]
        cmds = parse_jsonl_lines(lines)
        self.assertEqual(len(cmds), 1)
        self.assertEqual(cmds[0].node_id, "i1")

    def test_invalid_inputs_return_compact_errors(self) -> None:
        bad_cases = [
            "{not json",
            json.dumps({"schema_ver": 2, "op": "seed", "node_id": "i1"}),
            json.dumps({"schema_ver": 1, "op": "unknown_op", "node_id": "i1"}),
            json.dumps({"schema_ver": 1, "op": "seed", "node_id": "BadUpper"}),
            json.dumps({"schema_ver": 1, "op": "seed", "node_id": "a" * 33}),
            json.dumps({"schema_ver": 1, "op": "seed", "node_id": "i1", "args": {"goal": "x" * 121}}),
            json.dumps({"schema_ver": 1, "op": "seed", "node_id": "i1", "args": {"goal": "bad\x00byte"}}),
            json.dumps({"schema_ver": 1, "op": "grow", "node_id": "i1", "args": {"children": []}}),
            json.dumps({"schema_ver": 1, "op": "link", "node_id": "i1", "args": {"rel": "contract_with", "dst_id": "i2"}}),
            json.dumps({"schema_ver": 1, "op": "submit", "node_id": "i1", "args": {"evidence_shas": ["short"]}}),
            json.dumps({"schema_ver": 1, "op": "seed", "node_id": "i1", "fence": -1}),
        ]
        for raw in bad_cases:
            with self.assertRaises(FrelloError) as ctx:
                parse_jsonl_lines([raw])
            err = ctx.exception
            self.assertIn(err.code, ERROR_REGISTRY)
            self.assertLessEqual(len(err.to_dsl().split()), 25)
            parsed_json = json.loads(err.to_json())
            self.assertFalse(parsed_json["ok"])


if __name__ == "__main__":
    unittest.main()
