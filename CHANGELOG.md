**English** &middot; [Русский](CHANGELOG.ru.md) &middot; [中文](CHANGELOG.zh.md)

# Changelog — frello

## 1.1.3 (2026-12-29) — field-use ergonomics patch (accurate stale-fence hint & symlink/relative repo root)

**Channel:** stable · **Tag:** `v1.1.3`

### Plain language
Fixed two real CLI rough edges uncovered during live fleet dogfooding (`frello-expert`): `ERR_STALE_FENCE` no longer tells agents to pass a nonexistent `--reenter` flag, and relative/symlinked repository paths no longer trip `ERR_PATH_OUTSIDE_REPO` while external escape symlinks stay blocked.

### Technical
- **Error hint (`src/errors.rs`, `src/frello/errors.py`):** updated `ERR_STALE_FENCE` hint to `run \`frello claim <id> --actor <same_holder> --ttl 3600\` to refresh lease`.
- **Path jail (`src/main.rs`, `src/cas.rs`):** canonicalized `fdir` before `.parent()` and fell back to `current_dir()` when `.parent()` is empty; external symlinks remain rejected.
- **Tests (`src/main.rs`):** added `test_v113_stale_fence_hint_accurate` and `test_v113_cas_repo_root_handles_symlink_and_empty_parent`.

### Verification
- [x] `cargo test --release` — 26/26 OK in 0.11s, 0 warnings
- [x] Release binary built (`1.7M`) and installed to `~/.local/bin/frello`
- [x] Epic `e10_1` auto-sealed inside `.frello-v113`

---

## 1.1.2 (2026-12-26) — concurrency hardening (role whitelist, positive state match, `doctor` drift check)

**Channel:** stable · **Tag:** `v1.1.2`

### Plain language
Fixed the real multi-process livelock caught under concurrent 6-worker + 1-verifier testing: `claim --role` now validates and canonicalizes `work|worker` and `verify|verifier`, `evaluate_state` uses a strict positive match (`= 'work'`), `frello doctor` independently detects state drift and unknown `lease_kind` rows, and CI now runs a real multi-process concurrency test.

### Technical
- **Role validation (`src/leases.rs`):** added `canonical_lease_kind()` rejecting unknown roles with `ERR_DSL_SYNTAX` and mapping `worker -> work`, `verifier -> verify`.
- **State machine (`src/db.rs`):** replaced negative `lease_kind != 'verify'` with positive `COALESCE(json_extract(payload, '$.args.lease_kind'), 'work') = 'work'`.
- **Doctor (`src/main.rs`):** checks `unknown_lease_kinds` and compares every `nodes.computed_state` against `evaluate_state()` (`state_mismatches`).
- **Contract docs (`docs/{,ru/,zh/}integrations.md`, `frello --help`):** explicitly documented `stdout + rc=0` (ok) vs `stderr + rc=1/2` (error envelope).

### Verification
- [x] `cargo test --release` — 24/24 OK (incl. `test_v112_role_canonicalization_and_positive_state_match`)
- [x] Real multi-process concurrency harness (6 workers + 1 verifier over shared WAL DB): all tasks sealed, `frello doctor --json` → `ok: true`
- [x] Intent `i9` (`v112.e1`–`v112.e4`) sealed inside `.frello/state.db`

---

## 1.1.1 (2026-12-26) — verification integrity patch (MCP proof read, `ver --auto`, dead-path priority)

**Channel:** stable · **Tag:** `v1.1.1`

### Plain language
Closed all 5 verification & ergonomics bugs caught by external code review: MCP verifiers can now inspect submitted proofs directly (`frello_cas_get` + submission metadata in `claim`/`capsule`), `ver --auto` reads `allow_autoverify` from `.frello/config.toml` and refuses to auto-pass empty predicates, dead paths are prioritized above `DEPS` (with accurate Cyrillic/UTF-8 token estimation), and the README Quickstart runs cleanly copy-paste.

### Technical
- **MCP (`src/mcp.rs`, `src/db.rs`, `src/capsule.rs`):** added `latest_submission()` surfaced in `frello_claim` JSON and `CAPSULE v1` (`--- PROOF ---`), plus new `frello_cas_get` tool (`sha256`, `max_bytes`).
- **Auto-verifier (`src/main.rs`, `src/verifier.rs`):** `read_allow_autoverify()` now parses `.frello/config.toml`; `run_predicates()` rejects empty predicates (`empty_predicate_requires_manual_verify`) instead of passing silently.
- **Capsule budget (`src/capsule.rs`):** `--- DEAD PATHS ---` is reserved before `--- DEPS ---`; `estimate_tokens()` uses char-based Cyrillic/Latin-ext weighting instead of raw UTF-8 byte division.
- **Docs (`README*.md`, `docs/{,ru/,zh/}integrations.md`):** fixed missing `--actor worker-1` in `frello sub` Quickstart; documented cooperative `--actor` trust boundary and MCP schema token overhead.

### Verification
- [x] `cargo test --release` — 23/23 OK (5 new regression tests covering every external finding), 0 warnings
- [x] README Quickstart executed verbatim in clean temp directory (`init -> seed -> claim -> sub -> claim verify -> ver -> sealed`)
- [x] Intent `i8` (`v111.e1`–`v111.e5`) sealed inside `.frello/state.db`

---

## 1.1.0 (2026-12-26) — zero-dep `frello mcp`, multi-platform releases & integration recipes

**Channel:** stable · **Tag:** `v1.1.0`

### Plain language
Added a built-in **MCP server** (`frello mcp`, zero new dependencies, stdio JSON-RPC 2.0) so Claude Code, Cursor, OpenCode, and Codex connect in 30 seconds. Also added automatic macOS + Linux release binaries with `SHA256SUMS.txt` and trilingual integration recipes (`EN` / `RU` / `ZH`).

### Technical
- **MCP (`src/mcp.rs`, `src/main.rs`):** `initialize`, `ping`, `tools/list`, `tools/call` exposing 7 minimal physics tools (`frello_next`, `frello_claim`, `frello_sub`, `frello_ver`, `frello_capsule`, `frello_status`, `frello_dead`).
- **Release CI (`.github/workflows/release.yml`):** builds `aarch64-apple-darwin` and `x86_64-unknown-linux-gnu` tarballs + `SHA256SUMS.txt` on `v*` tags.
- **Docs (`docs/integrations.md`, `docs/ru/`, `docs/zh/`):** 30-second setup snippets for Claude Code, Cursor, OpenCode, Codex, and `AGENTS.md`.

### Verification
- [x] `cargo test --release` — 18/18 OK (incl. `test_v11_mcp_full_lifecycle`), 0 warnings
- [x] Live external stdio JSON-RPC 2.0 test in isolated `/tmp` workspace passed (2 workers + 1 verifier)
- [x] All 4 `i7` tasks (`v11.e1`–`v11.e4`) sealed inside `frello` (`sealed=5`)

### Known limitations
- `frello mcp` serves one local `.frello/state.db` per process; HTTP/SSE transport is intentionally omitted to stay minimal.

---

## 1.0.0 (2026-12-26) — stable Rust release, frello for agents rebrand & coral mascot

**Channel:** stable · **Tag:** `v1.0.0`

### Plain language
First stable `1.0.0` release of **`frello for agents`** (`1.6 MB` single-binary Rust engine, `~2.6 ms` cold start). Includes all 10 Kimi 3.1 Pro P0 fixes, post-human Unix primitives (`events --since-seq`, `cas put/get`, `disjoint_actors`, `predicate_hash`), KV-cache-ordered `CAPSULE v1` with `@UTC` anchors, trilingual docs (`EN` / `RU` / `ZH`), the locked Variant A stepped-column logo, and a 100% consistent coral-pink Duty Window cyclops mascot across every illustration.

### Technical
- **Engine (`src/*.rs`):** promoted `1.0.0-alpha.3` → `1.0.0` (including the `--- STATE ---` blind-decode separator after `--- PARENT ---`).
- **Brand & Docs:** renamed repo to `almazom/frello-for-agents`, locked Variant A stepped `ll` SVG logos (`light` + `dark`), colorized all 6 `cyclops-*` illustrations to consistent Cyclops Coral (`#E86A68`), full `EN` / `RU` / `ZH` parity across root and `docs/`.

### Verification
- [x] `cargo test --release` — 17/17 OK (0 warnings)
- [x] `cargo build --release` — `1.6 MB` binary (`aarch64-apple-darwin`)
- [x] 24/24 Markdown files verified (0 broken links)

### Known limitations
- Prebuilt binary in this release targets `aarch64-apple-darwin`; Linux cross-compilation builds from source via `cargo build --release`.

---

## 1.0.0-alpha.3 (2026-12-26) — KV-cache CAPSULE v1 prefix, @UTC anchors & slim agent register

**Channel:** alpha · **Build:** 3 · **Tag:** `v1.0.0-alpha.3`

### Plain language
Following 3 waves of our **`posthuman-linguist-expert`** audit, `CAPSULE v1` now puts static task fields first (ideal for KV-cache prefix reuse), expresses lease expiry as an absolute UTC anchor `@MM-DDTHH:MMZ` instead of `+14m`, and removes the `->` collision inside `X:dead(...)`. In parallel, the companion `agent-communication-style` skill was slimmed from `252` lines (`17.4 KB`) down to `49` lines (`2.8 KB`, **`83.7%` smaller** per load) with the full legacy v1 safely archived.

### Technical
- **CAPSULE v1 (`src/capsule.rs`, `src/db.rs`, `docs/capsule-dsl.md`):** `KNOWN:` prefix (`N: K: G: P: C: KTEST: PARENT`) before `DELTA:` tail (`S: L: B: DEPS DEAD PATHS`), `(est: N tok)` moved to footer; dependency-free `format_utc_anchor(ms)`; `X:dead(approach: reason@sha:8hex)`.
- **Tests (`src/main.rs`):** added `test_a3_capsule_known_prefix_stable_and_utc_anchor` verifying byte-identical prefix across lease acquisition.

### Verification
- [x] `cargo test --release` — 17/17 OK (0 warnings)
- [x] All 3 `i6` tasks (`l1.frello`, `l1.skills`, `l1.rel`) sealed inside `frello` itself (`sealed=4`)

### Known limitations
- `alpha.3` build targets `aarch64-apple-darwin`; Linux cross-compilation and `beta.1` are planned next.

---

## 1.0.0-alpha.2 (2026-12-26) — post-human Unix primitives & leak cleanup

**Channel:** alpha · **Build:** 2 · **Tag:** `v1.0.0-alpha.2`

### Plain language
Removed the last human-centric leaks from `frello` core and added clean Unix primitives for free agents: bare tasks no longer receive a forced manual `judge("verified")`, no role can bypass verification lease checks (`runner`), and external tools (`code-review`, `auto-commit`, memory stores) compose cleanly via `events --since-seq` and `cas put/get`.

### Technical
- **Leak cleanup (`planner.rs`, `leases.rs`, `db.rs`):** dropped `judge("verified")` default in `seed_node()`, made `kill_test` non-blocking on epics, allowed freeform non-empty categories in `ask_human`, removed `actor_role == "runner"` bypass in `verify_node()`, removed hardcoded English `pulse_lines` from `outbox`.
- **Unix primitives (`main.rs`):** added `frello events --since-seq <N> [--op <csv>] [--limit <M>]` (NDJSON `ORDER BY seq ASC`), `frello cas put` / `frello cas get <sha256>`, `--max-tok` on `claim`, full 64-char `sha256` on `sub`, uniform `--json` on `init`, `hb`, `yield`, `dead`, `ask`, `answer`, `backup`.
- **Pure invariants (`leases.rs`, `verifier.rs`):** `disjoint_actors` with no role exemptions, `predicate_hash` (SHA-256 of contract) in every `verify` event, `--base-ref <rev>` for `diff<N`, optional `--commit-sha <sha>` via `git rev-parse --verify`.

### Verification
- [x] `cargo test --release` — 16/16 OK (0 warnings)
- [x] Live `frello cas put | frello cas get` and `frello events --since-seq` verified
- [x] All 4 `i5` tasks (`a2.e1`–`a2.e4`) sealed inside `frello` itself (`sealed=5`)

### Known limitations
- `alpha.2` targets `aarch64-apple-darwin`; Linux cross-compilation and `beta.1` are planned next.

---

## 1.0.0-alpha.1 (2026-12-26) — single-binary Rust engine & all 10 Kimi 3.1 Pro P0 fixes

**Channel:** alpha · **Build:** 1 · **Tag:** `v1.0.0-alpha.1`

### Plain language
First alpha of the single-binary Rust engine (`1.6 MB`, `~2.6 ms` cold start vs `~34 ms` on Python). All **10 critical (P0) findings** from the external Kimi 3.1 Pro audit are resolved: tasks cannot be submitted without a real verified artifact, verdicts cannot be overwritten without an active verify lease, reused idempotency keys with mismatched payloads fail loudly, and event replay preserves all fields even after CAS eviction.

### Technical
- **Kimi #1 (`leases.rs`, `db.rs`):** `verify_node()` requires active verify lease, `holder_id == actor_id`, `fencing_token`, state `verifying`, and CAS on `expected_submit_seq`; `last_claim` excludes `lease_kind='verify'`.
- **Kimi #2 (`ir.rs`, `cas.rs`, `leases.rs`):** empty `evidence_shas` forbidden; `CASStore::verify_blob_file()` checks file existence, size, and SHA-256; verdict binds to the submit's evidence.
- **Kimi #3 (`leases.rs`, `errors.rs`):** `submit_node()` enforces `holder_id == actor_id` (`ERR_LEASE_OWNER_MISMATCH`).
- **Kimi #4–#5 (`db.rs`, `leases.rs`, `planner.rs`):** full canonical `seed` payload, persisted `heartbeat` events, `rebuild_projections(as_of_ts)` filters every state query by `ts <= cutoff`.
- **Kimi #6 (`cas.rs`, `db.rs`):** `cas_blobs.evicted_at` tombstone keeps FK integrity across `evict -> rebuild`.
- **Kimi #7 (`db.rs`, `planner.rs`, `leases.rs`):** unified transitive `invalidate_dependents()` on `link`, `grow`, and `verify`.
- **Kimi #8 (`hooks.rs`, `db.rs`):** `processing_owner` + `processing_until` crash recovery and `spawn_error` retry/DLQ; added `gc`, `outbox`, `rebuild`, `events export`.
- **Kimi #9 (`db.rs`, `planner.rs`, `leases.rs`):** `idempotency_keys` table with `request_sha256` and `ERR_IDEMPOTENCY_CONFLICT`.
- **Kimi #10 (`ir.rs`, `capsule.rs`, `planner.rs`):** control-char ban (`c.is_control()`) on all IR/dead-path inputs and `\r`/`\n` sanitization in `CAPSULE v1`.
- **AutoVerifier (`verifier.rs`):** `shell=false` sandbox, `is_symlink()` check before `canonicalize()`, untracked files counted in `diff<NL`.

### Verification
- [x] `cargo test --release` — 13/13 OK (all 10 Kimi regression tests + 20-thread `claim` race), 0 warnings
- [x] `cargo build --release` — `1.6 MB` binary (`aarch64-apple-darwin`)
- [x] 100% live DB compatibility with Python `v0.1.3` (`frello doctor --json`, `frello status i3`)

### Known limitations
- `alpha.1` Rust build; Python reference (`v0.1.3`) remains alongside until `beta.1`.

---

## 0.1.3 (2026-12-26) — lease ownership, bounded stdin, CI & full test coverage

**Channel:** stable · **Tag:** `v0.1.3`

### Plain language
Hardened the Python reference after the `v0.1.2` audit: bounded `sub --file -` against memory exhaustion, blocked foreign actors from extending or releasing leases, included untracked files in `diff<NL`, added `--idemp`, and added package install + benchmarks to CI.

### Technical
- **Security (`cli.py`, `hooks.py`, `leases.py`):** bounded `stdin.read(max_artifact_bytes + 1)`; atomic `outbox` claim under `BEGIN IMMEDIATE`; `holder_id == actor_id` check in `heartbeat_node` and `yield_node`.
- **Integrity (`db.py`, `verifier.py`, `planner.py`):** `yield` handled in `rebuild_projections()`; untracked files counted in `diff<NL`; `max_planner_budget_ratio` enforced in `execute_ir_commands()`.
- **CLI & CI:** parent dir creation in `backup`, `--idemp` flag, `ttl > 0` check, `pip install -e .` + `benchmarks/suite.py` in CI, 23/23 tests.

### Verification
- [x] `python3 -m unittest discover -s tests -v` — 23/23 OK
- [x] `python3 benchmarks/suite.py` — 6.0× (3-task), 17.0× (25-task), 1.8× (single read)

### Known limitations
- `frello mcp` (zero-dep JSON-RPC 2.0) and `hypothesis` remain planned for **v0.2.0**.

---

## 0.1.2 (2026-12-26) — replay integrity, verify locks & English docs

**Channel:** stable · **Tag:** `v0.1.2`

### Plain language
Second stabilization pass: `frello seed --task` persists its `seed` event for full replay, symlink rejection in `AutoVerifier` happens before `resolve()`, direct `supersede` and `abandon` commands were added, `frello status <id>` filters by subtree, and `docs/*.md` are English.

### Verification
- [x] `python3 -m unittest discover -s tests -v` — 21/21 OK

---

## 0.1.1 (2026-12-26) — P0 hardening, auto-seal & reproducible benchmarks

**Channel:** stable · **Tag:** `v0.1.1`

### Plain language
Resolved all 10 P0 findings from the first repository audit: one-command install, working quickstart queue, automatic epic/intent sealing, and fully reproducible benchmarks without external keys.

### Verification
- [x] `python3 -m unittest discover -s tests -v` — 21/21 OK
- [x] `python3 benchmarks/suite.py` — 6.0× (3-task), 17.0× (25-task), 1.8× (single read)

---

## 0.1.0 (2026-12-26) — initial public release

**Channel:** stable · **Tag:** `v0.1.0`

### Plain language
First public release of `frello` — an ultra-lightweight issue tracker built for AI agents. Drop a one-line intent via `frello seed`; agents handle planning, leases, proof submission, and independent verification.

### Verification
- [x] `python3 -m unittest discover -s tests -v` — 20/20 OK (incl. 20-worker parallel `claim` race)
- [x] Reproducible benchmark suite included under `benchmarks/`
