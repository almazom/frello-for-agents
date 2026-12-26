"""Canonical JSONL IR v1 validator and parser for frello writes."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Iterable

from .errors import FrelloError

NODE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,31}$")
SHA_HEX_RE = re.compile(r"^[a-f0-9]{64}$")

VALID_OPS = frozenset({
    "seed",
    "grow",
    "link",
    "claim",
    "yield",
    "submit",
    "verify",
    "supersede",
    "abandon",
    "dead",
    "human_choice",
    "gc_prune",
})

VALID_KINDS = frozenset({"intent", "epic", "task", "scout", "question"})
VALID_RELS = frozenset({"parent", "depends_on", "supersedes"})

FIELD_LIMITS: dict[str, int] = {
    "goal": 120,
    "summary": 160,
    "predicate": 240,
    "constraints": 160,
    "kill_test": 160,
    "approach": 100,
    "reason": 100,
    "idempotency_key": 64,
}


def validate_node_id(node_id: Any, field_name: str = "node_id") -> str:
    if not isinstance(node_id, str) or not NODE_ID_RE.match(node_id):
        raise FrelloError(
            "ERR_DSL_SYNTAX",
            f"invalid {field_name}={node_id!r}",
            "use lowercase [a-z0-9._-], len 1..32",
        )
    return node_id


def validate_field_limits(mapping: dict[str, Any]) -> None:
    for key, limit in FIELD_LIMITS.items():
        val = mapping.get(key)
        if val is not None:
            if not isinstance(val, str):
                raise FrelloError("ERR_DSL_SYNTAX", f"{key} must be string")
            if "\x00" in val:
                raise FrelloError("ERR_DSL_SYNTAX", f"{key} contains null byte")
            if len(val) > limit:
                raise FrelloError(
                    "ERR_GOAL_TOO_LONG",
                    f"{key} len={len(val)} max={limit}",
                    f"keep {key} <= {limit} chars",
                )


def validate_sha256(sha: Any, field_name: str = "sha256") -> str:
    if not isinstance(sha, str) or not SHA_HEX_RE.match(sha):
        raise FrelloError(
            "ERR_DSL_SYNTAX",
            f"invalid {field_name}",
            "require 64-char lowercase hex sha256",
        )
    return sha


@dataclass(frozen=True, slots=True)
class IRCommand:
    schema_ver: int
    op: str
    node_id: str
    actor_id: str = ""
    fence: int | None = None
    idempotency_key: str | None = None
    args: dict[str, Any] = field(default_factory=dict)

    def to_payload_json(self) -> str:
        return json.dumps(
            {
                "schema_ver": self.schema_ver,
                "op": self.op,
                "node_id": self.node_id,
                "actor_id": self.actor_id,
                "fence": self.fence,
                "idempotency_key": self.idempotency_key,
                "args": self.args,
            },
            ensure_ascii=False,
            separators=(",", ":"),
        )


def parse_ir_dict(raw: Any, line_no: int = 1) -> IRCommand:
    if not isinstance(raw, dict):
        raise FrelloError("ERR_DSL_SYNTAX", f"line={line_no} expected JSON object")

    schema_ver = raw.get("schema_ver", 1)
    if schema_ver != 1:
        raise FrelloError("ERR_DSL_SYNTAX", f"line={line_no} unsupported schema_ver={schema_ver}")

    op = raw.get("op")
    if not isinstance(op, str) or op not in VALID_OPS:
        raise FrelloError("ERR_DSL_SYNTAX", f"line={line_no} unknown op={op!r}")

    node_id = validate_node_id(raw.get("node_id"), "node_id")

    actor_id = raw.get("actor_id", "")
    if not isinstance(actor_id, str) or "\x00" in actor_id:
        raise FrelloError("ERR_DSL_SYNTAX", f"line={line_no} invalid actor_id")

    fence = raw.get("fence")
    if fence is not None and (not isinstance(fence, int) or isinstance(fence, bool) or fence < 0):
        raise FrelloError("ERR_DSL_SYNTAX", f"line={line_no} invalid fence={fence!r}")

    idemp = raw.get("idempotency_key")
    if idemp is not None:
        if not isinstance(idemp, str) or len(idemp) > FIELD_LIMITS["idempotency_key"] or "\x00" in idemp:
            raise FrelloError("ERR_DSL_SYNTAX", f"line={line_no} invalid idempotency_key")

    args = raw.get("args", {})
    if not isinstance(args, dict):
        raise FrelloError("ERR_DSL_SYNTAX", f"line={line_no} args must be object")

    validate_field_limits(args)

    # Validate nested children on grow
    if op == "grow":
        children = args.get("children", [])
        if not isinstance(children, list) or not children:
            raise FrelloError("ERR_DSL_SYNTAX", f"line={line_no} grow requires non-empty args.children")
        for idx, ch in enumerate(children):
            if not isinstance(ch, dict):
                raise FrelloError("ERR_DSL_SYNTAX", f"line={line_no} child[{idx}] must be object")
            validate_node_id(ch.get("id"), f"children[{idx}].id")
            kind = ch.get("kind", "task")
            if kind not in VALID_KINDS:
                raise FrelloError("ERR_DSL_SYNTAX", f"line={line_no} invalid kind={kind!r}")
            if not isinstance(ch.get("goal"), str) or not ch["goal"].strip():
                raise FrelloError("ERR_DSL_SYNTAX", f"line={line_no} children[{idx}].goal required")
            validate_field_limits(ch)

    if op == "link":
        rel = args.get("rel")
        if rel not in VALID_RELS:
            raise FrelloError("ERR_DSL_SYNTAX", f"line={line_no} invalid rel={rel!r}")
        validate_node_id(args.get("dst_id"), "args.dst_id")

    if op == "dead" and args.get("evidence_sha"):
        validate_sha256(args["evidence_sha"], "args.evidence_sha")

    if op == "submit":
        shas = args.get("evidence_shas", [])
        if not isinstance(shas, list):
            raise FrelloError("ERR_DSL_SYNTAX", f"line={line_no} evidence_shas must be list")
        for s in shas:
            validate_sha256(s, "evidence_shas[]")

    return IRCommand(
        schema_ver=1,
        op=op,
        node_id=node_id,
        actor_id=actor_id,
        fence=fence,
        idempotency_key=idemp,
        args=args,
    )


def parse_jsonl_lines(lines: Iterable[str]) -> list[IRCommand]:
    """Parse newline-delimited JSONL IR v1, skipping blank lines and # comments."""
    commands: list[IRCommand] = []
    for idx, raw_line in enumerate(lines, start=1):
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        try:
            obj = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise FrelloError("ERR_DSL_SYNTAX", f"line={idx} invalid json: {exc.msg}") from exc
        commands.append(parse_ir_dict(obj, line_no=idx))
    return commands
