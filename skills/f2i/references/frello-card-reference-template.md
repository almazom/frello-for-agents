# /f2i — Frello Card Reference Template (12-Section Standard + Fat DoD)

Every task in an `/f2i` run gets a full card at `evidence/<slug>/cards/<task_id>.md` using all 12 sections below **before** `frello claim`. No bare one-line tasks, no `TODO`/`TBD` placeholders, and no weak DoD ("works", "exit 0").

---

## Mapping to `frello` `CAPSULE v1` Fields

| Frello IR Field | Max Chars | Populated From |
|---|---|---|
| `goal` | 120 | Section 1 (`User Story` core outcome) |
| `constraints` | 160 | `CARD:evidence/<slug>/cards/<id>.md \| mutE:<files> \| GATE:<rule>` |
| `predicate` | 240 | `exists("evidence/<slug>/<id>.md"); cmd([...])==0` (semicolon-separated; Section 6 `verify`) |
| `kill_test` | 160 | Falsifiable abort/failure condition (Section 8) |
| `X:dead(...)` | 100 / 100 | Known traps & failed approaches logged via `frello dead` |

---

## Full 12-Section Template (Copy Per Task)

```markdown
# <task_id> — <Short Imperative Title>

- **Epic:** `<epic_id>`
- **Frello Board:** `.frello-<slug>`

## 1. User Story
usr: <role (operator / developer / agent)> · want <concrete testable capability> · why <measurable value>

## 2. Story Points & Token Budget
SP: <1-4 (if >4, split task)> · est~<lo-hi>k tok -> beat~<filled-by-worker>
(card-work token estimate, not wall-clock duration)

## 3. Manual Verification
1. <exact action or command> -> obs: <exact visible/measured output>
2. <exact action or command> -> obs: <exact visible/measured output>

## 4. Before / After
before: <current broken, missing, or ambiguous state>
after:  <exact target state after this card seals>

## 5. Definition of Done (Falsifiable)
- [ ] **Functional:** <exact behavior proven by runnable test/probe, not prose>
- [ ] **Negative / Edge Control:** <explicit failure or edge case that MUST be caught/rejected>
- [ ] **Contract / Invariant:** <preserved invariant or static gate (e.g., zero new deps, zero secrets)>
- [ ] **Blast Radius:** `git diff --name-only` stays strictly inside `mutE`
- [ ] **Proof Artifact:** `evidence/<slug>/<task_id>.md` exists inside repo root with UTC timestamp, HEAD SHA, and verbatim command output
- [ ] **Independent Verification:** sealed by a different `FRELLO_ACTOR` (`verifier-*`), never self-verified

## 6. Technical Details
- **Load First:** `frello-expert`, `<domain-skills>`
- **Preflight (`pre0`):** `<exact preflight command>` -> **Expected:** `<exact output / exit 0>`
- **Editable Set (`mutE`):** `<exact list of files allowed to change>`
- **Read-Only Set (`mutR`):** `<files that may be read but MUST NOT change>`
- **Blast-Radius Rule:** Any diff outside `mutE` -> stop and revert unintended files only (never `git checkout -- .`)
- **Implementation Steps:**
  1. `<file:line>` — <exact change>
  2. `<test-file>` — <exact test cases including negative control>
- **Verify Command (`PROOF_FLOOR`):**
  ```bash
  <exact single runnable verification command>
  ```
  **Expected:** `<exact output line or JSON verdict>`

## 7. Technical Acceptance Criteria
- [ ] Automated unit/integration tests pass (`exit 0`)
- [ ] Edge case covered: <specific edge case>
- [ ] Error/failure path covered: <specific error path>
- [ ] Static checks / lint pass (`exit 0`)
- [ ] Zero secrets or credentials in diff, logs, or evidence

## 8. Verification Plan
- **Type:** `cli` | `unit` | `integration` | `browser`
- **Command:** `<exact command>` -> **Expected:** `<exact signal>`
- **Negative Control:** `<test/input that MUST fail or reject>`
- **Kill Test (`KTEST`):** <exact condition under which this implementation must be rejected>
- **Stop Rule:** All DoD + AC green -> stop and submit proof (no unrequested polish)
- **Escalation:** max 3 attempts; if blocked -> log `frello dead`, yield lease, report root cause

## 9. Dependencies
- Upstream (`depends_on`): `<task_id or None>`
- Downstream unblocks: `<task_id or Epic auto-seal>`

## 10. Research References
- **Pin:** `<exact file:L10-L80>` (what lives there)
- **Ignore:** `<large generated/vendor/lock dirs>`

## 11. Out of Scope
- not: <adjacent feature owned by another card/epic>
- not: <opportunistic refactor outside mutE>

## 12. Lane & Evidence Receipt
- **Worker Submit:** `evidence/<slug>/<task_id>.md` (`E:sha:<hash>`)
- **Independent Verifier:** `FRELLO_ACTOR=verifier-f2i` (`ver --pass --fence <F> --submit-seq <S>`)
- **Per-Epic Adversarial Review:** `evidence/<slug>/epic-<k>-adversarial.md` (P0/P1 = 0 open)
- **Receipt:** `{"task":"<task_id>","epic":"<epic_id>","mutE":[...],"verify_exit":0,"sha":"<git-sha>"}`
```

---

## Banned Skeleton Fingerprints

Never claim or seal a card containing:
- `TODO`, `TBD`, `FIXME`
- `Expected: works` or bare `Expected: exit 0` without a concrete output signal
- Proof paths under `/tmp` or `/var/folders`
- Missing `mutE`, missing `Negative Control`, or missing `Kill Test`
