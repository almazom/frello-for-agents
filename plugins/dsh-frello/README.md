# `@almazom/dsh-frello`

Zero-dependency [DeepSeek Harness (DSH)](https://github.com/deepseek-ai) plugin that exposes [`frello-for-agents`](https://github.com/almazom/frello-for-agents) over exact HTTP routes on the DSH web lane.

Built for local-first idea capture, two-speed intake (**cool intent** with 14-day cooling-off vs **fast evening task**), and explicit Go/No-Go archiving before heavy planning.

## Requirements

* Node.js `>= 18`
* `frello` binary available in `PATH` (or configured via `frelloBin` / `FRELLO_BIN`)
* DeepSeek Harness (DSH) with `webServer` and `connection` services

## Installation

1. Link the plugin into your DSH profile:

   ```bash
   ln -sfn /path/to/frello-for-agents/plugins/dsh-frello \
     ~/.dsh/profiles/web/node_modules/@almazom/dsh-frello
   ```

2. Add `@almazom/dsh-frello` to `dependencies` and `dsh.profile.bundles` in `~/.dsh/profiles/web/package.json`:

   ```json
   {
     "dependencies": {
       "@almazom/dsh-frello": "link:/path/to/frello-for-agents/plugins/dsh-frello"
     },
     "dsh": {
       "profile": {
         "bundles": ["@almazom/dsh-frello"]
       }
     }
   }
   ```

3. Set `defaultDir` and `allowedDirs` to your project `.frello` directory in your profile patch or `cordis.patch.yml`, then restart the DSH web lane.

## HTTP API

All routes sit behind the host lane's authentication guard (`connection.requestRejection`).

* **`GET /dsh-frello/v1/health`** — runs `frello doctor --json` and returns plugin health.
* **`GET /dsh-frello/v1/status`** — runs `frello status --json` and returns node counts & token usage.
* **`GET /dsh-frello/v1/queue?role=planner|worker|verifier&limit=20`** — lists ready tasks (`worker`) or forming intents (`planner`). Rejects unknown roles with `400`.
* **`POST /dsh-frello/v1/seed`** — creates a new node:
  * `{ "title": "...", "mode": "cool", "constraints": "...", "budget": 50000 }` → creates a `forming` intent.
  * `{ "title": "...", "mode": "fast" }` → creates a `ready` task directly (`--task`).
* **`POST /dsh-frello/v1/archive`** — archives a node explicitly:
  * `{ "id": "i1", "reason": "ttl_14d_expired" }` → runs `frello abandon`.

## Security Model

* **No shell interpolation:** uses `child_process.execFile(..., { shell: false })`.
* **CLI flag safety:** always passes `--dir <path>` after the subcommand, passes `--constraints=<val>` and `--reason=<val>` using `=`, and rejects leading `-` titles and malformed node IDs.
* **Directory allowlist:** resolves symlinks via `fs.realpathSync` and returns `403` for any target outside `allowedDirs`.
* **Bounded I/O:** enforces `bodyLimit` (default 32 KB, UTF-8 safe `Buffer.concat`), `maxBuffer` (default 256 KB), and `timeoutMs` (default 10 s).

## Running Tests

```bash
cd plugins/dsh-frello
node --test tests/*.test.mjs
```

Set `FRELLO_BIN=/path/to/frello` if `frello` is not in `PATH`.

## Rollback

Remove `@almazom/dsh-frello` from `dsh.profile.bundles` in your DSH profile `package.json` and restart the web lane.

## License

MIT — see the repository root [`LICENSE`](../../LICENSE).
