[English](../dod-template.md) &middot; **Русский** &middot; [中文](../zh/dod-template.md)

# Строгий шаблон Definition of Done (DoD)

Рекомендуемая структура задачи в `frello`:

1. **Цель (`goal`, <= 120 символов):** один конкретный проверяемый результат.
2. **Предикат (`predicate`, <= 240 символов):** машинно-проверяемые условия `done_when` через `;`:
   - `cmd(["python3","-m","unittest"])==0` (строгий `argv`, без `shell=True`)
   - `exists("path/to/file")` (внутри корня репозитория)
   - `diff<120L` (через `git diff --numstat` + untracked)
   - `all_children_sealed`
   - `judge("краткая рубрика")` *(опционально)*
3. **Ограничения (`constraints`, <= 160 символов):** что нельзя ломать (например, `no_schema_change`).
4. **Kill Test (`kill_test`, <= 160 символов):** опционально для `epic` — условие отказа от ветки.
5. **Доказательство и независимая проверка:** сдача SHA-256 артефакта через `frello sub`, проверка другим актором через `frello ver --pass --fence <vf> --submit-seq <seq>`.
