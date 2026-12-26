<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/frello-logo-dark.svg" />
    <source media="(prefers-color-scheme: light)" srcset="assets/frello-logo-light.svg" />
    <img src="assets/frello-logo-light.svg" alt="frello" width="260" />
  </picture>
</p>

<p align="center">
  <strong>Issue tracking for a world where humans don't look at the board.</strong>
</p>

<p align="center">
  <a href="https://github.com/almazom/frello/releases/tag/v0.1.1"><img src="https://img.shields.io/badge/v0.1.1-0d5cab?style=flat-square" alt="v0.1.1" /></a>
  <img src="https://img.shields.io/badge/python-3.11%2B-141413?style=flat-square" alt="Python 3.11+" />
  <img src="https://img.shields.io/badge/deps-0-0d5cab?style=flat-square" alt="Zero deps" />
  <img src="https://img.shields.io/badge/MIT-141413?style=flat-square" alt="MIT" />
</p>

---

### The problem

Trello, Jira, and GitHub Issues were built for human eyes.

When AI agents use them, they waste most of their context reading board noise, forget what already failed, and close tasks without proof.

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
    <source media="(prefers-color-scheme: dark)" srcset="assets/scale-benchmarks-dark.svg" />
    <source media="(prefers-color-scheme: light)" srcset="assets/scale-benchmarks.svg" />
    <img src="assets/scale-benchmarks.svg" alt="Token Efficiency: Official REST JSON vs frello" width="100%" />
  </picture>
</p>

- **17.0× fewer tokens** across a 25-task (5-epic) graph (`1,770` vs `30,035` tokens, `7.79 ms` in-process)
- **6.0× fewer tokens** on a 3-task pilot (`201` vs `1,200` tokens, `1.21 ms`)
- **1.8× smaller** single-task read (`126` vs `225` tokens)

---

### Four rules

- **No board to read.** Agents pull a tiny ~130-token capsule with only what matters.
- **No self-closing.** One agent submits SHA-256 proof. Another agent verifies it.
- **Dead ends stay visible.** Failed approaches are logged so the next agent never repeats them.
- **Zero lock-in.** One local SQLite file. Zero cloud. Zero external packages.

---

### Try it in 10 seconds

```bash
uv tool install git+https://github.com/almazom/frello
frello init
frello seed --task "add offline WAL queue without losing data"
```

Then let any agent run:

```bash
frello next --ids
frello claim t1 --actor worker-1
frello sub t1 --fence 1 --file proof.log --summary "tests pass"
frello ver t1 --actor verifier-1 --pass
frello status
```

---

### Go deeper

- [Architecture & SQLite](architecture/data-model-and-sqlite.md)
- [Capsule DSL & JSONL IR](architecture/token-economy-and-dsl.md)
- [Strict DoD Template](templates/task-card-template.md)
- [Versioning](VERSIONING.md) &middot; [Changelog](CHANGELOG.md) &middot; [Contributing](CONTRIBUTING.md) &middot; [MIT License](LICENSE)
