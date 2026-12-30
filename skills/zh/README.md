[English](../README.md) &middot; [Русский](../ru/README.md) &middot; **中文**

# Agent 技能目录（`skills/`）

**`frello for agents`** 的官方公开 Agent Skills 目录（`SKILL.md` 标准）。按照开源规范，所有 `SKILL.md` 正文均**严格使用英文**，以确保在各类 AI 运行框架（Claude Code、OpenCode、Codex、Cursor、Kimi）中保持最佳检索与执行一致性。

## 可用技能

- **[`frello-expert`](../frello-expert/SKILL.md)** *（EN）* — 经 `frello v1.1.3` 实测验证的操作手册：CLI 与 JSONL IR 语法、节点生命周期与自动封存、独立验证规则、`CAPSULE v1` 格式、`frello mcp`、错误码及三波次连续执行流程。
- **[`f2i`](../f2i/SKILL.md)** *（EN）* — **Frello-to-Implementation** 连续交付流水线：三波次拆解与增强、12 段式任务卡与可证伪 DoD（[模板](../f2i/references/frello-card-reference-template.md)）、逐史诗推进、每史诗及最终全系统对抗式评审。

## 安装

将 `skills/frello-expert` 软链接或复制到你的 Agent Skills 目录：

```bash
ln -s /path/to/frello-for-agents/skills/frello-expert ~/.agents/skills/frello-expert
```
