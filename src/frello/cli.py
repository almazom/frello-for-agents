"""Unix-composable CLI entrypoint for frello."""

from __future__ import annotations

import argparse
import json
import os
import signal
import sqlite3
import sys
from pathlib import Path

from . import __version__
from .cas import CASStore
from .db import FrelloDB, now_ms
from .errors import FrelloError
from .hooks import distill_and_gc_intent, flush_outbox, is_repo_trusted, load_config, trust_repo
from .inbox import answer_human, ask_human, seed_intent
from .ir import IRCommand, parse_jsonl_lines
from .leases import claim_node, heartbeat_node, next_tasks, submit_node, verify_node, yield_node
from .planner import execute_ir_commands, record_dead_path
from .verifier import AutoVerifier

AGENTS_SNIPPET = """Task tracking uses `frello` (no human board).
1. Run `frello next --caps <your_caps>` to find ready work.
2. Run `frello claim <id> --actor <your_id>` -> read the 200-tok capsule.
3. On failure, log `frello dead <id> --approach "..." --reason "..."`.
4. Submit proof: `frello sub <id> --fence <N> --file <log_or_diff> --summary "..."`.
Never mark your own work verified."""

DEFAULT_CONFIG_TOML = """[core]
allow_autoverify = false
autoverify_timeout_sec = 60
max_capsule_tokens = 250
default_lease_sec = 900
hook_timeout_sec = 10

[autoverify]
allowed_cmds = []

[cas]
max_artifact_bytes = 10485760
max_total_bytes = 524288000

[hooks]
on_intent_sealed = []
on_human_choice = []
on_dead_path = []
"""


def find_frello_dir(explicit: str | None = None) -> Path:
    if explicit:
        return Path(explicit).resolve()
    env_dir = os.environ.get("FRELLO_DIR")
    if env_dir:
        return Path(env_dir).resolve()
    cur = Path.cwd().resolve()
    for parent in (cur, *cur.parents):
        cand = parent / ".frello"
        if cand.is_dir():
            return cand
    return cur / ".frello"


def _actor(explicit: str | None) -> str:
    return explicit or os.environ.get("FRELLO_ACTOR") or os.environ.get("USER") or "agent"


def _open_db(frello_dir: Path) -> tuple[FrelloDB, CASStore]:
    cfg = load_config(frello_dir)
    db = FrelloDB(frello_dir / "state.db")
    cas = CASStore(
        frello_dir / "cas",
        frello_dir.parent,
        max_artifact_bytes=int(cfg["cas"]["max_artifact_bytes"]),
        max_total_bytes=int(cfg["cas"]["max_total_bytes"]),
    )
    return db, cas


def cmd_init(args: argparse.Namespace) -> int:
    if args.print_agents:
        print(AGENTS_SNIPPET)
        return 0
    fdir = find_frello_dir(args.dir)
    fdir.mkdir(parents=True, exist_ok=True)
    gitignore = fdir / ".gitignore"
    if not gitignore.exists():
        gitignore.write_text("state.db*\ncas/\nhooks.jsonl*\nalerts.txt\n", encoding="utf-8")
    cfg_file = fdir / "config.toml"
    if not cfg_file.exists():
        cfg_file.write_text(DEFAULT_CONFIG_TOML, encoding="utf-8")
    (fdir / "lessons").mkdir(exist_ok=True)
    db = FrelloDB(fdir / "state.db")
    try:
        db.init_schema()
    finally:
        db.close()
    if not args.quiet:
        print(f"initialized {fdir}")
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    fdir = find_frello_dir(args.dir)
    if not (fdir / "state.db").exists():
        out = {"ok": False, "error": "state.db missing; run frello init"}
        print(json.dumps(out) if args.json else out["error"])
        return 1
    db, cas = _open_db(fdir)
    try:
        qc = db.conn.execute("PRAGMA quick_check;").fetchone()[0]
        jm = db.conn.execute("PRAGMA journal_mode;").fetchone()[0]
        t = now_ms()
        exp_leases = db.conn.execute("SELECT COUNT(*) FROM leases WHERE expires_at <= ?;", (t,)).fetchone()[0]
        pending_ob = db.conn.execute("SELECT COUNT(*) FROM outbox WHERE status = 'pending';").fetchone()[0]
        dlq_ob = db.conn.execute("SELECT COUNT(*) FROM outbox WHERE status = 'dead_letter';").fetchone()[0]
        cas_bytes = db.conn.execute("SELECT COALESCE(SUM(size_bytes), 0) FROM cas_blobs;").fetchone()[0]
        trusted = is_repo_trusted(fdir)
        ok = qc == "ok" and dlq_ob == 0
        report = {
            "ok": ok,
            "frello_dir": str(fdir),
            "quick_check": qc,
            "journal_mode": jm,
            "expired_leases": exp_leases,
            "outbox_pending": pending_ob,
            "outbox_dlq": dlq_ob,
            "cas_bytes": cas_bytes,
            "cas_quota_pct": round(100.0 * cas_bytes / cas.max_total_bytes, 2),
            "hooks_trusted": trusted,
        }
        if args.json:
            print(json.dumps(report, ensure_ascii=False))
        else:
            print(f"ok={ok} wal={jm} expired_leases={exp_leases} outbox_dlq={dlq_ob} cas={report['cas_quota_pct']}%")
        return 0 if ok else 1
    finally:
        db.close()


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--dir", help="Explicit .frello directory")
    common.add_argument("--json", action="store_true", help="JSON output/error envelope")
    common.add_argument("-q", "--quiet", action="store_true", help="Minimal/silent stdout")

    p = argparse.ArgumentParser(prog="frello", description="Agent-native issue tracker", parents=[common])
    p.add_argument("--version", action="version", version=__version__)

    sub = p.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init", parents=[common])
    p_init.add_argument("--print-agents", action="store_true")

    p_seed = sub.add_parser("seed", parents=[common])
    p_seed.add_argument("text")
    p_seed.add_argument("--actor")
    p_seed.add_argument("--constraints", default="")
    p_seed.add_argument("--budget", type=int, default=50000)
    p_seed.add_argument("--task", action="store_true", help="Create a ready task directly")

    p_next = sub.add_parser("next", parents=[common])
    p_next.add_argument("--actor")
    p_next.add_argument("--role", default="worker", choices=("worker", "verifier", "planner"))
    p_next.add_argument("--caps", default="")
    p_next.add_argument("--max-tok", type=int)
    p_next.add_argument("--limit", type=int, default=3)
    p_next.add_argument("--cursor", type=int, default=0)
    p_next.add_argument("--ids", action="store_true")

    p_claim = sub.add_parser("claim", parents=[common])
    p_claim.add_argument("node_id")
    p_claim.add_argument("--actor")
    p_claim.add_argument("--role", default="work", choices=("work", "verify"))
    p_claim.add_argument("--ttl", type=int, default=900)

    p_hb = sub.add_parser("hb", parents=[common])
    p_hb.add_argument("node_id")
    p_hb.add_argument("--fence", type=int, required=True)
    p_hb.add_argument("--ttl", type=int, default=600)
    p_hb.add_argument("--actor")

    p_yield = sub.add_parser("yield", parents=[common])
    p_yield.add_argument("node_id")
    p_yield.add_argument("--fence", type=int, required=True)
    p_yield.add_argument("--actor")
    p_yield.add_argument("--reason", default="")

    p_sub = sub.add_parser("sub", parents=[common])
    p_sub.add_argument("node_id")
    p_sub.add_argument("--fence", type=int, required=True)
    p_sub.add_argument("--actor")
    p_sub.add_argument("--file", required=True)
    p_sub.add_argument("--kind", default="artifact")
    p_sub.add_argument("--summary", required=True)
    p_sub.add_argument("--tokens-used", type=int, default=0)
    p_sub.add_argument("--idemp", help="Idempotency key")

    p_ver = sub.add_parser("ver", parents=[common])
    p_ver.add_argument("node_id")
    p_ver.add_argument("--actor")
    grp = p_ver.add_mutually_exclusive_group(required=True)
    grp.add_argument("--pass", dest="passed", action="store_true")
    grp.add_argument("--fail", dest="passed", action="store_false")
    grp.add_argument("--auto", action="store_true", help="Run sandboxed AutoVerifier")
    p_ver.add_argument("--reason", default="")
    p_ver.add_argument("--submit-seq", type=int)

    p_cap = sub.add_parser("capsule", parents=[common])
    p_cap.add_argument("node_id")
    p_cap.add_argument("--max-tok", type=int, default=250)

    p_stat = sub.add_parser("status", parents=[common])
    p_stat.add_argument("intent_id", nargs="?")

    p_gc = sub.add_parser("gc", parents=[common])
    p_gc.add_argument("intent_id")

    p_sup = sub.add_parser("supersede", parents=[common])
    p_sup.add_argument("node_id")
    p_sup.add_argument("--new-id", required=True)
    p_sup.add_argument("--goal", required=True)
    p_sup.add_argument("--predicate", default="")
    p_sup.add_argument("--reason", default="")
    p_sup.add_argument("--actor")

    p_ab = sub.add_parser("abandon", parents=[common])
    p_ab.add_argument("node_id")
    p_ab.add_argument("--reason", required=True)
    p_ab.add_argument("--actor")

    p_dead = sub.add_parser("dead", parents=[common])
    p_dead.add_argument("node_id")
    p_dead.add_argument("--approach", required=True)
    p_dead.add_argument("--reason", required=True)
    p_dead.add_argument("--sha", default="")
    p_dead.add_argument("--actor")

    p_ask = sub.add_parser("ask", parents=[common])
    p_ask.add_argument("node_id")
    p_ask.add_argument("question")
    p_ask.add_argument("--cat", required=True)
    p_ask.add_argument("--opt", required=True)
    p_ask.add_argument("--actor")

    p_ans = sub.add_parser("answer", parents=[common])
    p_ans.add_argument("question_id")
    p_ans.add_argument("choice")
    p_ans.add_argument("--actor")

    p_exec = sub.add_parser("exec", parents=[common])
    p_exec.add_argument("source", nargs="?", default="-")

    p_ob = sub.add_parser("outbox", parents=[common])
    p_ob.add_argument("action", choices=("flush", "dlq"), default="flush", nargs="?")

    sub.add_parser("trust", parents=[common])

    p_bak = sub.add_parser("backup", parents=[common])
    p_bak.add_argument("dest")

    p_ev = sub.add_parser("events", parents=[common])
    p_ev.add_argument("action", choices=("export",))

    sub.add_parser("doctor", parents=[common])
    return p


def main(argv: list[str] | None = None) -> int:
    if hasattr(signal, "SIGPIPE"):
        signal.signal(signal.SIGPIPE, signal.SIG_DFL)

    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.cmd == "init":
            return cmd_init(args)
        if args.cmd == "doctor":
            return cmd_doctor(args)

        fdir = find_frello_dir(args.dir)
        if args.cmd == "trust":
            digest = trust_repo(fdir)
            if not args.quiet:
                print(f"trusted sha256:{digest[:12]}")
            return 0

        db, cas = _open_db(fdir)
        try:
            if args.cmd == "seed":
                text = sys.stdin.read().strip() if args.text == "-" else args.text
                if args.task:
                    t = now_ms()
                    db.conn.execute("BEGIN IMMEDIATE;")
                    try:
                        seq_num = db.next_seq("node_seq")
                        tid = f"t{seq_num}"
                        db.create_node(tid, "task", text, predicate='judge("verified")', constraints=args.constraints, budget_tok=args.budget, ts=t)
                        db.append_event(
                            tid,
                            _actor(args.actor),
                            "human",
                            "seed",
                            {"args": {"kind": "task", "goal": text, "predicate": 'judge("verified")', "constraints": args.constraints, "budget_tok": args.budget}},
                            t,
                        )
                        st = db.recompute_node(tid, cur_ms=t)
                        db.conn.execute("COMMIT;")
                    except Exception:
                        if db.conn.in_transaction:
                            db.conn.execute("ROLLBACK;")
                        raise
                    print(json.dumps({"id": tid, "state": st}) if args.json else tid)
                else:
                    nid, sim = seed_intent(db, text, _actor(args.actor), args.constraints, args.budget)
                    print(json.dumps({"id": nid, "similar": sim}) if args.json else f"{nid}" + (f" similar={','.join(sim)}" if sim else ""))
                return 0

            if args.cmd == "next":
                caps = tuple(args.caps.split(",")) if args.caps else ()
                items = next_tasks(db, _actor(args.actor), args.role, caps, args.max_tok, args.limit, args.cursor)
                if not items:
                    return 3
                if args.json:
                    print(json.dumps([{"id": i.id, "kind": i.kind, "state": i.state, "goal": i.goal} for i in items]))
                elif args.ids or args.quiet:
                    for i in items:
                        print(i.id)
                else:
                    for i in items:
                        print(i.to_dsl())
                return 0

            if args.cmd == "claim":
                if args.ttl <= 0:
                    raise FrelloError("ERR_DSL_SYNTAX", f"ttl must be > 0, got {args.ttl}")
                fence, cap = claim_node(db, args.node_id, _actor(args.actor), lease_kind=args.role, ttl_sec=args.ttl)
                if args.quiet:
                    print(f"{args.node_id}#v{fence}")
                elif args.json:
                    print(json.dumps({"node_id": args.node_id, "fence": fence, "capsule": cap}))
                else:
                    print(cap)
                return 0

            if args.cmd == "hb":
                heartbeat_node(db, args.node_id, args.fence, extend_sec=args.ttl, actor_id=_actor(args.actor))
                return 0

            if args.cmd == "yield":
                yield_node(db, args.node_id, args.fence, _actor(args.actor), args.reason)
                return 0

            if args.cmd == "sub":
                if args.file == "-":
                    raw_bytes = sys.stdin.buffer.read(cas.max_artifact_bytes + 1)
                    if len(raw_bytes) > cas.max_artifact_bytes:
                        raise FrelloError("ERR_CAS_QUOTA_EXCEEDED", f"stdin exceeds max={cas.max_artifact_bytes}B")
                    sha = cas.put_bytes(db, raw_bytes)
                else:
                    sha = cas.put_file(db, Path(args.file))
                seq = submit_node(
                    db, args.node_id, args.fence, _actor(args.actor), [sha], args.summary, args.kind, args.tokens_used, idempotency_key=args.idemp
                )
                if not args.quiet:
                    print(json.dumps({"seq": seq, "sha256": sha}) if args.json else f"sub seq={seq} sha:{sha[:12]}")
                return 0

            if args.cmd == "ver":
                if args.auto:
                    cfg = load_config(fdir)
                    if not cfg["core"].get("allow_autoverify", False) or not is_repo_trusted(fdir):
                        raise FrelloError("ERR_DSL_SYNTAX", "autoverify disabled or repo untrusted", "set allow_autoverify=true and run `frello trust`")
                    av = AutoVerifier(
                        fdir.parent,
                        allowed_cmds=cfg.get("autoverify", {}).get("allowed_cmds", []),
                        timeout_sec=int(cfg["core"].get("autoverify_timeout_sec", 60)),
                    )
                    st = av.run_and_verify(db, cas, args.node_id)
                else:
                    verdict = "pass" if args.passed else "fail"
                    st = verify_node(db, args.node_id, _actor(args.actor), verdict, args.reason, args.submit_seq)
                flush_outbox(db, fdir)
                if not args.quiet:
                    print(json.dumps({"node_id": args.node_id, "state": st}) if args.json else f"{args.node_id} -> {st}")
                return 0

            if args.cmd == "capsule":
                cap = db.build_capsule(args.node_id, max_tokens=args.max_tok)
                print(json.dumps({"node_id": args.node_id, "capsule": cap}) if args.json else cap)
                return 0

            if args.cmd == "status":
                if args.intent_id:
                    rows = db.conn.execute(
                        """
                        WITH RECURSIVE sub(id) AS (
                            SELECT id FROM nodes WHERE id = ?
                            UNION ALL
                            SELECT e.src_id FROM edges e JOIN sub s ON e.dst_id = s.id WHERE e.rel = 'parent'
                        )
                        SELECT n.computed_state, COUNT(*) AS cnt, COALESCE(SUM(n.tokens_used), 0) AS tok
                        FROM nodes n JOIN sub s ON s.id = n.id
                        GROUP BY n.computed_state;
                        """,
                        (args.intent_id,),
                    ).fetchall()
                else:
                    rows = db.conn.execute(
                        "SELECT computed_state, COUNT(*) AS cnt, COALESCE(SUM(tokens_used), 0) AS tok FROM nodes GROUP BY computed_state;"
                    ).fetchall()
                counts = {r["computed_state"]: int(r["cnt"]) for r in rows}
                tok = sum(int(r["tok"]) for r in rows)
                if args.json:
                    print(json.dumps({"intent_id": args.intent_id, "counts": counts, "tokens_used": tok}))
                else:
                    parts = " ".join(f"{k}={v}" for k, v in sorted(counts.items()))
                    print(f"{parts} tokens_used={tok}")
                return 0

            if args.cmd == "gc":
                lesson = distill_and_gc_intent(db, fdir, args.intent_id)
                if not args.quiet:
                    print(json.dumps({"lesson": str(lesson)}) if args.json else f"distilled -> {lesson}")
                return 0

            if args.cmd == "supersede":
                cmd_obj = IRCommand(
                    schema_ver=1,
                    op="supersede",
                    node_id=args.node_id,
                    actor_id=_actor(args.actor),
                    args={"new_id": args.new_id, "goal": args.goal, "predicate": args.predicate, "reason": args.reason},
                )
                res = execute_ir_commands(db, [cmd_obj])
                if not args.quiet:
                    print(json.dumps(res[0], ensure_ascii=False) if args.json else f"{args.node_id} ~> {args.new_id}")
                return 0

            if args.cmd == "abandon":
                cmd_obj = IRCommand(
                    schema_ver=1,
                    op="abandon",
                    node_id=args.node_id,
                    actor_id=_actor(args.actor),
                    args={"reason": args.reason},
                )
                res = execute_ir_commands(db, [cmd_obj])
                if not args.quiet:
                    print(json.dumps(res[0], ensure_ascii=False) if args.json else f"{args.node_id} -> abandoned")
                return 0

            if args.cmd == "dead":
                record_dead_path(db, args.node_id, args.approach, args.reason, args.sha, actor_id=_actor(args.actor))
                flush_outbox(db, fdir)
                return 0

            if args.cmd == "ask":
                qid = ask_human(db, args.node_id, args.question, args.cat, args.opt, _actor(args.actor))
                flush_outbox(db, fdir)
                if not args.quiet:
                    print(qid)
                return 0

            if args.cmd == "answer":
                unblocked = answer_human(db, args.question_id, args.choice, _actor(args.actor))
                if not args.quiet:
                    print(",".join(unblocked) if unblocked else "ok")
                return 0

            if args.cmd == "exec":
                if args.source == "-":
                    raw_lines = list(sys.stdin)
                elif Path(args.source).is_file():
                    raw_lines = Path(args.source).read_text(encoding="utf-8").splitlines()
                else:
                    raw_lines = [args.source]
                cmds = parse_jsonl_lines(raw_lines)
                res = execute_ir_commands(db, cmds)
                if not args.quiet:
                    print(json.dumps(res, ensure_ascii=False))
                return 0

            if args.cmd == "outbox":
                if args.action == "dlq":
                    rows = db.conn.execute("SELECT id, hook_event, attempts, last_error FROM outbox WHERE status = 'dead_letter';").fetchall()
                    print(json.dumps([dict(r) for r in rows], ensure_ascii=False))
                else:
                    stats = flush_outbox(db, fdir)
                    print(json.dumps(stats))
                return 0

            if args.cmd == "backup":
                dest_path = Path(args.dest)
                try:
                    dest_path.parent.mkdir(parents=True, exist_ok=True)
                    dst = sqlite3.connect(str(dest_path))
                    try:
                        db.conn.backup(dst)
                    finally:
                        dst.close()
                except (OSError, sqlite3.Error) as exc:
                    raise FrelloError("ERR_PATH_OUTSIDE_REPO", f"backup failed: {exc}") from exc
                if not args.quiet:
                    print(f"backed up to {args.dest}")
                return 0

            if args.cmd == "events":
                rows = db.conn.execute("SELECT seq, schema_ver, node_id, actor_id, op, ts, payload FROM events ORDER BY seq ASC;").fetchall()
                for r in rows:
                    print(json.dumps(dict(r), ensure_ascii=False))
                return 0
        finally:
            db.close()
    except sqlite3.OperationalError as exc:
        if "no such table" in str(exc):
            err = FrelloError("ERR_NOT_INITIALIZED", "database not initialized")
            print(err.to_json() if args.json else err.to_dsl(), file=sys.stderr)
            return err.exit_code
        raise
    except FrelloError as exc:
        print(exc.to_json() if args.json else exc.to_dsl(), file=sys.stderr)
        return exc.exit_code
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
