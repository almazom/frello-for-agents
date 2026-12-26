[English](VERSIONING.md) &middot; [Русский](VERSIONING.ru.md) &middot; **中文**

# 版本控制策略 — frello

`frello` 采用 **SemVer + 发布渠道** 版本方案：

```text
major.minor.patch[-channel.build]
```

- **major** — 破坏性变更（JSONL IR 模式、`CAPSULE v1` 契约或 SQLite 事件格式变更）。
- **minor** — 向后兼容的新功能（新 CLI 命令、适配器、MCP 模式）。
- **patch** — 缺陷修复与性能优化。
- **channel** — `alpha` | `beta` | `rc` | *（空 = 稳定版 stable）*。

## 分支与渠道演进

```text
alpha.1 -> alpha.2 -> beta.1 -> rc.1 -> release（例如 1.0.0）
```

- **`alpha`** — 活跃开发阶段，允许破坏性实验。
- **`beta`** — 功能完整，用于收集真实 Agent 反馈与排查问题。
- **`rc`** — 发布候选版本，打标签前的最终 CI 与安全验收。
- **stable** — 无后缀的正式 GitHub Release（`vX.Y.Z`）。

## 规则

1. 每次发布必须同步更新 `Cargo.toml`（Rust 引擎）、`pyproject.toml`、`src/frello/__init__.py`（Python 参考实现）以及 **三语更新日志（`EN` / `RU` / `ZH`）**。
2. 每条更新日志必须包含 **通俗说明**、**技术细节**、**验证清单** 和 **已知限制**。
3. 公开版本发布前必须通过密钥与隐私扫描。
