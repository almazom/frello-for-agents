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
  <a href="https://github.com/almazom/frello/releases/tag/v0.1.0"><img src="https://img.shields.io/badge/v0.1.0-0d5cab?style=flat-square" alt="v0.1.0" /></a>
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

Same tasks. Same strict Definition of Done.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/scale-benchmarks-dark.svg" />
    <source media="(prefers-color-scheme: light)" srcset="assets/scale-benchmarks.svg" />
    <img src="assets/scale-benchmarks.svg" alt="Token and Latency Comparison: Human Tracker vs frello" width="100%" />
  </picture>
</p>

- **12.8× fewer tokens** vs live Trello (`898` vs `11,470`)
- **20.5× faster** (`0.54s` vs `11.1s`)
- **11.9× fewer tokens** across a 25-task graph (`7.3 ms` in-process)

---

### Four rules

- **No board to read.** Agents pull a tiny ~140-token capsule with only what matters.
- **No self-closing.** One agent submits SHA-256 proof. Another agent verifies it.
- **Dead ends stay visible.** Failed approaches are logged so the next agent never repeats them.
- **Zero lock-in.** One local SQLite file. Zero cloud. Zero external packages.

---

### Try it in 10 seconds

```bash
uv tool install frello
frello init
frello seed "add offline WAL queue without losing data"
```

Then let any agent run:

```bash
frello next --ids
frello claim <id> --actor worker-1
frello sub <id> --fence 1 --file proof.log --summary "tests pass"
frello ver <id> --actor verifier-1 --pass
```

---

### Go deeper

- [Architecture & SQLite](architecture/data-model-and-sqlite.md)
- [Capsule DSL & Benchmarks](architecture/token-economy-and-dsl.md)
- [Strict DoD Template](templates/task-card-template.md)
- [Versioning](VERSIONING.md) &middot; [Changelog](CHANGELOG.md) &middot; [Contributing](CONTRIBUTING.md) &middot; [MIT License](LICENSE)
