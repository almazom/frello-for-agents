"""Content-Addressed Evidence Store (CAS) with atomic writes, repo jail, and LRU eviction."""

from __future__ import annotations

import hashlib
import os
import stat
import tempfile
from pathlib import Path

from .db import FrelloDB, now_ms
from .errors import FrelloError
from .ir import validate_sha256


class CASStore:
    """Manages .frello/cas/ blobs with SHA-256 deduplication and quota enforcement."""

    def __init__(
        self,
        cas_dir: Path,
        repo_root: Path,
        max_artifact_bytes: int = 10_485_760,
        max_total_bytes: int = 524_288_000,
    ) -> None:
        self.cas_dir = cas_dir
        self.repo_root = repo_root.resolve()
        self.max_artifact_bytes = max_artifact_bytes
        self.max_total_bytes = max_total_bytes
        self.cas_dir.mkdir(parents=True, exist_ok=True)

    def put_bytes(self, db: FrelloDB, data: bytes, cur_ms: int | None = None) -> str:
        if len(data) > self.max_artifact_bytes:
            raise FrelloError(
                "ERR_CAS_QUOTA_EXCEEDED",
                f"artifact={len(data)}B max={self.max_artifact_bytes}B",
            )
        t = cur_ms if cur_ms is not None else now_ms()
        sha = hashlib.sha256(data).hexdigest()

        existing = db.conn.execute("SELECT sha256 FROM cas_blobs WHERE sha256 = ?;", (sha,)).fetchone()
        if existing:
            return sha

        # Enforce total quota (evict archived blobs if > 85%)
        total = db.conn.execute("SELECT COALESCE(SUM(size_bytes), 0) FROM cas_blobs;").fetchone()[0]
        if total + len(data) > int(self.max_total_bytes * 0.85):
            self.evict_archived(db, needed_bytes=len(data))
            total = db.conn.execute("SELECT COALESCE(SUM(size_bytes), 0) FROM cas_blobs;").fetchone()[0]
        if total + len(data) > self.max_total_bytes:
            raise FrelloError(
                "ERR_CAS_QUOTA_EXCEEDED",
                f"total={total + len(data)}B max={self.max_total_bytes}B",
            )

        dst = self.blob_path(sha)
        dst.parent.mkdir(parents=True, exist_ok=True)

        fd, tmp_name = tempfile.mkstemp(prefix=".tmp_", dir=str(dst.parent))
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_name, dst)
        except Exception:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise

        rel_uri = f".frello/cas/{sha[:2]}/{sha[2:4]}/{sha}"
        db.conn.execute(
            "INSERT OR IGNORE INTO cas_blobs(sha256, uri, size_bytes, created_at) VALUES (?, ?, ?, ?);",
            (sha, rel_uri, len(data), t),
        )
        return sha

    def put_file(self, db: FrelloDB, file_path: Path, cur_ms: int | None = None) -> str:
        if file_path.is_symlink():
            raise FrelloError("ERR_PATH_OUTSIDE_REPO", f"symlink rejected: {file_path}")
        if not file_path.exists():
            raise FrelloError("ERR_FILE_NOT_FOUND", f"missing file: {file_path}")
        resolved = file_path.resolve()
        try:
            resolved.relative_to(self.repo_root)
        except ValueError as exc:
            raise FrelloError("ERR_PATH_OUTSIDE_REPO", f"outside repo root: {file_path}") from exc

        st = resolved.stat()
        if not stat.S_ISREG(st.st_mode):
            raise FrelloError("ERR_PATH_OUTSIDE_REPO", f"not a regular file: {file_path}")
        if st.st_size > self.max_artifact_bytes:
            raise FrelloError(
                "ERR_CAS_QUOTA_EXCEEDED",
                f"artifact={st.st_size}B max={self.max_artifact_bytes}B",
            )
        return self.put_bytes(db, resolved.read_bytes(), cur_ms=cur_ms)

    def blob_path(self, sha256: str) -> Path:
        validate_sha256(sha256)
        return self.cas_dir / sha256[:2] / sha256[2:4] / sha256

    def evict_archived(self, db: FrelloDB, needed_bytes: int = 0) -> int:
        """LRU eviction of blobs belonging only to archived nodes (pinning dead_paths)."""
        candidates = db.conn.execute(
            """
            SELECT b.sha256, b.size_bytes
            FROM cas_blobs b
            WHERE NOT EXISTS (
                SELECT 1 FROM evidence ev
                JOIN nodes n ON n.id = ev.node_id
                WHERE ev.sha256 = b.sha256 AND n.computed_state != 'archived'
            )
            AND NOT EXISTS (
                SELECT 1 FROM dead_paths dp WHERE dp.evidence_sha = b.sha256
            )
            ORDER BY b.created_at ASC;
            """
        ).fetchall()
        freed = 0
        for row in candidates:
            sha = row["sha256"]
            p = self.blob_path(sha)
            if p.exists():
                p.unlink()
            db.conn.execute("DELETE FROM evidence WHERE sha256 = ?;", (sha,))
            db.conn.execute("DELETE FROM cas_blobs WHERE sha256 = ?;", (sha,))
            freed += int(row["size_bytes"])
            if needed_bytes and freed >= needed_bytes:
                break
        return freed
