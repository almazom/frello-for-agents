<p align="center">
  <strong>English</strong> &middot; <a href="README.ru.md">Русский</a> &middot; <a href="README.zh.md">中文</a>
</p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/frello-logo-dark.svg" />
    <source media="(prefers-color-scheme: light)" srcset="assets/frello-logo-light.svg" />
    <img src="assets/frello-logo-light.svg" alt="frello for agents" width="380" />
  </picture>
</p>

<p align="center">
  <strong>Issue tracking for a world where humans don't look at the board.</strong>
</p>

<p align="center">
  <a href="https://github.com/almazom/frello-for-agents/releases/tag/v1.1.2"><img src="https://img.shields.io/badge/v1.1.2-0d5cab?style=flat-square" alt="v1.1.2" /></a>
  <img src="https://img.shields.io/badge/rust-1.6%20MB-141413?style=flat-square" alt="Rust 1.6 MB" />
  <img src="https://img.shields.io/badge/start-2.6%20ms-0d5cab?style=flat-square" alt="2.6 ms cold start" />
  <img src="https://img.shields.io/badge/MIT-141413?style=flat-square" alt="MIT" />
</p>

---

### The problem

Trello, Jira, and GitHub Issues were built for human eyes.

When AI agents use them, they waste most of their context reading board noise, forget what already failed, and close tasks without proof.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/cyclops-story-dark.jpg" />
    <source media="(prefers-color-scheme: light)" srcset="assets/cyclops-story-light.jpg" />
    <img src="assets/cyclops-story-light.jpg" alt="One proof tile instead of a towering board" width="760" />
  </picture>
</p>

---

### The idea

Drop one sentence. Walk away.

Agents plan the work, take short leases, prove their results, and check each other's work. A human only hears back when a real choice is needed.

```text
  you: "add offline sync"
   │
   ▼
  frello ──► plan ──► lease ──► proof ──► verify ──► done
```

---

### The proof

Reproducible benchmarks against official Trello REST JSON payloads (`python3 benchmarks/suite.py`).

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/cyclops-proof-dark.jpg" />
    <source media="(prefers-color-scheme: light)" srcset="assets/cyclops-proof-light.jpg" />
    <img src="assets/cyclops-proof-light.jpg" alt="17.0x fewer tokens · 7.79 ms vs 30,035 REST JSON tokens" width="760" />
  </picture>
</p>

<p align="center"><em>One tile read. Twenty-four left untouched.</em></p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/scale-benchmarks-dark.svg" />
    <source media="(prefers-color-scheme: light)" srcset="assets/scale-benchmarks.svg" />
    <img src="assets/scale-benchmarks.svg" alt="Token Efficiency: Official REST JSON vs frello" width="760" />
  </picture>
</p>

- **17.0× fewer tokens** across a 25-task (5-epic) graph (`1,770` vs `30,035` tokens, `7.79 ms` in-process)
- **6.0× fewer tokens** on a 3-task pilot (`201` vs `1,200` tokens, `1.21 ms`)
- **1.8× smaller** single-task read (`126` vs `225` tokens)

---

### Four rules

- **No board to read.** Agents pull a tiny ~130-token capsule with only what matters.
- **No self-closing.** One agent submits SHA-256 proof. Another agent verifies it. *(Cooperative trust boundary: `--actor` is a string identifier designed to catch accidental self-verification and orchestrator bugs, not adversarial spoofing — strict actor isolation belongs to the outer harness.)*
- **Dead ends stay visible.** Failed approaches are logged so the next agent never repeats them.
- **Zero lock-in.** One local SQLite file. Zero cloud. Zero external packages.

---

### Try it in 10 seconds

Install the **Rust `v1.1.2`** single binary (`1.7 MB`, `2.6 ms` start) from [Releases](https://github.com/almazom/frello-for-agents/releases/tag/v1.1.2) or build with Cargo:

```bash
cargo install --git https://github.com/almazom/frello-for-agents
frello init
frello seed --task "add offline WAL queue without losing data"
```

Then let any agent run (pass the `fence` and `seq` printed by `claim` / `sub`):

```bash
frello next --ids
frello claim t1 --actor worker-1
echo "tests ok" > proof.log
frello sub t1 --actor worker-1 --fence 1 --file proof.log --summary "tests pass"
frello claim t1 --actor verifier-1 --role verify
frello ver t1 --actor verifier-1 --pass --fence 2 --submit-seq 3
frello status
```

*(Legacy Python 3.11+ reference `0.1.3`: `uv tool install git+https://github.com/almazom/frello-for-agents`)*

---

### Optional shared PostgreSQL server

For agents on different machines, the separately built [cassette server](server/README.md)
offers project-scoped MCP tools over HTTP with leases, evidence and independent
review. It uses its own database and tool names. The local CLI still uses SQLite.

### Plugins

The core stays a tiny single binary. Harness integrations live as standalone plugins under [`plugins/`](plugins/README.md).

- **[`dsh-frello`](plugins/dsh-frello/README.md)** — first official plugin, built for **DeepSeek Harness (DSH)**. Adds a hardened local HTTP seam (`/dsh-frello/v1/*`) with auth gating, strict directory allowlist, and `execFile` isolation.

---

### Go deeper

- [Architecture & SQLite](docs/architecture.md)
- [Integrations & MCP (`frello mcp`)](docs/integrations.md)
- [Plugins (`dsh-frello` for DeepSeek Harness)](plugins/README.md)
- [Capsule DSL & JSONL IR](docs/capsule-dsl.md)
- [Strict DoD Template](docs/dod-template.md)
- [Animation Storyboard](docs/animation-storyboard.md)
- [Versioning](VERSIONING.md) &middot; [Changelog](CHANGELOG.md) &middot; [Contributing](CONTRIBUTING.md) &middot; [MIT License](LICENSE)

<p align="center"><em>No proof, no seal.</em></p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/cyclops-colophon-dark.jpg" />
    <source media="(prefers-color-scheme: light)" srcset="assets/cyclops-colophon-light.jpg" />
    <img src="assets/cyclops-colophon-light.jpg" alt="Sealed" width="420" />
  </picture>
</p>
