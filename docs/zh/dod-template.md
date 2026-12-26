[English](../dod-template.md) &middot; [Русский](../ru/dod-template.md) &middot; **中文**

# 严格完成定义（DoD）模板

`frello` 中推荐的任务结构：

1. **目标（`goal`，<= 120 字符）：** 一个具体、可验证的结果。
2. **谓词（`predicate`，<= 240 字符）：** 使用 `;` 分隔的机器可检查 `done_when` 条件：
   - `cmd(["python3","-m","unittest"])==0`（严格 `argv`，禁止 `shell=True`）
   - `exists("path/to/file")`（限制在仓库根目录内）
   - `diff<120L`（统计 `git diff --numstat` 与未跟踪文件）
   - `all_children_sealed`
   - `judge("简短评分标准")` *（可选）*
3. **约束（`constraints`，<= 160 字符）：** 不可破坏的边界（例如 `no_schema_change`）。
4. **终止测试（`kill_test`，<= 160 字符）：** 可选，用于定义何时放弃该分支。
5. **证据与独立验证：** 通过 `frello sub` 提交 SHA-256 证据，由另一 Actor 通过 `frello ver --pass --fence <vf> --submit-seq <seq>` 验证。
