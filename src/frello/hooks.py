"""Config loading, repo trust verification, outbox delivery with DLQ, and soft-GC distillation."""

from __future__ import annotations

import hashlib
import json
import os
import shlex
import signal
import subprocess
import time
import tomllib
from pathlib import Path
from typing import Any

from .db import FrelloDB, now_ms

DEFAULT_CONFIG: dict[str, Any] = {
    "core": {
        "allow_autoverify": False,
        "autoverify_timeout_sec": 60,
        "max_capsule_tokens": 250,
        "default_lease_sec": 900,
        "hook_timeout_sec": 10,
        "max_hook_log_bytes": 1_048_576,
    },
    "autoverify": {"allowed_cmds": []},
    "cas": {"max_artifact_bytes": 10_485_760, "max_total_bytes": 524_288_000},
    "hooks": {"on_intent_sealed": [], "on_human_choice": [], "on_dead_path": []},
}


def load_config(frello_dir: Path) -> dict[str, Any]:
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    global_cfg = Path.home() / ".config" / "frello" / "config.toml"
    for path in (global_cfg, frello_dir / "config.toml"):
        if path.exists():
            with path.open("rb") as f:
                loaded = tomllib.load(f)
            for sec, vals in loaded.items():
                if isinstance(vals, dict) and isinstance(cfg.get(sec), dict):
                    cfg[sec].update(vals)
                else:
                    cfg[sec] = vals
    return cfg


def _trusted_store_path() -> Path:
    return Path.home() / ".config" / "frello" / "trusted.json"


def config_sha256(config_path: Path) -> str:
    if not config_path.exists():
        return ""
    return hashlib.sha256(config_path.read_bytes()).hexdigest()


def is_repo_trusted(frello_dir: Path) -> bool:
    cfg_path = frello_dir / "config.toml"
    if not cfg_path.exists():
        return True
    store = _trusted_store_path()
    if not store.exists():
        return False
    try:
        data = json.loads(store.read_text(encoding="utf-8"))
    except Exception:
        return False
    return data.get(str(frello_dir.resolve())) == config_sha256(cfg_path)


def trust_repo(frello_dir: Path) -> str:
    cfg_path = frello_dir / "config.toml"
    digest = config_sha256(cfg_path)
    store = _trusted_store_path()
    store.parent.mkdir(parents=True, exist_ok=True)
    data: dict[str, str] = {}
    if store.exists():
        try:
            data = json.loads(store.read_text(encoding="utf-8"))
        except Exception:
            data = {}
    data[str(frello_dir.resolve())] = digest
    store.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return digest


def _log_hook_event(frello_dir: Path, entry: dict[str, Any], max_bytes: int = 1_048_576) -> None:
    log_path = frello_dir / "hooks.jsonl"
    if log_path.exists() and log_path.stat().st_size >= max_bytes:
        rotated = frello_dir / "hooks.jsonl.1"
        if rotated.exists():
            rotated.unlink()
        log_path.rename(rotated)
    with log_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def flush_outbox(db: FrelloDB, frello_dir: Path, cur_ms: int | None = None) -> dict[str, int]:
    """Deliver pending outbox events if repo is trusted; retry with backoff up to 5 attempts."""
    t = cur_ms if cur_ms is not None else now_ms()
    cfg = load_config(frello_dir)
    if not is_repo_trusted(frello_dir):
        return {"delivered": 0, "retried": 0, "dead_letter": 0, "untrusted_skipped": 1}

    timeout_sec = int(cfg["core"].get("hook_timeout_sec", 10))
    max_log = int(cfg["core"].get("max_hook_log_bytes", 1_048_576))
    # Atomically claim pending rows as 'processing' to prevent concurrent duplicate delivery
    db.conn.execute("BEGIN IMMEDIATE;")
    try:
        rows = db.conn.execute(
            "SELECT * FROM outbox WHERE status = 'pending' AND next_retry_at <= ? ORDER BY id ASC LIMIT 20;",
            (t,),
        ).fetchall()
        if rows:
            ids = ",".join(str(int(r["id"])) for r in rows)
            db.conn.execute(f"UPDATE outbox SET status = 'processing' WHERE id IN ({ids});")
        db.conn.execute("COMMIT;")
    except Exception:
        if db.conn.in_transaction:
            db.conn.execute("ROLLBACK;")
        raise

    stats = {"delivered": 0, "retried": 0, "dead_letter": 0, "untrusted_skipped": 0}
    for row in rows:
        cmds: list[str] = list(cfg.get("hooks", {}).get(row["hook_event"], []))
        if not cmds:
            db.conn.execute("UPDATE outbox SET status = 'delivered' WHERE id = ?;", (row["id"],))
            stats["delivered"] += 1
            continue

        all_ok = True
        last_err = ""
        for cmd_str in cmds:
            t0 = time.monotonic()
            argv = shlex.split(cmd_str)
            proc = subprocess.Popen(
                argv,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                shell=False,
                start_new_session=True,
            )
            try:
                _, err_b = proc.communicate(input=row["payload"].encode("utf-8"), timeout=timeout_sec)
                rc = proc.returncode
                if rc != 0:
                    all_ok = False
                    last_err = f"rc={rc} {err_b.decode('utf-8', errors='replace')[:120]}"
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.communicate()
                all_ok = False
                rc = -9
                last_err = f"timeout>{timeout_sec}s"
            dur_ms = int((time.monotonic() - t0) * 1000)
            _log_hook_event(
                frello_dir,
                {
                    "ts": t,
                    "delivery_id": row["delivery_id"],
                    "hook_event": row["hook_event"],
                    "cmd": cmd_str,
                    "rc": rc,
                    "duration_ms": dur_ms,
                },
                max_bytes=max_log,
            )

        if all_ok:
            db.conn.execute("UPDATE outbox SET status = 'delivered' WHERE id = ?;", (row["id"],))
            stats["delivered"] += 1
        else:
            attempts = int(row["attempts"]) + 1
            if attempts >= 5:
                db.conn.execute(
                    "UPDATE outbox SET status = 'dead_letter', attempts = ?, last_error = ? WHERE id = ?;",
                    (attempts, last_err, row["id"]),
                )
                if row["hook_event"] == "on_human_choice":
                    alert_file = frello_dir / "alerts.txt"
                    with alert_file.open("a", encoding="utf-8") as af:
                        af.write(f"[{t}] DEAD_LETTER {row['payload']}\n")
                stats["dead_letter"] += 1
            else:
                backoff_ms = (2**attempts) * 1000
                db.conn.execute(
                    "UPDATE outbox SET status = 'pending', attempts = ?, next_retry_at = ?, last_error = ? WHERE id = ?;",
                    (attempts, t + backoff_ms, last_err, row["id"]),
                )
                stats["retried"] += 1
    return stats


def distill_and_gc_intent(db: FrelloDB, frello_dir: Path, intent_id: str, cur_ms: int | None = None) -> Path:
    """Distill a sealed intent into .frello/lessons/<id>.md and soft-archive children via gc_prune."""
    t = cur_ms if cur_ms is not None else now_ms()
    lessons_dir = frello_dir / "lessons"
    lessons_dir.mkdir(parents=True, exist_ok=True)
    intent = db.conn.execute("SELECT * FROM nodes WHERE id = ?;", (intent_id,)).fetchone()
    children = db.conn.execute(
        "SELECT src_id FROM edges WHERE dst_id = ? AND rel = 'parent';",
        (intent_id,),
    ).fetchall()
    deads = db.conn.execute(
        "SELECT approach, failure_reason, evidence_sha FROM dead_paths WHERE node_id = ? OR node_id IN (SELECT src_id FROM edges WHERE dst_id = ? AND rel = 'parent');",
        (intent_id, intent_id),
    ).fetchall()

    lines = [
        f"# Lesson: {intent_id}",
        f"- Goal: {intent['goal'] if intent else ''}",
        f"- Children: {len(children)}",
        "## Dead Paths",
    ]
    for d in deads:
        lines.append(f"- `{d['approach']}` -> {d['failure_reason']} (sha:{d['evidence_sha'][:8]})")
    out_path = lessons_dir / f"{intent_id}.md"
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    db.conn.execute("BEGIN IMMEDIATE;")
    try:
        for ch in children:
            db.append_event(ch[0], "gc", "gc", "gc_prune", {"args": {"lesson": str(out_path)}}, t)
            db.recompute_node(ch[0], cur_ms=t)
        db.conn.execute("COMMIT;")
    except Exception:
        if db.conn.in_transaction:
            db.conn.execute("ROLLBACK;")
        raise
    return out_path
