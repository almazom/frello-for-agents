"""Unit tests for flat done_when (P:) predicate parser."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from frello.errors import FrelloError
from frello.predicates import parse_predicates, serialize_predicates


class TestPredicates(unittest.TestCase):
    def test_round_trip_flat_predicates(self) -> None:
        expr = 'cmd(["pytest","tests/test_ir.py"])==0; exists("src/frello/ir.py"); diff<120L; all_children_sealed; judge("clean API")'
        checks = parse_predicates(expr)
        self.assertEqual(len(checks), 5)
        reserialized = serialize_predicates(checks)
        self.assertEqual(parse_predicates(reserialized), checks)

    def test_semicolon_inside_quotes(self) -> None:
        expr = 'judge("check a; check b"); diff<50L'
        checks = parse_predicates(expr)
        self.assertEqual(len(checks), 2)
        self.assertEqual(checks[0].rubric, "check a; check b")

    def test_rejects_shell_injection_and_path_traversal(self) -> None:
        for bad in [
            'cmd(["sh;-c","rm"])==0',
            'exists("/etc/passwd")',
            'exists("../secret")',
            "diff<0L",
            "unknown_pred(1)",
            'judge("unterminated)',
        ]:
            with self.assertRaises(FrelloError):
                parse_predicates(bad)


if __name__ == "__main__":
    unittest.main()
