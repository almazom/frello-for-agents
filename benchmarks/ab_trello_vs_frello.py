"""Live A/B Test: Trello CLI vs Frello CLI on identical 3-card strict-DoD pilot."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from frello.capsule import estimate_tokens


def run_cmd(argv: list[str], cwd: Path | None = None, stdin_text: str | None = None) -> tuple[int, str, float]:
    t0 = time.monotonic()
    proc = subprocess.run(
        argv,
        cwd=str(cwd) if cwd else None,
        input=stdin_text,
        text=True,
        capture_output=True,
    )
    dt_ms = (time.monotonic() - t0) * 1000.0
    return proc.returncode, proc.stdout + proc.stderr, dt_ms


CARDS_TRELLO = [
    (
        "[SCOUT] Audit CLI subcommands for frello status",
        """## [TYPE: scout] Audit CLI subcommands for frello status
- **Parent / Epic:** frello-status-pilot
- **Depends On:** none
- **Constraints:** stdlib_only, read_only_audit
- **Budget:** 15000 tok / 5m
- **Kill Test:** abort_if_cli_refactor_needed

### Контекст
Проверить `src/frello/cli.py` и `db.py`, определить какие поля нужны для `frello status <intent_id>`.

### 🔒 DEFINITION OF DONE
1. **Функциональный критерий:** зафиксирован список полей (done/total/blocked/tokens_used)
2. **Автопроверка:** `python3 -m unittest discover -s tests` -> exit code `0`
3. **Артефакты доказательства:**
   - [ ] краткий отчёт-схема в CAS/комментарии
4. **Негативные проверки:** нет изменений в коде на этапе scout
5. **Независимая приёмка:** проверено актором != исполнитель""",
    ),
    (
        "[TASK] Implement frello status <intent_id> command",
        """## [TYPE: task] Implement frello status <intent_id> command
- **Parent / Epic:** frello-status-pilot
- **Depends On:** [SCOUT] Audit CLI subcommands
- **Constraints:** stdlib_only, no_breaking_cli_flags, diff<100L
- **Budget:** 25000 tok / 15m
- **Kill Test:** abort_if_requires_schema_change

### Контекст
Добавить команду `frello status <intent_id>` с выводом в компактном DSL и `--json`.

### 🔒 DEFINITION OF DONE
1. **Функциональный критерий:** `frello status i1` выводит прогресс детей и `tokens_used`
2. **Автопроверка:** `python3 -m unittest discover -s tests` -> exit code `0`
3. **Артефакты доказательства:**
   - [ ] git diff <= 100 строк
   - [ ] лог прогона тестов
4. **Негативные проверки:** существующие 19 тестов зелёные
5. **Независимая приёмка:** проверено актором != исполнитель""",
    ),
    (
        "[TASK] Add unit tests for frello status",
        """## [TYPE: task] Add unit tests for frello status
- **Parent / Epic:** frello-status-pilot
- **Depends On:** [TASK] Implement frello status
- **Constraints:** stdlib_unittest_only
- **Budget:** 15000 tok / 10m
- **Kill Test:** abort_if_flaky

### Контекст
Покрыть тестами `frello status` (обычный вывод, `--json` и ошибку `ERR_UNKNOWN_NODE`).

### 🔒 DEFINITION OF DONE
1. **Функциональный критерий:** все 3 кейса проверяются автоматически
2. **Автопроверка:** `python3 -m unittest discover -s tests` -> exit code `0`
3. **Артефакты доказательства:**
   - [ ] полный лог `unittest`
4. **Негативные проверки:** без skipped и ослабленных ассертов
5. **Независимая приёмка:** проверено актором != исполнитель""",
    ),
]


def run_trello_track() -> dict[str, float | int]:
    in_tok = 0
    out_tok = 0
    total_ms = 0.0
    calls = 0

    def call(argv: list[str]) -> str:
        nonlocal in_tok, out_tok, total_ms, calls
        calls += 1
        in_tok += estimate_tokens(" ".join(argv))
        rc, out, dt = run_cmd(argv)
        total_ms += dt
        out_tok += estimate_tokens(out)
        if rc != 0:
            raise RuntimeError(f"trello failed ({rc}): {argv} -> {out}")
        return out

    b_out = call(["trello", "create-board", "AB-Pilot-Frello-Status", "Temporary A/B test board"])
    m = re.search(r"([a-f0-9]{24})", b_out)
    if not m:
        raise RuntimeError(f"Cannot parse board id from: {b_out}")
    board_id = m.group(1)

    lists_out = call(["trello", "list-lists", board_id])
    list_ids = re.findall(r"([a-f0-9]{24})", lists_out)
    backlog_id = list_ids[0]
    inprog_id = list_ids[1] if len(list_ids) > 1 else backlog_id
    done_id = list_ids[-1]

    card_ids: list[str] = []
    for name, desc in CARDS_TRELLO:
        c_out = call(["trello", "create-card", backlog_id, name, desc])
        cm = re.search(r"([a-f0-9]{24})", c_out)
        if cm:
            card_ids.append(cm.group(1))

    # Simulate agent polling + claiming + reading + moving + closing for all 3 cards
    call(["trello", "list-cards", backlog_id])
    for cid in card_ids:
        call(["trello", "read", cid])
        call(["trello", "move-card", cid, inprog_id])
        call(["trello", "move-card", cid, done_id])

    return {"calls": calls, "in_tok": in_tok, "out_tok": out_tok, "total_tok": in_tok + out_tok, "ms": round(total_ms, 1)}


def run_frello_track() -> dict[str, float | int]:
    in_tok = 0
    out_tok = 0
    total_ms = 0.0
    calls = 0

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        proof = root / "proof.log"
        proof.write_text("Ran 19 tests in 0.1s - OK\n", encoding="utf-8")

        def call(argv: list[str], stdin_text: str | None = None) -> str:
            nonlocal in_tok, out_tok, total_ms, calls
            calls += 1
            in_tok += estimate_tokens(" ".join(argv) + (stdin_text or ""))
            rc, out, dt = run_cmd(argv, cwd=root, stdin_text=stdin_text)
            total_ms += dt
            out_tok += estimate_tokens(out)
            if rc != 0:
                raise RuntimeError(f"frello failed ({rc}): {argv} -> {out}")
            return out

        call(["frello", "init", "-q"])
        call(["frello", "seed", "--actor", "almazom", "add frello status command"])

        ir_lines = "\n".join([
            json.dumps({
                "schema_ver": 1, "op": "grow", "node_id": "i1", "actor_id": "planner",
                "args": {"children": [
                    {"id": "s1", "kind": "scout", "goal": "audit_cli_for_status", "predicate": 'exists("src/frello/cli.py")', "constraints": "stdlib_only,read_only", "kill_test": "abort_if_refactor", "budget_tok": 15000},
                    {"id": "t1", "kind": "task", "goal": "impl_frello_status_cmd", "predicate": 'cmd(["python3","-m","unittest","discover","-s","tests"])==0; diff<100L', "constraints": "stdlib_only,no_breaking_flags", "kill_test": "abort_if_schema_change", "budget_tok": 25000},
                    {"id": "t2", "kind": "task", "goal": "add_tests_frello_status", "predicate": 'cmd(["python3","-m","unittest","discover","-s","tests"])==0', "constraints": "stdlib_unittest_only", "kill_test": "abort_if_flaky", "budget_tok": 15000},
                ]},
            }),
            json.dumps({"schema_ver": 1, "op": "link", "node_id": "t1", "actor_id": "planner", "args": {"rel": "depends_on", "dst_id": "s1"}}),
            json.dumps({"schema_ver": 1, "op": "link", "node_id": "t2", "actor_id": "planner", "args": {"rel": "depends_on", "dst_id": "t1"}}),
        ])
        call(["frello", "exec", "-"], stdin_text=ir_lines)

        # Agent lifecycle for s1 -> t1 -> t2 (respecting dependencies & independent verifier!)
        for nid in ("s1", "t1", "t2"):
            call(["frello", "next", "--ids"])
            cap_out = call(["frello", "claim", nid, "--actor", "w1"])
            # Extract fence from L:w1#vN
            fm = re.search(r"#v(\d+)", cap_out)
            fence = fm.group(1) if fm else "1"
            call(["frello", "sub", nid, "--fence", fence, "--actor", "w1", "--file", str(proof), "--summary", "verified ok"])
            call(["frello", "ver", nid, "--actor", "v1", "--pass", "--reason", "dod_met"])

    return {"calls": calls, "in_tok": in_tok, "out_tok": out_tok, "total_tok": in_tok + out_tok, "ms": round(total_ms, 1)}


def main() -> None:
    print("Running Track A (Trello)...")
    trello_res = run_trello_track()
    print("Track A (Trello):", json.dumps(trello_res))

    print("Running Track B (Frello)...")
    frello_res = run_frello_track()
    print("Track B (Frello):", json.dumps(frello_res))

    tok_ratio = trello_res["total_tok"] / max(1, frello_res["total_tok"])
    speed_ratio = trello_res["ms"] / max(1.0, frello_res["ms"])
    print(f"SUMMARY: Token savings={tok_ratio:.2f}x | Speedup={speed_ratio:.2f}x")


if __name__ == "__main__":
    main()
