[English](../README.md) &middot; [Русский](../ru/README.md) &middot; **中文**

# frello 插件生态

**`frello for agents`** 的官方插件目录。核心保持为精简零依赖的 Rust 单文件二进制（`1.7 MB`），各运行框架（harness）的原生集成以独立插件形式维护于此。

## 已发布插件

- **[`dsh-frello`](../dsh-frello/README.md)** — **DeepSeek Harness (DSH)** 官方插件（`@almazom/dsh-frello`）。提供受保护的 `/dsh-frello/v1/*` HTTP 接口（`health`、`status`、`queue`、`seed`、`archive`），具备严格路径白名单、鉴权网关与 `execFile` 隔离。已在 DSH `0.3.0-rc.3` 实测通过。

## 贡献新插件
请将插件独立置于 `plugins/<harness>-frello/` 下：禁止硬编码个人路径或密钥，附带自动化测试与简洁的 `README.md`（安装与回滚说明）。

stdio MCP 接入指南（Claude Code / Cursor / OpenCode / Codex）请见 [`docs/zh/integrations.md`](../../docs/zh/integrations.md)。
