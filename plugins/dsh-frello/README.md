# `@almazom/dsh-frello` — DeepSeek Harness Plugin

Official **first plugin** for **`frello for agents`** (`v1.1.2+`), exposing a hardened local HTTP seam inside **DeepSeek Harness (DSH)** over your repository's `.frello/` SQLite WAL database.

## Routes
- `GET /dsh-frello/v1/health` — plugin status + independent `frello doctor` report
- `GET /dsh-frello/v1/status` — node state counts & token usage
- `GET /dsh-frello/v1/queue?role=planner|worker|verifier&limit=20` — ready candidates
- `POST /dsh-frello/v1/seed` — `{ title, mode: 'cool' | 'fast', constraints?, budget? }`
- `POST /dsh-frello/v1/archive` — `{ id, reason? }`

## Security invariants
- Uses `execFile(..., { shell: false })` — zero shell interpolation.
- Strict `realpath` allowlist on `allowedDirs` (path traversal returns HTTP `403`).
- Strict `node_id`, `role`, `mode`, and body-size validation (`400` / `405`).
- Auth-gated via DSH `ctx.connection.requestRejection` (unauthenticated requests return `401`).
- Verified against DSH `0.3.0-rc.3` (`ctx.effect(() => ctx.webServer.register(...))`).

## Install in a DSH Profile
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

Then edit `plugins/dsh-frello/cordis.patch.yml` to set your `defaultDir`, `allowedDirs`, and `frelloBin` (default: `frello`), run `pnpm install`, and restart your DSH lane.

## Tests
```bash
node --test tests/*.test.mjs
```
