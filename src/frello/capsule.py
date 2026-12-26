"""Read-only Capsule DSL v1 builder with conservative token budget control."""

from __future__ import annotations

import math
from dataclasses import dataclass, field


def estimate_tokens(text: str) -> int:
    """Calibrated zero-dep token estimator: ceil(ascii_bytes / 3.5 + non_ascii_bytes / 2.0)."""
    raw = text.encode("utf-8")
    ascii_bytes = sum(1 for b in raw if b < 128)
    non_ascii_bytes = len(raw) - ascii_bytes
    return math.ceil(ascii_bytes / 3.5 + non_ascii_bytes / 2.0)


@dataclass(frozen=True, slots=True)
class CapsuleNode:
    id: str
    kind: str
    state: str
    goal: str
    predicate: str = ""
    constraints: str = ""
    kill_test: str = ""
    budget_tok: int = 50000
    risk: str = "low"
    parent_id: str | None = None
    dep_ids: tuple[str, ...] = ()
    supersedes_id: str | None = None


@dataclass(frozen=True, slots=True)
class CapsuleLease:
    holder_id: str
    fencing_token: int
    ttl_min: int


@dataclass(frozen=True, slots=True)
class CapsuleDepInfo:
    node_id: str
    state: str
    evidence_sha: str = ""
    summary: str = ""


@dataclass(frozen=True, slots=True)
class CapsuleDeadPath:
    approach: str
    reason: str
    evidence_sha: str = ""


@dataclass(frozen=True, slots=True)
class CapsuleData:
    node: CapsuleNode
    lease: CapsuleLease | None = None
    parent: tuple[str, str, str] | None = None  # (id, goal, predicate)
    deps: list[CapsuleDepInfo] = field(default_factory=list)
    dead_paths: list[CapsuleDeadPath] = field(default_factory=list)


class CapsuleBuilder:
    """Formats CapsuleData into CAPSULE v1 DSL respecting max_tokens."""

    @staticmethod
    def build(data: CapsuleData, max_tokens: int = 250) -> str:
        n = data.node
        links: list[str] = []
        if n.parent_id:
            links.append(f"^{n.parent_id}")
        for d in n.dep_ids:
            links.append(f"<{d}")
        if n.supersedes_id:
            links.append(f"~>{n.supersedes_id}")

        n_line = f"N:{n.id}" + (f" {' '.join(links)}" if links else "")
        state_line = f"K:{n.kind} S:{n.state}"
        if data.lease is not None:
            state_line += f" L:{data.lease.holder_id}#v{data.lease.fencing_token} +{data.lease.ttl_min}m"

        header_lines = [n_line, state_line, f"G:{n.goal}"]
        if n.predicate:
            header_lines.append(f"P:{n.predicate}")
        if n.constraints:
            header_lines.append(f"C:{n.constraints}")
        if n.kill_test:
            header_lines.append(f"KTEST:{n.kill_test}")
        header_lines.append(f"B:tok={n.budget_tok // 1000}k risk={n.risk}")

        footer = "=== END CAPSULE ==="
        # Reserve space for top banner and footer
        banner_tpl = "=== CAPSULE v1 {id} (est: {tok} tok) ==="

        # Optional sections in priority order: dead_paths -> deps -> parent
        selected: list[str] = []
        truncated_count = 0

        def current_tokens(extra: list[str]) -> int:
            body = "\n".join(header_lines + extra + [footer])
            # Account for banner (~12 tokens)
            return estimate_tokens(body) + 12

        # 1. Dead paths (high priority)
        if data.dead_paths:
            dead_section = ["--- DEAD PATHS ---"]
            for dp in data.dead_paths[:3]:
                sha_part = f"@sha:{dp.evidence_sha[:8]}" if dp.evidence_sha else ""
                line = f"X:dead({dp.approach} -> {dp.reason}{sha_part})"
                if current_tokens(selected + dead_section + [line]) <= max_tokens:
                    dead_section.append(line)
                else:
                    truncated_count += 1
            if len(dead_section) > 1:
                selected.extend(dead_section)
            truncated_count += max(0, len(data.dead_paths) - 3)

        # 2. Dependencies
        if data.deps:
            dep_section = ["--- DEPS ---"]
            for dep in data.deps:
                ev = f' E:sha:{dep.evidence_sha[:8]}("{dep.summary}")' if dep.evidence_sha else ""
                line = f"<{dep.node_id} [{dep.state}]{ev}"
                if current_tokens(selected + dep_section + [line]) <= max_tokens:
                    dep_section.append(line)
                else:
                    truncated_count += 1
            if len(dep_section) > 1:
                selected.extend(dep_section)

        # 3. Parent
        if data.parent is not None:
            pid, pgoal, ppred = data.parent
            p_lines = ["--- PARENT ---", f"N:{pid} | G:{pgoal}" + (f" | P:{ppred}" if ppred else "")]
            if current_tokens(selected + p_lines) <= max_tokens:
                selected.extend(p_lines)
            else:
                truncated_count += 1

        if truncated_count > 0:
            selected.append(f"...truncated(+{truncated_count}_items)")

        body_lines = header_lines + selected + [footer]
        est = estimate_tokens(banner_tpl.format(id=n.id, tok=999) + "\n" + "\n".join(body_lines))
        banner = banner_tpl.format(id=n.id, tok=est)
        return "\n".join([banner] + body_lines)
