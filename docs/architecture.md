**English** &middot; [Русский](ru/architecture.md) &middot; [中文](zh/architecture.md)

# Architecture

`frello` is a local-first, post-human issue tracker built on **SQLite WAL + FTS5** and a **SHA-256 content-addressed store (CAS)**.

## Design Boundary — Physics, Not Handcuffs

`frello` enforces **irreversible invariants**, never **how an agent must think or work**. Strong agents must stay free inside the environment; human rituals must not turn the tracker into a prison.

**Belongs in `frello` core (physics):**
- Leases, fencing tokens, DAG dependencies, transitive `stale` invalidation, and append-only event replay.
- Real SHA-256 CAS proof verification and independent verifier separation (`worker != verifier`).
- Opt-in `outbox` hooks and `required_caps` so external tools can observe transitions without coupling.

**Explicitly kept OUT of `frello` core (human/harness habits):**
- Fixed multi-column kanban workflows (e.g. mandatory `review -> simplify -> commit` lanes).
- Hardcoded integrations with specific memory systems, review CLIs, or git commit/push styles.
- Reasoning templates, emoji/tone formatting, or prose bloat inside the tracker protocol.
- Human approval gates outside the three real boundaries: `taste`, `money`, `irreversible`.

External skills (`code-review`, `code-simplifier`, `auto-commit`, memory lookups) operate as independent agents or `outbox` hooks *outside* the core.

## Core Invariants

1. **No proof, no done:** A task can only move to `verifying` with a SHA-256 artifact in `.frello/cas/`.
2. **Independent verification:** The actor that submits proof cannot verify it (`ERR_SELF_VERIFY_FORBIDDEN`).
3. **Computed state:** Statuses (`forming`, `ready`, `claimed`, `blocked`, `verifying`, `sealed`, `stale`, `abandoned`, `superseded`, `archived`) are derived from the append-only `events` table.
4. **Fencing-token leases:** Every `claim` issues a monotonically increasing `fencing_token` from `sequences('fence')`, rejecting stale writes with `ERR_STALE_FENCE`.
5. **Transitive stale cascade:** Re-verifying or superseding a dependency automatically marks downstream `sealed` nodes `stale`.

## Storage Layout

- `.frello/state.db` — SQLite WAL database (`nodes`, `edges`, `leases`, `events`, `cas_blobs`, `evidence`, `dead_paths`, `outbox`, `FTS5` indexes).
- `.frello/cas/` — Deduplicated SHA-256 blobs (quota-enforced, repo-root jailed, LRU eviction of `archived` nodes).
- `.frello/lessons/` — Distilled Markdown lessons produced by `frello gc <intent_id>`.
- `.frello/config.toml` — Local settings and opt-in hooks (gated by `frello trust`).
