<p align="center">
  <a href="README.md">English</a> &middot; <strong>Русский</strong> &middot; <a href="README.zh.md">中文</a>
</p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/frello-logo-dark.svg" />
    <source media="(prefers-color-scheme: light)" srcset="assets/frello-logo-light.svg" />
    <img src="assets/frello-logo-light.svg" alt="frello for agents" width="380" />
  </picture>
</p>

<p align="center">
  <strong>Трекер задач для мира, где люди не заглядывают на доску.</strong>
</p>

<p align="center">
  <a href="https://github.com/almazom/frello-for-agents/releases/tag/v1.1.3"><img src="https://img.shields.io/badge/v1.1.3-0d5cab?style=flat-square" alt="v1.1.3" /></a>
  <img src="https://img.shields.io/badge/rust-1.6%20MB-141413?style=flat-square" alt="Rust 1.6 MB" />
  <img src="https://img.shields.io/badge/start-2.6%20ms-0d5cab?style=flat-square" alt="2.6 ms cold start" />
  <img src="https://img.shields.io/badge/MIT-141413?style=flat-square" alt="MIT" />
</p>

---

### Проблема

Trello, Jira и GitHub Issues созданы для человеческих глаз.

Когда ими пользуются AI-агенты, они тратят большую часть контекста на шум доски, забывают, что уже не сработало, и закрывают задачи без доказательств.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/cyclops-story-dark.jpg" />
    <source media="(prefers-color-scheme: light)" srcset="assets/cyclops-story-light.jpg" />
    <img src="assets/cyclops-story-light.jpg" alt="Одна плитка доказательства вместо горы карточек" width="760" />
  </picture>
</p>

---

### Идея

Напиши одну фразу. И отойди.

Агенты сами планируют работу, берут короткие аренды, сдают доказательства и проверяют друг друга. Человек слышит о проекте только когда нужен настоящий выбор.

```text
  ты: "добавь офлайн-синхронизацию"
   │
   ▼
  frello ──► plan ──► lease ──► proof ──► verify ──► done
```

---

### Доказательство

Воспроизводимые замеры против официальных JSON-ответов Trello REST API (`python3 benchmarks/suite.py`).

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/cyclops-proof-ru-dark.jpg" />
    <source media="(prefers-color-scheme: light)" srcset="assets/cyclops-proof-ru-light.jpg" />
    <img src="assets/cyclops-proof-ru-light.jpg" alt="17.0× меньше токенов · 7.79 ms против 30,035 токенов REST JSON" width="760" />
  </picture>
</p>

<p align="center"><em>Одна плитка прочитана. Двадцать четыре не тронуты.</em></p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/scale-benchmarks-ru-dark.svg" />
    <source media="(prefers-color-scheme: light)" srcset="assets/scale-benchmarks-ru.svg" />
    <img src="assets/scale-benchmarks-ru.svg" alt="Экономия токенов: официальный REST JSON против frello" width="760" />
  </picture>
</p>

- **17.0× меньше токенов** на графе из 25 задач / 5 эпиков (`1,770` против `30,035` токенов, `7.79 ms`)
- **6.0× меньше токенов** на пилоте из 3 задач (`201` против `1,200` токенов, `1.21 ms`)
- **1.8× компактнее** одиночное чтение (`126` против `225` токенов)

---

### Четыре закона

- **Нет доски для чтения.** Агент получает крошечную капсулу (~90–130 токенов) только с тем, что важно.
- **Нет самозакрытия.** Один агент сдаёт SHA-256 доказательство. Другой агент его проверяет. *(Граница доверия: `--actor` — кооперативный идентификатор для защиты от случайной самопроверки и багов оркестратора, а не песочница против враждебного агента; строгую изоляцию акторов обеспечивает внешний харнес.)*
- **Тупики остаются видны.** Провальные подходы записываются, чтобы следующий агент их не повторял.
- **Ноль привязки.** Один локальный файл SQLite. Ноль облака. Ноль внешних зависимостей.

---

### Попробуй за 10 секунд

Установи однофайловый **Rust `v1.1.3`** (`1.7 MB`, старт `2.6 ms`) из [Releases](https://github.com/almazom/frello-for-agents/releases/tag/v1.1.3) или через Cargo:

```bash
cargo install --git https://github.com/almazom/frello-for-agents
frello init
frello seed --task "add offline WAL queue without losing data"
```

Дальше любой агент работает сам (подставьте `fence` и `seq` из вывода `claim` / `sub`):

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

### Плагины

Ядро остаётся крошечным однофайловым бинарём. Интеграции с харнесами живут отдельными плагинами в [`plugins/ru/`](plugins/ru/README.md).

- **[`dsh-frello`](plugins/dsh-frello/README.md)** — первый официальный плагин, для **DeepSeek Harness (DSH)**. Поднимает защищённый локальный HTTP-контур (`/dsh-frello/v1/*`) с auth-гейтом, строгим allowlist директорий и изоляцией `execFile`.

---

### Подробнее

- [Архитектура и SQLite](docs/ru/architecture.md)
- [Интеграции и MCP (`frello mcp`)](docs/ru/integrations.md)
- [Скиллы для агентов (`frello-expert`, `f2i`)](skills/ru/README.md)
- [Плагины (`dsh-frello` для DeepSeek Harness)](plugins/ru/README.md)
- [Capsule DSL и JSONL IR](docs/ru/capsule-dsl.md)
- [Строгий шаблон DoD](docs/ru/dod-template.md)
- [Раскадровка анимации](docs/ru/animation-storyboard.md)
- [Версионирование](VERSIONING.ru.md) &middot; [История изменений](CHANGELOG.ru.md) &middot; [Участие в разработке](CONTRIBUTING.ru.md) &middot; [Лицензия MIT](LICENSE)

<p align="center"><em>Нет доказательства — нет печати.</em></p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/cyclops-colophon-dark.jpg" />
    <source media="(prefers-color-scheme: light)" srcset="assets/cyclops-colophon-light.jpg" />
    <img src="assets/cyclops-colophon-light.jpg" alt="Sealed" width="420" />
  </picture>
</p>
