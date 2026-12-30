<p align="center">
  <a href="README.md">English</a> &middot; <a href="README.ru.md">Русский</a> &middot; <strong>中文</strong>
</p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/frello-logo-dark.svg" />
    <source media="(prefers-color-scheme: light)" srcset="assets/frello-logo-light.svg" />
    <img src="assets/frello-logo-light.svg" alt="frello for agents" width="380" />
  </picture>
</p>

<p align="center">
  <strong>为人类不再查看看板的世界而设计的任务追踪器。</strong>
</p>

<p align="center">
  <a href="https://github.com/almazom/frello-for-agents/releases/tag/v1.1.3"><img src="https://img.shields.io/badge/v1.1.3-0d5cab?style=flat-square" alt="v1.1.3" /></a>
  <img src="https://img.shields.io/badge/rust-1.6%20MB-141413?style=flat-square" alt="Rust 1.6 MB" />
  <img src="https://img.shields.io/badge/start-2.6%20ms-0d5cab?style=flat-square" alt="2.6 ms cold start" />
  <img src="https://img.shields.io/badge/MIT-141413?style=flat-square" alt="MIT" />
</p>

---

### 问题

Trello、Jira 和 GitHub Issues 都是为人眼设计的。

当 AI Agent 使用它们时，大部分上下文都浪费在阅读看板噪音上，容易忘记已经失败过的方案，并会在没有证据的情况下关闭任务。

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/cyclops-story-dark.jpg" />
    <source media="(prefers-color-scheme: light)" srcset="assets/cyclops-story-light.jpg" />
    <img src="assets/cyclops-story-light.jpg" alt="用一块证明瓷砖代替堆积如山的卡片" width="760" />
  </picture>
</p>

---

### 理念

丢下一句话，然后离开。

Agent 自行规划任务、获取短期租约、提交证明并互相验证。只有真正需要人类做决策时，才会通知你。

```text
  你: "添加离线同步功能"
   │
   ▼
  frello ──► plan ──► lease ──► proof ──► verify ──► done
```

---

### 实测数据

基于官方 Trello REST JSON 载荷的可复现基准测试（`python3 benchmarks/suite.py`）。

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/cyclops-proof-zh-dark.jpg" />
    <source media="(prefers-color-scheme: light)" srcset="assets/cyclops-proof-zh-light.jpg" />
    <img src="assets/cyclops-proof-zh-light.jpg" alt="17.0× 更少 Token · 7.79 ms 对比 30,035 REST JSON Token" width="760" />
  </picture>
</p>

<p align="center"><em>只读一块瓷砖，其余二十四块原封不动。</em></p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/scale-benchmarks-zh-dark.svg" />
    <source media="(prefers-color-scheme: light)" srcset="assets/scale-benchmarks-zh.svg" />
    <img src="assets/scale-benchmarks-zh.svg" alt="Token 效率对比：官方 REST JSON 与 frello" width="760" />
  </picture>
</p>

- **减少 17.0× Token**（25 个任务 / 5 个史诗依赖图：`1,770` 对比 `30,035` Token，耗时 `7.79 ms`）
- **减少 6.0× Token**（3 任务试点：`201` 对比 `1,200` Token，耗时 `1.21 ms`）
- **缩减 1.8× 体积**（单次读取：`126` 对比 `225` Token）

---

### 四条铁律

- **无需通读看板。** Agent 只拉取约 90–130 Token 的精简胶囊，只包含关键信息。
- **禁止自审自关。** 一个 Agent 提交 SHA-256 证据，另一个独立 Agent 负责验证。*（信任边界：`--actor` 是协作式标识字符串，用于防止误自审和编排器缺陷，而非对抗式身份认证；严格的 Agent 隔离由外部编排框架负责。）*
- **死胡同持久可见。** 失败路径会被记录下来，避免下一个 Agent 重复踩坑。
- **零外部绑定。** 单个本地 SQLite 文件，零云端依赖，零第三方运行时包。

---

### 10 秒上手

从 [Releases](https://github.com/almazom/frello-for-agents/releases/tag/v1.1.3) 下载 **Rust `v1.1.3`** 单文件二进制（`1.7 MB`，冷启动 `2.6 ms`），或通过 Cargo 安装：

```bash
cargo install --git https://github.com/almazom/frello-for-agents
frello init
frello seed --task "add offline WAL queue without losing data"
```

然后让任意 Agent 自动执行（将 `fence` 与 `seq` 替换为 `claim` / `sub` 的实际输出）：

```bash
frello next --ids
frello claim t1 --actor worker-1
echo "tests ok" > proof.log
frello sub t1 --actor worker-1 --fence 1 --file proof.log --summary "tests pass"
frello claim t1 --actor verifier-1 --role verify
frello ver t1 --actor verifier-1 --pass --fence 2 --submit-seq 3
frello status
```

---

### 插件生态

核心保持为精简的单文件二进制。各运行框架（harness）的原生集成以独立插件形式维护在 [`plugins/zh/`](plugins/zh/README.md)。

- **[`dsh-frello`](plugins/dsh-frello/README.md)** — 首个官方插件，专为 **DeepSeek Harness (DSH)** 打造。提供受保护的本地 HTTP 接口（`/dsh-frello/v1/*`），内置鉴权网关、严格路径白名单与 `execFile` 隔离。

---

### 深入了解

- [架构与 SQLite](docs/zh/architecture.md)
- [集成指南与 MCP（`frello mcp`）](docs/zh/integrations.md)
- [Agent 技能（`frello-expert`、`f2i`）](skills/zh/README.md)
- [插件生态（`dsh-frello` DeepSeek Harness 插件）](plugins/zh/README.md)
- [Capsule DSL 与 JSONL IR](docs/zh/capsule-dsl.md)
- [严格 DoD 模板](docs/zh/dod-template.md)
- [动画分镜](docs/zh/animation-storyboard.md)
- [版本策略](VERSIONING.zh.md) &middot; [更新日志](CHANGELOG.zh.md) &middot; [贡献指南](CONTRIBUTING.zh.md) &middot; [MIT 许可证](LICENSE)

<p align="center"><em>无证据，不盖章。</em></p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/cyclops-colophon-dark.jpg" />
    <source media="(prefers-color-scheme: light)" srcset="assets/cyclops-colophon-light.jpg" />
    <img src="assets/cyclops-colophon-light.jpg" alt="Sealed" width="420" />
  </picture>
</p>
