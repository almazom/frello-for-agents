<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/frello-logo-dark.svg" />
    <source media="(prefers-color-scheme: light)" srcset="assets/frello-logo-light.svg" />
    <img src="assets/frello-logo-light.svg" alt="frello" width="280" />
  </picture>
</p>

<p align="center">
  <strong>A post-human, token-economical issue tracker built for AI agents.</strong><br/>
  Zero dependencies &middot; SQLite WAL + FTS5 &middot; Fencing-Token Leases &middot; SHA-256 CAS Evidence
</p>

<p align="center">
  <a href="https://github.com/almazom/frello/releases/tag/v0.1.0"><img src="https://img.shields.io/badge/release-v0.1.0-0d5cab?style=flat-square" alt="v0.1.0" /></a>
  <img src="https://img.shields.io/badge/python-3.11%2B-141413?style=flat-square" alt="Python 3.11+" />
  <img src="https://img.shields.io/badge/dependencies-zero-0d5cab?style=flat-square" alt="Zero deps" />
  <img src="https://img.shields.io/badge/license-MIT-141413?style=flat-square" alt="MIT" />
</p>

---

## Why frello?

Human issue trackers (Jira, Linear, GitHub Issues, Trello) are designed for **human eyes**: Kanban boards, verbose prose descriptions, comment threads, and manual status drag-and-drop. When autonomous AI agents use them, they burn **60–85% of their context window** parsing board metadata, hallucinate `"Done"` without proof, and collide on shared tasks.

**frello** flips the model completely:

- **Humans never look inside the tracker.** A human drops a 1-sentence *spore* (`frello seed "..."`) and only receives a 3-line pulse if the swarm hits a taste, money, or irreversible decision (`E:human_choice`).
- **Read-only `CAPSULE v1` DSL (~140 tokens):** Agents never dump the board. `frello claim` returns a strict budget-capped capsule with the goal, machine-checkable `done_when` predicates, dependencies, and **negative knowledge (`X:dead`)** so the next agent never repeats a failed approach.
- **Computed state & independent verification:** Statuses (`ready`, `claimed`, `blocked`, `verifying`, `sealed`, `stale`) are derived deterministically from an append-only event log. **An agent cannot verify its own work.**
- **Build-system (`stale`) semantics:** Change an upstream dependency or contract artifact, and downstream `sealed` nodes automatically cascade to `stale` for re-verification.

---

## Measured Benchmarks

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/scale-benchmarks-dark.svg" />
    <source media="(prefers-color-scheme: light)" srcset="assets/scale-benchmarks.svg" />
    <img src="assets/scale-benchmarks.svg" alt="Token and Latency Comparison: Human Tracker vs frello" width="100%" />
  </picture>
</p>

- **Live 3-Task Strict-DoD Pilot** ([`benchmarks/ab_trello_vs_frello.py`](benchmarks/ab_trello_vs_frello.py)) — *real Trello CLI vs `frello` CLI*:
  - **Tokens:** `11,470` (Trello) vs **`898`** (`frello`) — **12.8× fewer tokens** (`26.8×` smaller on read outputs)
  - **Latency:** `11,054.7 ms` (Trello) vs **`539.3 ms`** (`frello`) — **20.5× faster**
- **25-Task (5-Epic) Multi-Agent Graph** ([`benchmarks/suite.py`](benchmarks/suite.py)) — *poll + claim + submit + verify*:
  - **Tokens:** `22,309` (Classic REST JSON) vs **`1,870`** (`frello`) — **11.9× fewer tokens** (`7.3 ms` total in-process)
- **Single-Task Context Read** ([`benchmarks/token_savings.py`](benchmarks/token_savings.py)):
  - **Tokens:** `209` (Classic JSON) vs **`142`** (`CAPSULE v1` including parent, deps, and 2 `X:dead` entries)

---

## Quickstart

```bash
# Install with uv or pip (zero third-party dependencies)
uv tool install frello
# or: pip install frello

# Initialize in any repository (creates .frello/ + .frello/.gitignore)
frello init

# Add the 90-token agent instructions to your AGENTS.md / CLAUDE.md
frello init --print-agents >> AGENTS.md
```

### Agent Workflow

```bash
# 1. Human seeds a raw thought
frello seed "Add offline WAL queue without losing data"

# 2. Planner decomposes via JSONL IR v1 (stdin)
frello exec - <<'EOF'
{"schema_ver":1,"op":"grow","node_id":"i1","actor_id":"planner","args":{"children":[{"id":"s1","kind":"scout","goal":"audit_wal_limits","predicate":"exists(\"docs/audit.md\")"},{"id":"t1","kind":"task","goal":"impl_wal_queue","predicate":"cmd([\"pytest\",\"tests/\"])==0; diff<120L","constraints":"stdlib_only"}]}}
{"schema_ver":1,"op":"link","node_id":"t1","actor_id":"planner","args":{"rel":"depends_on","dst_id":"s1"}}
EOF

# 3. Worker pulls ready work & claims atomically (gets fencing token + 200-tok capsule)
frello next --ids
frello claim s1 --actor worker-1

# 4. Worker submits SHA-256 proof to CAS; independent verifier seals it
frello sub s1 --fence 1 --actor worker-1 --file docs/audit.md --summary "audit complete"
frello ver s1 --actor verifier-1 --pass --reason "verified"
# -> t1 automatically unblocks from `blocked` to `ready`!
```

---

## Architecture

```text
  [Human Spore] ──► frello seed ──► [Intent Graph (SQLite WAL + FTS5)]
                                            │
         ┌──────────────────────────────────┼──────────────────────────────────┐
         ▼                                  ▼                                  ▼
  [Pull Queue: next]              [Atomic Lease + Fence]             [SHA-256 CAS Store]
  read-only, role-aware           TTL + heartbeat (no event bloat)   quota + LRU eviction
         │                                  │                                  │
         └──────────────────────────────────┼──────────────────────────────────┘
                                            ▼
                         [Independent Verifier (actor != submitter)]
                                            │
                    ┌───────────────────────┴───────────────────────┐
                    ▼                                               ▼
          [Transitive Stale Cascade]                     [Outbox Hooks + Soft-GC]
          re-opens downstream on change                  .frello/lessons/*.md + DLQ
```

---

## Security & Operational Guardrails

- **Zero-trust repo hooks:** Hooks in `.frello/config.toml` do **not** execute until the operator runs `frello trust`.
- **Sandboxed `AutoVerifier`:** Disabled by default (`allow_autoverify = false`); requires an explicit `argv` prefix allowlist, `shell=False`, scrubbed env, and process-group `SIGKILL` on timeout.
- **CAS containment:** Rejects symlinks and paths outside the repo root (`ERR_PATH_OUTSIDE_REPO`) and enforces per-artifact (`10 MB`) and total (`500 MB`) quotas.
- **Built-in diagnostics:** `frello doctor --json`, `frello backup <path>`, and `frello events export`.

---

## Documentation

- [Versioning Policy](VERSIONING.md) &middot; [Changelog](CHANGELOG.md) &middot; [Contributing](CONTRIBUTING.md)
- [Architecture & SQLite Schema](architecture/data-model-and-sqlite.md)
- [Token Economy, Capsule DSL & JSONL IR v1](architecture/token-economy-and-dsl.md)
- [Strict DoD Decomposition Template](templates/task-card-template.md)
- [Epics 01–06](epics/)

## License

[MIT](LICENSE)
