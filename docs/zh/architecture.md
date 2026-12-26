[English](../architecture.md) &middot; [Русский](../ru/architecture.md) &middot; **中文**

# 架构设计

`frello` 是基于 **SQLite WAL + FTS5** 与 **SHA-256 内容寻址存储（CAS）** 构建的本地优先、后人类任务追踪器。

## 设计边界 — 物理法则，而非手铐

`frello` 只强制执行**不可逆的不变量**，绝不规定 Agent 必须*如何*思考或工作。强大的 Agent 必须在环境中保持自由；人类仪式感不应把追踪器变成牢笼。

**属于 `frello` 核心（物理法则）：**
- 租约、fencing token、DAG 依赖、传递式 `stale` 失效与只追加事件回放。
- 真实的 SHA-256 CAS 证据校验与独立验证分离（`worker != verifier`）。
- 可选的 `outbox` 钩子与 `required_caps`，让外部工具在不耦合的前提下观察状态转换。

**明确排除在 `frello` 核心之外（人类/框架习惯）：**
- 固定多列看板流程（例如强制 `review -> simplify -> commit`）。
- 与特定记忆系统、评审 CLI 或 `git commit/push` 风格的硬编码绑定。
- 协议内的推理模板、表情符号或冗长自然语言。
- 超出 `taste`、`money`、`irreversible` 三个真实边界的人工审批门禁。

外部技能（`code-review`、`code-simplifier`、`auto-commit`、记忆检索）作为独立 Agent 或 `outbox` 钩子在核心*之外*运行。

## 核心不变量

1. **无证据，不完成：** 任务只有提交真实 SHA-256 证据到 `.frello/cas/` 后才能进入 `verifying`。
2. **独立验证：** 提交证据的 Actor 不能验证自己的提交（`ERR_SELF_VERIFY_FORBIDDEN`）。
3. **计算型状态：** 状态（`forming`、`ready`、`claimed`、`blocked`、`verifying`、`sealed`、`stale`、`abandoned`、`superseded`、`archived`）完全由 `events` 日志推导。
4. **Fencing-token 租约：** 每次 `claim` 从 `sequences('fence')` 发放单调递增令牌，拒绝过期写入（`ERR_STALE_FENCE`）。
5. **传递式 `stale` 级联：** 依赖或判定变更会自动将下游节点标记为 `stale`。

## 存储结构

- `.frello/state.db` — SQLite WAL 数据库（`nodes`、`edges`、`leases`、`events`、`cas_blobs`、`evidence`、`idempotency_keys`、`dead_paths`、`outbox`、`FTS5` 索引）。
- `.frello/cas/` — 去重后的 SHA-256 二进制块（配额限制、仓库根目录沙箱、归档节点墓碑清理）。
- `.frello/config.toml` — 本地配置与可选钩子。
