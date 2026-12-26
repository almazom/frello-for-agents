**English** &middot; [Русский](CONTRIBUTING.ru.md) &middot; [中文](CONTRIBUTING.zh.md)

# Contributing to frello

Thank you for your interest in **frello**!

## Principles
1. **Zero external runtime dependencies:** Core `frello` must run on Python >= 3.11 standard library only.
2. **Token economy first:** Never add verbose prose to `CAPSULE v1` output or CLI `stdout`.
3. **Deterministic tests:** All changes must pass the full suite with no skipped or relaxed assertions.

## Development Setup

```bash
git clone <repo-url>
cd frello
python3 -m unittest discover -s tests -v
python3 benchmarks/token_savings.py
python3 benchmarks/suite.py
```

## Pull Request Checklist
- [ ] All tests pass (`python3 -m unittest discover -s tests -v`)
- [ ] No new third-party dependencies in `pyproject.toml`
- [ ] Any new `ERR_*` code is registered in `src/frello/errors.py`
