**English** &middot; [Русский](ru/README.md) &middot; [中文](zh/README.md)

# frello Agent Skills

Public, **English-only** Agent Skills (`SKILL.md` standard) for teaching AI coding agents how to operate **`frello for agents`** accurately on the first try.

## Available Skills

- **[`frello-expert`](frello-expert/SKILL.md)** — Verified operational reference for `frello v1.1.3`: CLI and JSONL IR rules, node lifecycle & auto-sealing, independent verification, `CAPSULE v1` format, `frello mcp`, error codes, and the 3-wave non-stop epic workflow.
- **[`f2i`](f2i/SKILL.md)** — Non-stop **Frello-to-Implementation** pipeline: 3-wave decomposition, 12-section task cards with falsifiable DoD ([template](f2i/references/frello-card-reference-template.md)), one epic at a time, per-epic and final whole-system adversarial reviews.

## Install

Copy or symlink `skills/frello-expert` into your agent harness skills directory:

```bash
# Claude Code / OpenCode / Codex / compatible Agent Skills harness
ln -s /path/to/frello-for-agents/skills/frello-expert ~/.agents/skills/frello-expert
```

## Contributing a Skill
- Keep `SKILL.md` **strictly in English** for consistent model retrieval across harnesses.
- Zero hardcoded personal paths, internal project names, or credentials.
- Document only verified CLI/runtime behavior and include exact error codes.
