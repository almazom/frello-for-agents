"""Single SSOT error registry and formatting for frello."""

from __future__ import annotations

import json
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ErrorSpec:
    code: str
    exit_code: int
    default_hint: str


ERROR_REGISTRY: dict[str, ErrorSpec] = {
    "ERR_DSL_SYNTAX": ErrorSpec("ERR_DSL_SYNTAX", 2, "check JSONL schema_ver=1 and op"),
    "ERR_GOAL_TOO_LONG": ErrorSpec("ERR_GOAL_TOO_LONG", 2, "shorten field to allowed limit"),
    "ERR_UNKNOWN_NODE": ErrorSpec("ERR_UNKNOWN_NODE", 1, "run `frello next --ids`"),
    "ERR_ALREADY_CLAIMED": ErrorSpec("ERR_ALREADY_CLAIMED", 1, "pick another node via `frello next`"),
    "ERR_STALE_FENCE": ErrorSpec("ERR_STALE_FENCE", 1, "run `frello claim <id> --actor <same_holder> --ttl 3600` to refresh lease"),
    "ERR_SELF_VERIFY_FORBIDDEN": ErrorSpec("ERR_SELF_VERIFY_FORBIDDEN", 1, "another actor must verify"),
    "ERR_CYCLE_DETECTED": ErrorSpec("ERR_CYCLE_DETECTED", 1, "remove cyclic dependency"),
    "ERR_MISSING_KILL_TEST": ErrorSpec("ERR_MISSING_KILL_TEST", 1, "set --kill-test on epic"),
    "ERR_ASK_NEEDS_CATEGORY": ErrorSpec("ERR_ASK_NEEDS_CATEGORY", 1, "use --cat taste|money|irreversible"),
    "ERR_CAS_QUOTA_EXCEEDED": ErrorSpec("ERR_CAS_QUOTA_EXCEEDED", 1, "run `frello gc <intent_id>` or prune blobs"),
    "ERR_PATH_OUTSIDE_REPO": ErrorSpec("ERR_PATH_OUTSIDE_REPO", 1, "use regular file inside repo root"),
    "ERR_NOT_INITIALIZED": ErrorSpec("ERR_NOT_INITIALIZED", 1, "run `frello init` first"),
    "ERR_FILE_NOT_FOUND": ErrorSpec("ERR_FILE_NOT_FOUND", 1, "check --file path exists"),
    "ERR_DUPLICATE_NODE": ErrorSpec("ERR_DUPLICATE_NODE", 1, "use a unique node id"),
}


class FrelloError(Exception):
    """Domain or validation error with deterministic code and compact hint."""

    def __init__(self, code: str, message: str, hint: str | None = None) -> None:
        spec = ERROR_REGISTRY.get(code)
        if spec is None:
            spec = ErrorSpec(code, 1, "")
        self.code = spec.code
        self.exit_code = spec.exit_code
        self.message = message
        self.hint = hint if hint is not None else spec.default_hint
        super().__init__(f"{self.code} {self.message}")

    def to_dsl(self) -> str:
        """Compact single-line error (<= 30 tokens) for stderr."""
        if self.hint:
            return f"{self.code} {self.message} | hint: {self.hint}"
        return f"{self.code} {self.message}"

    def to_json(self) -> str:
        """Deterministic JSON error envelope."""
        return json.dumps(
            {
                "ok": False,
                "error": {
                    "code": self.code,
                    "message": self.message,
                    "hint": self.hint,
                },
            },
            ensure_ascii=False,
        )
