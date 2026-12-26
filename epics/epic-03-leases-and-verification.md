# Epic 03: Аренды (Leases), Evidence CAS и независимый Судья

**Родительский интент:** убрать поле `assignee` и само-сертификацию. Задачи берутся с рынка по способностям и бюджету, защищены fencing-токенами, а закрываются только другим агентом или детерминированным тестом по хэшированным доказательствам.

**Зависимости:** `< epic-02` (SQLite ядро и таблица `leases`/`evidence`).

---

## Целевое состояние

1. Агент захватывает задачу атомарно (`claim`), получает `fencing_token` и TTL.
2. Зависший или умерший агент теряет аренду по TTL; его запоздалые запросы отбиваются ошибкой `ERR_STALE_FENCE`.
3. Артефакты доказательств складываются в локальный content-addressed store (CAS) по SHA-256.
4. Закрыть задачу (`verdict:pass`) может **только** актор с `actor_id != submitter_id` (или автоматический test-runner).

---

## Подзадачи (Work Items)

### `e3.t1` — Чисто-читающая ролевая Pull-очередь (`next --role`)
- Запрос `next(actor_id, role='worker', caps=[], max_tok=None, limit=3, cursor=None)` (работает **read-only**, без write-lock):
  - `role='worker'`: `LEFT JOIN leases` с условием `computed_state IN ('ready', 'stale') OR (computed_state = 'claimed' AND leases.expires_at <= :now_ms)`.
  - `role='verifier'`: узлы в `verifying`, у которых нет активной аренды `lease_kind='verify'` (либо она истекла) и `last_submitter != actor_id`.
  - `role='planner'`: узлы `blocked` с `fail_count >= 3` (`needs_replan`) и `forming`-узлы, чьи `scout`-зависимости уже `sealed`.
  - Сортировка по `priority_score DESC`, пагинация `limit` (1..20) + `cursor`.

### `e3.t2` — Атомарная аренда (`work` и `verify`), Heartbeat и Fencing Token
- `claim(node_id, actor_id, lease_kind='work', ttl_sec=900, reenter=True)`:
  - В `BEGIN IMMEDIATE` удаляет просроченный `lease` (`expires_at <= db_now_ms`), пишет `lease_expired` для старого держателя, инкрементирует `sequences('fence')` и возвращает `fencing_token` + капсулу.
  - При `reenter=True` и живой аренде того же `actor_id` возвращает текущий `fencing_token` + капсулу без ошибки.
- `hb(node_id, fencing_token, extend_sec=600)` — быстрый `UPDATE leases` без записи в `events`.
- **Изоляция рабочей директории (Git Worktree):** для параллельных воркеров кода рекомендуется 1 `git worktree` на аренду; при `lease_expired` и `gc_prune` ворктри помечается на очистку (worktree reaper).

### `e3.t3` — Content-Addressed Evidence Store (CAS)
- Локальное хранилище `.frello/cas/<2-симв-префикс>/<sha256>`.
- Поддержка записи: файл, stdout/stderr лога, git diff, скриншот, json-бенчмарк.
- Дедупликация по SHA-256: одинаковые артефакты не дублируются на диске.
- Возвращает короткий хэш `sha:<8-12 chars>` для вставки в DSL.

### `e3.t4` — Идемпотентный `submit`, Verifier Lease и опциональный `AutoVerifier`
- `submit(node_id, fencing_token, evidence_shas[], summary, tokens_used=0)`:
  - Проверяет `fencing_token`. **Идемпотентность:** повторный `sub` с теми же `(node_id, fencing_token, evidence_shas)` возвращает записанный результат вместо `ERR_STALE_FENCE`.
  - Снимает активную `work`-аренду, фиксирует `submit_seq` и переводит узел в `verifying`.
- `verify(node_id, actor_id, verdict: pass|fail, expected_submit_seq, reason)`:
  - **Жёсткое правило:** `actor_id != last_submitter_id` (иначе `ERR_SELF_VERIFY_FORBIDDEN`).
  - Требует `expected_submit_seq` (или активный `lease_kind='verify'`), чтобы два верификатора не гонялись за одним узлом.
  - При `verdict:fail` увеличивает `fail_count` и пишет причину в `dead_paths`.
  - **Опциональный `AutoVerifier` (v0.2 / off by default):** при `allow_autoverify = true` запускает `cmd([...])` из `allowed_cmds` строго через `shell=False` как `actor_role='runner'`.

---

## Матрица отказов и безопасность `AutoVerifier` (Wave 2)

- **Зомби-воркер после таймаута:** воркер-1 завис, TTL вышел, воркер-2 взял `claim` (`fence=v2`). Запоздалый `sub e1#v1` от воркера-1 отклоняется с `ERR_STALE_FENCE` и **не** трогает CAS-ссылки узла.
- **Безопасность `AutoVerifier`:**
  - По умолчанию `allow_autoverify = false` в `.frello/config.toml`; при включении требует явный `allowed_cmds` (белый список префиксов `argv`).
  - Запуск строго через `shell=False`, со сбросом переменных окружения (без секретов `*_API_KEY`), `stdin=DEVNULL`, `start_new_session=True` и `os.killpg(..., SIGKILL)` по таймауту (чтобы не оставлять осиротевшие дочерние процессы).
  - `exists(...)` проверяется через `os.path.realpath` строго внутри корня репозитория.
- **Квоты и целостность CAS:** полный 64-симв SHA-256, атомарная запись (`temp + fsync + os.replace`), запрет симлинков, лимиты `max_artifact_bytes` и `max_total_bytes`.
- **Лимит кругов `verify:fail` (Anti-Loop):** если один узел получил `verify:fail` 3 раза подряд, он автоматически переводится в `blocked` с флагом `needs_replan` (требует вмешательства планировщика или критика, а не очередного воркера).

---

## Критерии приёмки (`done_when`)

```yaml
done_when:
  - два параллельных агента на claim одного узла: ровно один получает token, второй ERR_ALREADY_CLAIMED
  - после истечения TTL новый агент забирает узел, а старый на submit получает ERR_STALE_FENCE
  - попытка worker-1 закрыть собственный submit блокируется ошибкой ERR_SELF_VERIFY_FORBIDDEN
  - AutoVerifier запускает cmd() из предиката P: и сохраняет лог прогона в CAS с привязкой к узлу
```

## Условие отмены (`kill_test`)

Если на практике `AutoVerifier` для большинства задач не сможет работать из-за отсутствия локальных тестов (только `judge(...)`), оставить ручного/агентного верификатора обязательным, а авто-прогон сделать опциональным расширением.
