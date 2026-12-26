**English** &middot; [Русский](ru/README.md) &middot; [中文](zh/README.md)

# frello Plugins

Official plugin ecosystem for **`frello for agents`**. Core stays a tiny zero-dep Rust binary (`1.7 MB`); harness integrations live cleanly as standalone plugins here.

## Available Plugins

- **[`dsh-frello`](dsh-frello/README.md)** — Official **DeepSeek Harness (DSH)** plugin (`@almazom/dsh-frello`). Mounts `/dsh-frello/v1/*` HTTP seam (`health`, `status`, `queue`, `seed`, `archive`) with strict allowlist, auth gate, and `execFile` isolation. Tested on DSH `0.3.0-rc.3`.

## Want to Add a Plugin?
Keep plugins self-contained under `plugins/<harness>-frello/` with:
- zero hardcoded personal paths or secrets,
- its own tests,
- a short `README.md` with install & rollback steps.

For stdio MCP integration (Claude Code, Cursor, OpenCode, Codex), see [`docs/integrations.md`](../docs/integrations.md).
