[English](CHANGELOG.md) &middot; [Русский](CHANGELOG.ru.md) &middot; **中文**

# 更新日志 — frello

## 1.1.3 (2026-12-29) — 实战体验补丁（修正 `ERR_STALE_FENCE` 提示与符号链接/相对 `repo_root`）

**渠道：** stable · **标签：** `v1.1.3`

### 通俗说明
修复实战运行（`frello-expert`）发现的两个 CLI 瑕疵：`ERR_STALE_FENCE` 不再提示不存在的 `--reenter` 参数；相对路径及符号链接仓库根目录不再误报 `ERR_PATH_OUTSIDE_REPO`（指向仓库外的符号链接依然会被拦截）。

### 技术细节
- **错误提示（`src/errors.rs`、`src/frello/errors.py`）：** `ERR_STALE_FENCE` 改为准确命令 `frello claim <id> --actor <same_holder> --ttl 3600`。
- **路径隔离（`src/main.rs`、`src/cas.rs`）：** 在 `.parent()` 之前对 `fdir` 执行 `canonicalize()`，空父目录回退到 `current_dir()`。
- **回归测试（`src/main.rs`）：** 新增 `test_v113_stale_fence_hint_accurate` 与 `test_v113_cas_repo_root_handles_symlink_and_empty_parent`。

### 验证
- [x] `cargo test --release` — 26/26 通过（0.11s），0 警告
- [x] 已构建发布二进制（`1.7M`）并安装至 `~/.local/bin/frello`
- [x] 史诗 `e10_1` 已在 `.frello-v113` 自动封存

---

## 1.1.2 (2026-12-26) — 并发加固（角色白名单、正向状态匹配与 `doctor` 漂移检测）

**渠道：** stable · **标签：** `v1.1.2`

### 通俗说明
修复在真实 6 Worker + 1 Verifier 多进程压测中捕获的 livelock：`claim --role` 严格校验并归一化 `work|worker` 与 `verify|verifier`，`evaluate_state` 改为正向匹配 `= 'work'`，`frello doctor` 独立校验状态漂移与未知 `lease_kind`，并明确记录 `stdout`/`stderr`/退出码约定。

### 技术细节
- **角色校验（`src/leases.rs`）：** 新增 `canonical_lease_kind()`，拒绝未知角色（`ERR_DSL_SYNTAX`），并将 `worker -> work`、`verifier -> verify` 归一化。
- **状态机（`src/db.rs`）：** 将 `lease_kind != 'verify'` 改为正向 `COALESCE(json_extract(payload, '$.args.lease_kind'), 'work') = 'work'`。
- **Doctor（`src/main.rs`）：** 新增 `unknown_lease_kinds` 与 `state_mismatches` 独立核验。
- **输出约定（`docs/{,ru/,zh/}integrations.md`、`--help`）：** 明确记录 `stdout + rc=0` 与 `stderr + rc=1/2`。

### 验证
- [x] `cargo test --release` — 24/24 通过
- [x] 真实多进程并发压测（6 Worker + 1 Verifier）：全部 `sealed`，`frello doctor --json` → `ok: true`
- [x] 意图 `i9`（`v112.e1`–`v112.e4`）已在 `.frello/state.db` 归档封存

---

## 1.1.1 (2026-12-26) — 验证完整性补丁（MCP 证据读取、`ver --auto` 修复与死胡同优先级）

**渠道：** stable · **标签：** `v1.1.1`

### 通俗说明
一次性修复外部代码评审发现的全部 5 个问题：MCP 验证者现在可直接看到提交元数据并通过 `frello_cas_get` 读取证据正文；`ver --auto` 真实读取 `.frello/config.toml` 中的 `allow_autoverify` 且禁止空谓词自动放行；胶囊优先保留死胡同并修正非 ASCII 字符 Token 估算；README 快速上手命令复制粘贴即可跑通。

### 技术细节
- **MCP（`src/mcp.rs`、`src/db.rs`、`src/capsule.rs`）：** `frello_claim` 与 `CAPSULE v1`（`--- PROOF ---`）返回最新提交信息，并新增第 8 个工具 `frello_cas_get`。
- **自动验证（`src/main.rs`、`src/verifier.rs`）：** `read_allow_autoverify()` 解析 `.frello/config.toml`；空谓词不再静默返回 `pass`。
- **胶囊预算（`src/capsule.rs`）：** `--- DEAD PATHS ---` 优先于 `--- DEPS ---` 分配预算；修正 UTF-8/西里尔字符估算偏差。
- **文档（`README*.md`、`docs/{,ru/,zh/}integrations.md`）：** 补齐 `frello sub` 中的 `--actor worker-1`，并明确说明 `--actor` 协作信任边界及 MCP Schema Token 开销。

### 验证
- [x] `cargo test --release` — 23/23 通过（含 5 个针对性回归测试），0 警告
- [x] 在干净临时目录原样跑通 README 快速上手命令
- [x] 意图 `i8`（`v111.e1`–`v111.e5`）已在 `.frello/state.db` 归档封存

---

## 1.1.0 (2026-12-26) — 零依赖 `frello mcp`、macOS/Linux 自动发布与集成指南

**渠道：** stable · **标签：** `v1.1.0`

### 通俗说明
新增内置 **MCP 服务**（`frello mcp`，零新增依赖，stdio JSON-RPC 2.0），Claude Code、Cursor、OpenCode 与 Codex 30 秒即可接入。同时新增 macOS 与 Linux 自动构建发布流程及 `SHA256SUMS.txt`，并提供三语集成文档（`EN` / `RU` / `ZH`）。

### 技术细节
- **MCP（`src/mcp.rs`、`src/main.rs`）：** 暴露 7 个纯粹物理原语工具（`frello_next`、`frello_claim`、`frello_sub`、`frello_ver`、`frello_capsule`、`frello_status`、`frello_dead`）。
- **发布 CI（`.github/workflows/release.yml`）：** 推送 `v*` 标签时自动构建 `aarch64-apple-darwin` 与 `x86_64-unknown-linux-gnu` 并附带 `SHA256SUMS.txt`。
- **文档（`docs/integrations.md`、`docs/ru/`、`docs/zh/`）：** 30 秒快速接入片段。

### 验证清单
- [x] `cargo test --release` — 18/18 通过（含 `test_v11_mcp_full_lifecycle`），零警告
- [x] 独立 `/tmp` 工作区真实 stdio JSON-RPC 多 Agent 演练通过（2 Worker + 1 Verifier）
- [x] `i7` 下全部 4 个任务（`v11.e1`–`v11.e4`）已在 `frello` 内闭环（`sealed=5`）

### 已知限制
- `frello mcp` 通过 `stdio` 服务单一本地 `.frello/state.db`（刻意不包含 HTTP/SSE 传输层）。

---

## 1.0.0 (2026-12-26) — Rust 正式稳定版、frello for agents 品牌升级与统一珊瑚色吉祥物

**渠道：** stable · **标签：** `v1.0.0`

### 通俗说明
**`frello for agents` `v1.0.0`** 首个正式稳定版（单文件 Rust 引擎 `1.6 MB`，冷启动 `~2.6 ms`）。包含 Kimi 3.1 Pro 全部 10 项 P0 修复、后人类 Unix 原语（`events --since-seq`、`cas put/get`、`disjoint_actors`、`predicate_hash`）、KV 缓存友好的 `CAPSULE v1` 与 `@UTC` 锚点、完整三语文档（`EN` / `RU` / `ZH`）、定稿方案 A 阶梯列 Logo，以及全站统一珊瑚红（`#E86A68`）独眼怪吉祥物插图。

### 技术细节
- **引擎（`src/*.rs`）：** 由 `1.0.0-alpha.3` 晋升为 `1.0.0`（含 `--- PARENT ---` 后的 `--- STATE ---` 分隔符）。
- **品牌与文档：** 仓库更名为 `almazom/frello-for-agents`，定稿方案 A `ll` 阶梯 SVG Logo（浅/深色），全部 6 张 `cyclops-*` 插图统一为珊瑚红 `#E86A68`，根目录与 `docs/` 实现 100% 三语同步。

### 验证清单
- [x] `cargo test --release` — 17/17 通过（零警告）
- [x] `cargo build --release` — `1.6 MB` 单文件二进制（`aarch64-apple-darwin`）
- [x] 24/24 Markdown 文件校验通过（0 死链）

### 已知限制
- 本次附带的预编译二进制面向 `aarch64-apple-darwin`；Linux 可通过 `cargo build --release` 从源码构建。

---

## 1.0.0-alpha.3 (2026-12-26) — KV 缓存友好的 CAPSULE v1 前缀、@UTC 锚点与精简 Agent 语体

**渠道：** alpha · **构建号：** 3 · **标签：** `v1.0.0-alpha.3`

### 通俗说明
基于 **`posthuman-linguist-expert`** 的 3 轮评审，`CAPSULE v1` 现在将静态任务字段前置（极大提升 KV-cache 命中率），将租约过期时间改为绝对 UTC 锚点 `@MM-DDTHH:MMZ`（替代 `+14m`），并将 `X:dead(...)` 内部分隔符改为 `:` 以消除与 `->` 的冲突。同时，配套的 `agent-communication-style` 技能从 `252` 行（`17.4 KB`）精简至 `49` 行（`2.8 KB`，每次加载**节省 `83.7%` 上下文**），完整旧版已安全归档。

### 技术细节
- **CAPSULE v1（`src/capsule.rs`、`src/db.rs`、`docs/capsule-dsl.md`）：** `KNOWN:` 前缀（`N: K: G: P: C: KTEST: PARENT`）置于 `DELTA:` 尾部（`S: L: B: DEPS DEAD PATHS`）之前，`(est: N tok)` 移至末尾；新增零依赖 `format_utc_anchor(ms)`；`X:dead(approach: reason@sha:8hex)`。
- **测试（`src/main.rs`）：** 新增 `test_a3_capsule_known_prefix_stable_and_utc_anchor`，验证租约获取前后静态前缀字节级完全一致。

### 验证清单
- [x] `cargo test --release` — 17/17 通过（零警告）
- [x] `i6` 下全部 3 个任务（`l1.frello`、`l1.skills`、`l1.rel`）已在 `frello` 内完成闭环（`sealed=4`）

### 已知限制
- `alpha.3` 构建目前面向 `aarch64-apple-darwin`；下一步计划为 Linux 交叉编译并推进至 `beta.1`。

---

## 1.0.0-alpha.2 (2026-12-26) — 后人类 Unix 原语与核心去约束化

**渠道：** alpha · **构建号：** 2 · **标签：** `v1.0.0-alpha.2`

### 通俗说明
移除了 `frello` 核心中残留的人类流程束缚，并加入干净的 Unix 原语：空任务不再默认强加人工 `judge("verified")`，任何角色都不能绕过验证租约检查（`runner`），外部工具（`code-review`、`auto-commit`、记忆库）可通过 `events --since-seq` 与 `cas put/get` 在核心外自由组合。

### 技术细节
- **清理泄露（`planner.rs`、`leases.rs`、`db.rs`）：** 移除 `seed_node()` 的 `judge("verified")` 默认值；史诗节点缺失 `kill_test` 不再硬阻塞；`ask_human` 接受任意非空分类；移除 `actor_role == "runner"` 绕过逻辑与 `outbox` 中的硬编码英文 `pulse_lines`。
- **Unix 原语（`main.rs`）：** 新增 `frello events --since-seq <N> [--op <csv>] [--limit <M>]`（升序 NDJSON）、`frello cas put` / `frello cas get <sha256>`、`claim --max-tok`、`sub` 完整 64 位 `sha256` 及统一 `--json` 输出。
- **纯粹不变量（`leases.rs`、`verifier.rs`）：** `disjoint_actors` 无角色豁免、每次 `verify` 记录 `predicate_hash`、`--base-ref <rev>` 与可选 `--commit-sha <sha>`。

### 验证清单
- [x] `cargo test --release` — 16/16 通过（零警告）
- [x] `i5` 下全部 4 个任务（`a2.e1`–`a2.e4`）已在 `frello` 内闭环（`sealed=5`）

---

## 1.0.0-alpha.1 (2026-12-26) — 单文件 Rust 引擎与 Kimi 3.1 Pro 全部 10 项 P0 修复

**渠道：** alpha · **构建号：** 1 · **标签：** `v1.0.0-alpha.1`

### 通俗说明
单文件 Rust 引擎首个 Alpha 版本（`1.6 MB`，冷启动 `~2.6 ms`，对比 Python `~34 ms`）。完整修复了外部 Kimi 3.1 Pro 审计发现的全部 **10 项 P0 严重问题**。

### 验证清单
- [x] `cargo test --release` — 13/13 通过（含全部 10 项 Kimi 回归测试与 20 线程并发抢占测试），零警告
- [x] 与 Python `v0.1.3` 线上数据库 100% 兼容

---

## 0.1.3 (2026-12-26) — 租约归属校验、stdin 限流与 CI 增强

**渠道：** stable · **标签：** `v0.1.3`

### 通俗说明
在 `v0.1.2` 审计后加固 Python 参考实现：限制 `sub --file -` 读取上限、禁止他人续约或释放租约、`diff<NL` 计入未跟踪文件、新增 `--idemp` 并将基准测试接入 CI。

### 验证清单
- [x] `python3 -m unittest discover -s tests -v` — 23/23 通过

---

## 0.1.2 (2026-12-26) — 回放完整性与验证锁

**渠道：** stable · **标签：** `v0.1.2`

### 通俗说明
确保 `seed --task` 写入事件日志、符号链接校验前置到 `resolve()`、新增 `supersede` 与 `abandon` 命令以及按子树统计的 `status <id>`。

---

## 0.1.1 (2026-12-26) — P0 加固、自动封板与可复现基准测试

**渠道：** stable · **标签：** `v0.1.1`

### 通俗说明
修复首次审计的全部 10 项 P0 问题，支持史诗/意图自动封板，并提供无需外部密钥的可复现基准测试（Token 节省 `17.0×`）。

---

## 0.1.0 (2026-12-26) — 首个公开版本

**渠道：** stable · **标签：** `v0.1.0`

### 通俗说明
`frello` 首个公开发布版本——专为 AI Agent 打造的超轻量任务追踪器。
