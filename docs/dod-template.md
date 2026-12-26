**English** &middot; [Русский](ru/dod-template.md) &middot; [中文](zh/dod-template.md)

# Strict Definition of Done (DoD) Template

Every task decomposed in `frello` should include:

1. **Goal (`goal`, <= 120 chars):** One concrete, testable outcome.
2. **Predicate (`predicate`, <= 240 chars):** Machine-checkable `done_when` checks separated by `;`:
   - `cmd(["python3","-m","unittest"])==0` (strict `argv`, no `shell=True`)
   - `exists("path/to/file")` (repo-root jailed)
   - `diff<120L` (via `git diff --numstat`)
   - `all_children_sealed`
   - `judge("concise rubric")`
3. **Constraints (`constraints`, <= 160 chars):** What must not break (e.g., `stdlib_only`).
4. **Kill Test (`kill_test`, <= 160 chars):** Required for `epic` nodes; defines when to abandon.
5. **Proof & Independent Verification:** Submit a SHA-256 artifact via `frello sub`, and verify with a different actor via `frello ver --pass`.
