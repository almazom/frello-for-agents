"""Optional sandboxed AutoVerifier (off by default via allow_autoverify=False)."""

from __future__ import annotations

import os
import signal
import subprocess
from pathlib import Path

from .cas import CASStore
from .db import FrelloDB
from .errors import FrelloError
from .leases import verify_node
from .predicates import PredicateCheck, parse_predicates


class AutoVerifier:
    """Runs deterministic done_when predicates with strict argv allowlist and process-group kill."""

    def __init__(
        self,
        repo_root: Path,
        allowed_cmds: list[list[str]] | None = None,
        timeout_sec: int = 60,
    ) -> None:
        self.repo_root = repo_root.resolve()
        self.allowed_cmds = [tuple(c) for c in (allowed_cmds or []) if c]
        self.timeout_sec = timeout_sec

    def _is_cmd_allowed(self, argv: tuple[str, ...]) -> bool:
        return any(argv[: len(prefix)] == prefix for prefix in self.allowed_cmds)

    def _check_one(self, check: PredicateCheck) -> tuple[bool, str]:
        if check.kind == "exists":
            raw_target = self.repo_root / check.path
            if raw_target.is_symlink():
                return False, f"symlink rejected: {check.path}"
            target = raw_target.resolve()
            try:
                target.relative_to(self.repo_root)
            except ValueError:
                return False, f"outside repo: {check.path}"
            ok = target.exists()
            return ok, f"exists({check.path})={ok}"

        if check.kind == "cmd":
            if not self._is_cmd_allowed(check.argv):
                return False, f"cmd not in allowed_cmds: {check.argv[0]}"
            safe_env = {
                "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
                "HOME": os.environ.get("HOME", "/tmp"),
            }
            try:
                proc = subprocess.Popen(
                    list(check.argv),
                    cwd=str(self.repo_root),
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    env=safe_env,
                    shell=False,
                    start_new_session=True,
                )
            except OSError as exc:
                return False, f"spawn failed: {exc}"
            try:
                out_bytes, _ = proc.communicate(timeout=self.timeout_sec)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.communicate()
                return False, f"cmd timeout after {self.timeout_sec}s"
            ok = proc.returncode == check.expected_rc
            tail = out_bytes.decode("utf-8", errors="replace")[-200:]
            return ok, f"rc={proc.returncode} tail={tail!r}"

        if check.kind == "diff":
            proc = subprocess.run(
                ["git", "diff", "--numstat"],
                cwd=str(self.repo_root),
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
            )
            if proc.returncode != 0:
                return False, "git diff failed"
            total_lines = 0
            for line in proc.stdout.splitlines():
                parts = line.split("\t")
                if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():
                    total_lines += int(parts[0]) + int(parts[1])
            # Also count lines in untracked new files
            ut = subprocess.run(
                ["git", "ls-files", "--others", "--exclude-standard"],
                cwd=str(self.repo_root),
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
            )
            if ut.returncode == 0:
                for rel_p in ut.stdout.splitlines():
                    fp = (self.repo_root / rel_p).resolve()
                    if fp.is_file() and not fp.is_symlink():
                        total_lines += len(fp.read_text(encoding="utf-8", errors="replace").splitlines())
            ok = total_lines < check.max_lines
            return ok, f"diff_lines={total_lines} max={check.max_lines}"

        return False, f"manual verification required for {check.kind}"

    def run_and_verify(self, db: FrelloDB, cas: CASStore, node_id: str) -> str:
        row = db.conn.execute("SELECT predicate FROM nodes WHERE id = ?;", (node_id,)).fetchone()
        if row is None:
            raise FrelloError("ERR_UNKNOWN_NODE", f"id={node_id}")
        checks = parse_predicates(row["predicate"])
        if not checks:
            raise FrelloError("ERR_DSL_SYNTAX", "no predicates to auto-verify")

        logs: list[str] = []
        all_ok = True
        for chk in checks:
            ok, msg = self._check_one(chk)
            logs.append(f"{chk.kind}: {msg}")
            if not ok:
                all_ok = False
                break

        log_sha = cas.put_bytes(db, "\n".join(logs).encode("utf-8"))
        verdict = "pass" if all_ok else "fail"
        return verify_node(
            db,
            node_id,
            actor_id="autoverifier",
            verdict=verdict,
            reason=f"sha:{log_sha[:8]} {logs[-1][:80]}",
            actor_role="runner",
        )
