---
name: f2i
description: >-
  Frello-to-Implementation (/f2i) — non-stop end-to-end delivery pipeline powered by `frello for agents`
  (Rust v1.1.3). Takes raw requirements, decomposes them into Epics and atomic Tasks using a 12-section
  Reference Card Template with a falsifiable Definition of Done, runs 3 enrichment waves, prints an
  ASCII board, executes ONE EPIC AT A TIME non-stop, runs an independent adversarial review after each
  epic (fixing all P0/P1 findings before advancing), and finishes with a whole-system audit.
---

# /f2i — Frello-to-Implementation

Non-stop end-to-end delivery workflow powered by **`frello for agents`** (`frello` CLI, Rust **`v1.1.3`**).
Pairs directly with [`frello-expert`](../frello-expert/SKILL.md) (CLI/IR mechanics).

## When to Use

- Explicit triggers: `/f2i`, `f2i`, `frello to implement`, `frello to implementation`.
- Implicit: you have raw requirements and want an isolated `frello` DAG executed non-stop one epic at a time with independent verification and adversarial review gates.

## Pipeline Overview

```text
Raw Requirements
       |
       v
+-------------------------------------------------------------+
| PHASE 0: Isolated Board Init (.frello-<slug>)               |
+------------------------------+------------------------------+
                               v
+-------------------------------------------------------------+
| PHASE 1: 3-Wave Decomposition & Enrichment                  |
|  Wave 1: Root Intent -> Epics (E1..En) -> Atomic Tasks      |
|          Every task has a 12-section card + fat DoD         |
|          (evidence/<slug>/cards/<task_id>.md)               |
|  Wave 2: Real file:line pins + PROOF_FLOOR + X:dead traps   |
|  Wave 3: depends_on DAG lock + >=95% gate + ASCII Board     |
+------------------------------+------------------------------+
                               v
+-------------------------------------------------------------+
| PHASE 2 + 3: NON-STOP LOOP — ONE EPIC AT A TIME (E1 .. En)  |
|  For each Epic Ek:                                          |
|   1. Claim task -> implement inside mutE -> run tests/gates |
|   2. Write evidence/<slug>/<task_id>.md -> frello sub       |
|   3. Independent verifier (different actor) -> frello ver   |
|   4. Epic Ek auto-seals -> frello rebuild && frello doctor  |
|   5. Independent per-epic Adversarial Review (read-only)    |
|   6. Fix ALL P0/P1 findings + regression tests -> re-verify |
|   -> Immediately advance to Epic Ek+1                       |
+------------------------------+------------------------------+
                               v
+-------------------------------------------------------------+
| PHASE 4: Final Whole-System Adversarial Review & Close-Out  |
|  Cross-epic audit -> fix any P0/P1 -> full suite green      |
|  -> frello doctor ok=true -> concise closure summary        |
+-------------------------------------------------------------+
```

**Non-Stop Rule:** Once `/f2i` starts, do not pause between epics to ask whether to continue. Stop only for an explicit approval gate (e.g., user-facing UI mockup approval) or a real external blocker.

---

## Phase 0 — Intake & Isolated Board

1. Review existing repo docs, tests, and recent git history for invariants and conventions.
2. Pick a unique topic slug and initialize an isolated board inside the repo:
   ```bash
   D=.frello-<slug>
   frello init --dir "$D"
   ```
   Never touch an unrelated `.frello/` belonging to another workstream.
3. Create evidence directories inside the repository root (required by `frello`'s proof path jail — never `/tmp`):
   ```bash
   mkdir -p evidence/<slug>/cards
   ```

---

## Phase 1 — 3-Wave Enrichment (Before Coding)

### Wave 1 — Skeleton + 12-Section Reference Cards
- Decompose requirements into ordered **Epics** (`e1_<slug>`, `e2_<slug>`, ...) and **atomic executable Tasks** (`e1_t1_<slug>`, ...) under each epic.
  - `frello next --role worker` returns ONLY `task` and `scout` nodes, never bare `epic` or `intent` containers. Every epic MUST have child tasks and `predicate: "all_children_sealed"`.
  - Every epic MUST define a falsifiable `kill_test`.
- **Card Law:** Every task gets a full card file at `evidence/<slug>/cards/<task_id>.md` using [`references/frello-card-reference-template.md`](references/frello-card-reference-template.md) with a verifiable Definition of Done, negative control, and explicit editable file set (`mutE`).
- Seed the DAG via JSONL IR (`frello exec <file.jsonl> --dir "$D"`), attaching deterministic `idempotency_key` (<=64 chars) to `grow`/`link` ops and honoring hard field limits:
  - `goal` <= 120 chars, `constraints` <= 160, `predicate` <= 240, `kill_test` <= 160, `summary` <= 160, `approach`/`reason` <= 100.
  - Reference the card path in `constraints`, e.g. `CARD:evidence/<slug>/cards/<id>.md | mutE:...`.

### Wave 2 — Codebase Pins & `X:dead` Traps
- Pin real `file:line` references inside each card (no guessed paths).
- Log known failure modes and forbidden shortcuts into FTS5 via `frello dead` so future `CAPSULE v1` pulls auto-inject `X:dead(...)`:
  ```bash
  frello dead <node_id> --approach "<=100 chars" --reason "<=100 chars" --dir "$D"
  ```

### Wave 3 — Dependency Lock, Readiness Gate & ASCII Board
- Wire explicit `depends_on` edges (`node_id` = dependent, `dst_id` = prerequisite). To keep epics strictly sequential, link the **last task of Epic N → first task of Epic N+1**.
- Verify integrity:
  ```bash
  frello rebuild --dir "$D" && frello doctor --dir "$D" --json
  ```
  Must report `"ok": true`, `"state_mismatches": []`, and zero cycles.
- Self-audit **>= 95% readiness**: every card has a runnable verify command, negative control, and `mutE` boundary.
- Print a compact **ASCII board overview** showing epics, tasks, states, and dependencies, then immediately enter Phase 2.

---

## Phase 2 — Non-Stop Implementation (One Epic at a Time)

Execute strictly one epic at a time:

1. **Claim task:**
   ```bash
   FRELLO_ACTOR=worker-f2i frello claim <task_id> --dir "$D" --ttl 3600 --json
   ```
   Record `fence` from the JSON response.
2. **Read its Reference Card** (`evidence/<slug>/cards/<task_id>.md`) and run `pre0`.
3. **Implement strictly inside `mutE`**, honoring every DoD item and negative control.
4. **Run automated tests and static gates** until green.
5. **Write the proof file FIRST** (`evidence/<slug>/<task_id>.md`) in a completed step before submitting (never parallelize file creation with `frello sub`). Include UTC timestamp, `git rev-parse --short HEAD`, changed files, and verbatim command outputs. Use header `SUBMITTED FOR VERIFICATION` before `ver`; mark `SEALED` only after `ver --pass` succeeds.
6. **Submit proof:**
   ```bash
   FRELLO_ACTOR=worker-f2i frello sub <task_id> --dir "$D" --fence <WORK_FENCE> \
     --file evidence/<slug>/<task_id>.md --summary "<=160 chars proof summary>" --json
   ```
   Record `seq` (`submit_seq`) from the JSON response.
7. **Independent verification (never self-verify):**
   ```bash
   FRELLO_ACTOR=verifier-f2i frello claim <task_id> --dir "$D" --role verifier --ttl 3600 --json
   FRELLO_ACTOR=verifier-f2i frello ver <task_id> --dir "$D" --pass \
     --fence <VERIFY_FENCE> --submit-seq <S> --reason "what was verified" --json
   ```
8. **Epic Auto-Seal Check:** After the last task in Epic `Ek` seals, confirm:
   ```bash
   frello rebuild --dir "$D" && frello doctor --dir "$D" --json
   ```
   Verify `Ek` reports `sealed` and `state_mismatches: []`.

---

## Phase 3 — Per-Epic Independent Adversarial Review

Immediately after Epic `Ek` seals — **before** starting Epic `Ek+1`:

1. Run an **independent read-only review** (separate agent/subagent or clean review pass) over the files modified in Epic `Ek` and its cards, checking:
   - Silent failures and swallowed errors
   - Race conditions, lock/state-machine holes, and resource leaks
   - Dead code paths (new logic never wired into production entry points)
   - False-pass tests (tests that mock away the real bug)
   - Security or credential leaks in code, logs, or evidence
   - Unmet Definition of Done items
2. Output:
   - **Verdict:** `PASS` | `PASS-WITH-CAVEATS` | `FAIL`
   - **P0 / P1 Findings** (`file:line`, concrete failure mode, minimal fix)
   - **Confirmed Invariants**
3. **Remediate all P0/P1 findings** immediately with targeted regression tests and re-verify green. Record the result in `evidence/<slug>/epic-<k>-adversarial.md` (max 3 fix iterations; if still blocked, log `frello dead` and escalate).
4. **Immediately advance to Epic `Ek+1`.**

---

## Phase 4 — Final Whole-System Adversarial Review & Close-Out

After all epics (`E1..En`) seal and pass per-epic reviews:

1. Run one **cross-epic whole-system review** over the full combined diff: integration seams, end-to-end satisfaction of the root intent, regressions, `git status`, zero untracked junk, zero secrets, and `frello doctor --json` (`ok: true`).
2. Fix any discovered P0/P1 findings and re-run the full verification suite.
3. Write `evidence/<slug>/final-adversarial-review.md`.
4. Deliver one concise closure summary with the final ASCII board, sealed counts, test results, adversarial findings fixed, and file links.

---

## Hard Guardrails

- **Never** create vague one-line tasks without a 12-section card and falsifiable DoD.
- **Never** self-verify (`worker` actor must differ from `verifier` actor).
- **Never** skip per-epic adversarial review or the final whole-system review.
- **Never** run destructive git commands (`git add -A`, `git reset --hard`, `git checkout -- .`) in shared repos.
- **Never** write proof files to `/tmp` or include secrets/tokens in cards, evidence, or logs.
