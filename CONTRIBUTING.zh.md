[English](CONTRIBUTING.md) &middot; [Русский](CONTRIBUTING.ru.md) &middot; **中文**

# 贡献指南 — frello

感谢你关注并参与 **frello**！

## 核心原则
1. **极简依赖：** Rust 核心编译为单个二进制文件（`rusqlite bundled`）；Python 参考实现仅依赖 `>= 3.11` 标准库。
2. **Token 经济优先：** 切勿在 `CAPSULE v1` 输出或 CLI `stdout` 中添加冗余自然语言。
3. **确定性测试：** 所有更改必须通过完整测试套件，不允许跳过或弱化断言。
4. **物理法则，而非手铐：** 不要在核心中硬编码人类工作流仪式，详见 [docs/architecture.md](docs/architecture.md)。

## 本地开发环境

```bash
git clone https://github.com/almazom/frello-for-agents
cd frello-for-agents
cargo test --release
python3 -m unittest discover -s tests -v
python3 benchmarks/suite.py
```

## Pull Request 检查清单
- [ ] `cargo test --release` 零警告通过
- [ ] `python3 -m unittest discover -s tests -v` 全部通过
- [ ] 新增的 `ERR_*` 错误码已注册到 `src/errors.rs`
- [ ] 文档已同步更新三语版本（`EN` / `RU` / `ZH`）
