[English](CONTRIBUTING.md) &middot; **Русский** &middot; [中文](CONTRIBUTING.zh.md)

# Участие в разработке frello

Спасибо за интерес к **frello**!

## Принципы
1. **Минимум зависимостей:** ядро на Rust собирается в один бинарь (`rusqlite bundled`); Python-эталон работает только на stdlib `>= 3.11`.
2. **Экономия токенов прежде всего:** не добавляйте многословный текст в `CAPSULE v1` или `stdout` CLI.
3. **Детерминированные тесты:** все изменения должны проходить полный набор тестов без пропусков.
4. **Физика, а не наручники:** не встраивайте в ядро жёсткие человеческие ритуалы — см. [docs/architecture.md](docs/architecture.md).

## Настройка окружения

```bash
git clone https://github.com/almazom/frello-for-agents
cd frello-for-agents
cargo test --release
python3 -m unittest discover -s tests -v
python3 benchmarks/suite.py
```

## Чек-лист Pull Request
- [ ] `cargo test --release` проходит без предупреждений
- [ ] `python3 -m unittest discover -s tests -v` зелёный
- [ ] Новые коды `ERR_*` зарегистрированы в `src/errors.rs`
- [ ] Документация обновлена на всех 3 языках (`EN` / `RU` / `ZH`)
