"""Flat done_when (P:) predicate parser and serializer (no nested boolean AST in v0.1)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from .errors import FrelloError

SHELL_META_RE = re.compile(r"[&|;$`><]")
CMD_RE = re.compile(r'^cmd\((\[.*\])\)==(-?\d+)$')
EXISTS_RE = re.compile(r'^exists\("([^"]+)"\)$')
DIFF_RE = re.compile(r'^diff<(\d+)L$')
JUDGE_RE = re.compile(r'^judge\("([^"]+)"\)$')


@dataclass(frozen=True, slots=True)
class PredicateCheck:
    kind: str  # cmd | exists | diff | all_children_sealed | judge
    argv: tuple[str, ...] = ()
    expected_rc: int = 0
    path: str = ""
    max_lines: int = 0
    rubric: str = ""

    def to_dsl(self) -> str:
        if self.kind == "cmd":
            return f"cmd({json.dumps(list(self.argv), separators=(',', ':'))})=={self.expected_rc}"
        if self.kind == "exists":
            return f'exists("{self.path}")'
        if self.kind == "diff":
            return f"diff<{self.max_lines}L"
        if self.kind == "all_children_sealed":
            return "all_children_sealed"
        if self.kind == "judge":
            return f'judge("{self.rubric}")'
        raise ValueError(f"unknown predicate kind: {self.kind}")


def _split_semicolon_respecting_quotes(expr: str) -> list[str]:
    parts: list[str] = []
    buf: list[str] = []
    in_quotes = False
    escaped = False
    for ch in expr:
        if escaped:
            buf.append(ch)
            escaped = False
            continue
        if ch == "\\" and in_quotes:
            buf.append(ch)
            escaped = True
            continue
        if ch == '"':
            in_quotes = not in_quotes
            buf.append(ch)
            continue
        if ch == ";" and not in_quotes:
            token = "".join(buf).strip()
            if token:
                parts.append(token)
            buf.clear()
            continue
        buf.append(ch)
    if in_quotes:
        raise FrelloError("ERR_DSL_SYNTAX", "unterminated quote in predicate")
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


def parse_predicates(expr: str) -> list[PredicateCheck]:
    """Parse a flat semicolon-separated list of done_when checks (implicit AND)."""
    expr = expr.strip()
    if not expr:
        return []
    if len(expr) > 240:
        raise FrelloError("ERR_GOAL_TOO_LONG", f"predicate len={len(expr)} max=240")

    checks: list[PredicateCheck] = []
    for part in _split_semicolon_respecting_quotes(expr):
        if part == "all_children_sealed":
            checks.append(PredicateCheck(kind="all_children_sealed"))
            continue

        m = CMD_RE.match(part)
        if m:
            try:
                argv = json.loads(m.group(1))
            except json.JSONDecodeError as exc:
                raise FrelloError("ERR_DSL_SYNTAX", f"invalid cmd argv: {exc.msg}") from exc
            if not isinstance(argv, list) or not argv or not all(isinstance(a, str) and a for a in argv):
                raise FrelloError("ERR_DSL_SYNTAX", "cmd argv must be non-empty list[str]")
            if SHELL_META_RE.search(argv[0]):
                raise FrelloError("ERR_DSL_SYNTAX", f"disallowed shell chars in cmd binary={argv[0]!r}")
            checks.append(PredicateCheck(kind="cmd", argv=tuple(argv), expected_rc=int(m.group(2))))
            continue

        m = EXISTS_RE.match(part)
        if m:
            p = m.group(1)
            if p.startswith("/") or ".." in p.split("/"):
                raise FrelloError("ERR_PATH_OUTSIDE_REPO", f"invalid exists path={p!r}")
            checks.append(PredicateCheck(kind="exists", path=p))
            continue

        m = DIFF_RE.match(part)
        if m:
            n = int(m.group(1))
            if n <= 0:
                raise FrelloError("ERR_DSL_SYNTAX", "diff line limit must be > 0")
            checks.append(PredicateCheck(kind="diff", max_lines=n))
            continue

        m = JUDGE_RE.match(part)
        if m:
            checks.append(PredicateCheck(kind="judge", rubric=m.group(1)))
            continue

        raise FrelloError("ERR_DSL_SYNTAX", f"unknown predicate={part!r}")

    return checks


def serialize_predicates(checks: list[PredicateCheck]) -> str:
    return "; ".join(c.to_dsl() for c in checks)
