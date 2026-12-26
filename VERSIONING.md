**English** &middot; [Русский](VERSIONING.ru.md) &middot; [中文](VERSIONING.zh.md)

# Versioning Policy — frello

`frello` follows **SemVer + Channel** versioning:

```text
major.minor.patch[-channel.build]
```

- **major** — breaking changes to JSONL IR schema, `CAPSULE v1` contract, or SQLite event format.
- **minor** — backward-compatible features (new CLI commands, adapters, MCP mode).
- **patch** — bug fixes and performance improvements.
- **channel** — `alpha` | `beta` | `rc` | *(empty = stable)*.

## Branches & Channel Progression

```text
alpha.1 -> alpha.2 -> beta.1 -> rc.1 -> release (e.g. 0.1.0)
```

- **`alpha`** — active development, breaking experiments allowed.
- **`beta`** — feature-complete, seeking bugs and real-agent feedback.
- **`rc`** — release candidate, final CI/security verification before tagging.
- **stable** — tagged GitHub Release (`vX.Y.Z`) with zero suffix.

## Rules

1. Every release updates `Cargo.toml` (Rust engine), `pyproject.toml`, `src/frello/__init__.py` (Python reference while maintained), and `CHANGELOG.md`.
2. Every `CHANGELOG.md` entry contains both **Plain language** and **Technical** sections, a verification checklist, and known limitations.
3. Public releases must pass a secret/privacy check (no API keys, private URLs, or internal hostnames).
