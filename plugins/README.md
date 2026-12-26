# Plugins for `frello-for-agents`

This directory hosts official and community integrations that connect `frello` (the agent-native CLI issue tracker) to agent harnesses, editors, and companion apps.

## Available Plugins

* **`dsh-frello`** ([`plugins/dsh-frello/`](./dsh-frello/)) — Zero-dependency ESM plugin for **DeepSeek Harness (DSH)** exposing `frello` HTTP routes (`/dsh-frello/v1/*`) with strict `--dir` allowlisting, no shell interpolation, bounded timeouts/buffers, and structured JSONL logging.

## Plugin Standards

Every plugin shipped under `plugins/<name>/` must follow these rules:

* **Zero personal paths or secrets:** never hardcode machine-specific home directories, API keys, or private hostnames. Resolve `frello` from `PATH` or an explicit config/environment variable (`FRELLO_BIN`).
* **Safe subprocess execution:** use argument arrays (`execFile` / `Command::new`), never shell strings. Always pass `--dir <path>` **after** the subcommand (`frello <cmd> --dir <path> --json`).
* **Explicit boundaries:** validate all directory targets against an allowlist (`realpath`) and validate node IDs, roles, modes, and body sizes before spawning `frello`.
* **Self-contained tests:** include runnable tests that create a temporary `.frello` workspace and clean it up automatically.
* **Clear documentation:** provide a `README.md` with installation, configuration, endpoints/commands, security model, and rollback instructions.
