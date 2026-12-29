---
name: frello-expert
description: >-
  Operational guide for `frello for agents` (Rust v1.1.3) — the local post-human SQLite DAG issue
  tracker for AI agents. Covers verified CLI and JSONL IR syntax, node lifecycle and auto-sealing,
  independent verification rules, CAPSULE v1 layout, error codes, and the 3-wave non-stop epic
  workflow. Use when running frello, decomposing multi-step work into epics/tasks, isolating
  per-workstream boards, or coordinating parallel agents with proof-gated completion.
---

# frello-expert

Operational reference for **`frello for agents`** (`frello` CLI, Rust **`v1.1.3`**).
Repository: `https://github.com/almazom/frello-for-agents`

## 1. Core Model & Four Rules

`frello` is a **local SQLite WAL + content-addressed storage (CAS)** task DAG with an append-only event log and fencing-token leases. No cloud service, no REST board, no human UI required.

1. **No board to read.** Agents pull a compact `CAPSULE v1` (static known prefix first for KV-cache efficiency, volatile state/delta tail last) via `claim` or `capsule <id>`.
2. **No self-closing.** A worker submits a SHA-256 proof artifact (`sub`); a **different** `--actor` holding an active verify lease seals it (`ver --pass`). Self-verify fails with `ERR_SELF_VERIFY_FORBIDDEN`; verifying without a verify lease fails with `ERR_VERIFY_LEASE_REQUIRED`.
3. **Dead ends stay visible.** Failed approaches logged via `dead` are indexed in SQLite FTS and prioritized ahead of `DEPS` inside future capsules as `X:dead(approach: reason@sha:...)`.
4. **Zero lock-in.** All state lives in one local `state.db` file with an append-only `events` table (`rebuild` reconstructs projections; `doctor` independently detects state drift).

## 2. Critical CLI Gotchas (verified on `v1.1.3`)

- **Place `--dir` AFTER the subcommand:** `frello status --dir .frello-topic`, not `frello --dir .frello-topic status`. Environment variable alternative: `FRELLO_DIR`.
- **Isolate parallel workstreams:** initialize separate tracker directories per effort (`frello init --dir .frello-<topic>`) to prevent lease or fencing collisions between unrelated agent sessions.
- **Keep invocations small:** run lifecycle commands individually (or via structured `subprocess.run([...])`) and inspect `returncode` + `stderr` explicitly. Avoid huge chained bash heredocs.
- **CLI output contract:**
  - Success: `stdout` (JSON with `--json`) + exit code `0`.
  - Failure: `stderr` (`ERR_CODE k=v | hint: <fix>`, or `{"ok":false,"error":{...}}` with `--json`) + exit code `1` (state/runtime) or `2` (usage/syntax).
- **Proof path jail (`--file`):** evidence files passed to `sub` must be non-empty regular files **inside the repository root** (`ERR_PATH_OUTSIDE_REPO`, `ERR_EMPTY_EVIDENCE`, `ERR_FILE_NOT_FOUND`). Store proofs under `<repo>/evidence/<topic>/<task>.md`, never `/tmp`. *(Since `v1.1.3`, relative `.frello` paths and symlinked repo roots are canonicalized automatically; symlinks escaping the repo root remain rejected.)*
- **Refreshing an expired lease:** default lease TTL is `900s`. Pass `--ttl 3600` on initial `claim` for multi-step tasks. If a lease expires (`ERR_STALE_FENCE`), re-run `frello claim <id> --actor <same_holder> --ttl 3600` to obtain a fresh fencing token.

## 3. Node Kinds, States & `next` Filtering

Kinds: `intent`, `epic`, `task`, `scout`, `question`.

- **`frello next --role worker` returns ONLY `kind IN ('task','scout')`** in states `ready` or `stale` (or `claimed` with an expired lease). It never returns `epic` or `intent` containers — always attach executable `task` or `scout` leaves under every epic.
- **Auto-sealing containers:** an `epic` or `intent` with child `parent` edges (created via `grow`) automatically computes to `sealed` once **all** child nodes are `sealed`. An empty container with no children and no predicate stays `forming`.
- **Never `supersede` or `abandon` a child of an auto-sealing epic:** the non-`sealed` parent edge blocks auto-sealing permanently. Add follow-up verification tasks with `grow` and chain them via `depends_on` instead.
- **Dependency direction (`depends_on`):** `src` depends on `dst` (prerequisite). To enforce strict sequential execution across epics, link **last task of Epic N → first task of Epic N+1** (`depends_on`), not only epic-to-epic.
- **Lifecycle states:** `forming` → `ready` → `claimed` → `verifying` → `sealed`. Side states: `blocked`, `stale`, `superseded`, `abandoned`, `archived`.

## 4. Canonical Task Lifecycle

```bash
D=.frello-<topic>
frello next --ids --dir "$D" --json

# 1. Worker acquires a work lease and reads CAPSULE v1
frello claim <task_id> --actor worker-1 --ttl 3600 --dir "$D" --json

# ... perform the work, write proof file in repo-local evidence/<topic>/<task>.md ...
# (Write the proof file FIRST in a completed step; never parallelize file creation with `sub`.)

# 2. Worker submits proof -> JSON {"seq": S, "sha256": "..."}
frello sub <task_id> --actor worker-1 --fence <WORK_FENCE> \
  --file evidence/<topic>/<task>.md --summary "<=160 chars" --dir "$D" --json

# 3. Independent actor acquires a verify lease -> JSON {"fence": VERIFY_FENCE}
frello claim <task_id> --actor verifier-1 --role verifier --ttl 3600 --dir "$D" --json

# 4. Independent verdict -> task sealed; parent epics auto-seal when all children seal
frello ver <task_id> --actor verifier-1 --pass --fence <VERIFY_FENCE> \
  --submit-seq <S> --reason "what was checked" --dir "$D" --json
```

Notes:
- `--role work|worker` maps to lease kind `work`; `--role verify|verifier` maps to `verify`. Unknown roles fail with `ERR_DSL_SYNTAX`.
- Pre-submission abort: `frello yield <id> --actor <holder> --fence <F> --reason "..."` returns the task to `ready` without incrementing `fail_count`.
- Failed verification: `frello ver <id> --fail ...` returns the task to `ready` and increments `fail_count`.
- Honest proof headers: write `SUBMITTED FOR VERIFICATION` before `sub`; record `VERDICT SEALED` only after `ver --pass` succeeds.

## 5. Creating Graphs: `seed` vs JSONL IR (`frello exec`)

Single node:
- `frello seed "goal text"` → creates an `intent` (`forming`).
- `frello seed --task "goal text"` → creates a `task` (`ready`).

Multi-epic DAG (`grow` and `link` are **IR ops via `frello exec`**, not top-level CLI subcommands). Each line must be a single JSON object:

```json
{"schema_ver":1,"op":"seed","node_id":"root","actor_id":"planner","args":{"goal":"Root goal","constraints":"..."}}
{"schema_ver":1,"op":"grow","node_id":"root","actor_id":"planner","idempotency_key":"root-epics","args":{"children":[{"id":"e1","kind":"epic","goal":"Epic 1","predicate":"all_children_sealed","kill_test":"abort condition"}]}}
{"schema_ver":1,"op":"grow","node_id":"e1","actor_id":"planner","idempotency_key":"e1-tasks","args":{"children":[{"id":"e1_t1","kind":"task","goal":"Task 1","predicate":"exists(\"evidence/topic/e1_t1.md\")"}]}}
{"schema_ver":1,"op":"link","node_id":"e1_t2","actor_id":"planner","idempotency_key":"link-1","args":{"rel":"depends_on","dst_id":"e1_t1"}}
```

IR rules & field limits:
- Always attach deterministic `idempotency_key` (≤64 chars) to `grow`/`link` batches so retries deduplicate safely (`{"dedup":true,...}`).
- Hard character limits: `goal` ≤120, `summary` ≤160, `predicate` ≤240, `constraints` ≤160, `kill_test` ≤160, `approach` ≤100, `reason` ≤100, `idempotency_key` ≤64.
- Batch cycle detection is atomic: creating a cycle (e.g., `grow` child with same ID as parent) fails with `ERR_CYCLE_DETECTED` and commits zero partial rows.
- `ver --auto`: runs `cmd([...])==0` predicates **only** when `allow_autoverify = true` in `.frello/config.toml` (default `false`). Empty predicates never auto-pass (`empty_predicate_requires_manual_verify`).

## 6. Three-Wave Non-Stop Workflow

1. **Decompose first:** capture all work in `frello` as ordered epics across 3 waves (e.g., discovery/contract → execution/probes → verification/rollout).
2. **Enrich before coding:**
   - Skeleton: atomic IDs, clear goals, stop conditions (`kill_test`).
   - Detail: exact file paths, proof artifacts, risks, edge cases.
   - Dependencies: explicit DAG with zero cycles and strictly one initial `ready` task.
3. **Readiness gate (≥95%):** self-audit the board before executing; turn remaining unknowns into scout tasks.
4. **Show an ASCII board overview** before launching execution.
5. **Execute one epic at a time:** claim → implement → verify → write proof → `sub` → independent `ver --pass` → immediately move to the next epic until all containers auto-seal.
6. **Close-out:** run `frello doctor --dir "$D" --json` and confirm `ok: true`, `state_mismatches: []`, and `unknown_lease_kinds: 0`.

## 7. Additional Commands & MCP Server

- `frello capsule <id> --dir D` — read `CAPSULE v1` without acquiring a lease.
- `frello status --dir D [--json]` — counts by `computed_state` and `tokens_used`.
- `frello hb <id> --fence F --dir D` — extend an active lease.
- `frello dead <id> --approach "..." --reason "..." --dir D` — log a failed approach into FTS.
- `frello ask` / `frello answer` — create/resolve human decision questions (`--cat taste|money|irreversible`).
- `frello doctor --dir D --json` — WAL check, expired/unknown lease kinds, and independent state-drift verification against the event log.
- `frello events --since-seq N --dir D` — incremental append-only event stream.
- `frello backup --dir D` — SQLite-safe backup.
- `frello mcp` — zero-dependency stdio JSON-RPC 2.0 MCP server exposing 8 tools: `frello_next`, `frello_claim`, `frello_sub`, `frello_ver`, `frello_capsule`, `frello_status`, `frello_dead`, `frello_cas_get`.
