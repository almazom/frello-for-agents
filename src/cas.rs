//! Content-Addressed Evidence Store (CAS) with atomic writes, repo jail, and LRU eviction.

use crate::db::{now_ms, FrelloDB};
use crate::errors::{FrelloError, Result};
use crate::ir::validate_sha256;
use rusqlite::{params, OptionalExtension};
use sha2::{Digest, Sha256};
use std::fs::{self, File};
use std::io::Write;
use std::path::{Path, PathBuf};
use uuid::Uuid;

pub struct CASStore {
    pub cas_dir: PathBuf,
    pub repo_root: PathBuf,
    pub max_artifact_bytes: usize,
    pub max_total_bytes: u64,
}

impl CASStore {
    pub fn new(cas_dir: PathBuf, repo_root: PathBuf, max_artifact_bytes: usize, max_total_bytes: u64) -> Result<Self> {
        fs::create_dir_all(&cas_dir)?;
        let root = repo_root.canonicalize().unwrap_or(repo_root);
        Ok(Self {
            cas_dir,
            repo_root: root,
            max_artifact_bytes,
            max_total_bytes,
        })
    }

    pub fn blob_path(&self, sha256: &str) -> Result<PathBuf> {
        validate_sha256(sha256)?;
        Ok(self.cas_dir.join(&sha256[..2]).join(&sha256[2..4]).join(sha256))
    }

    pub fn put_bytes(&self, db: &FrelloDB, data: &[u8]) -> Result<String> {
        if data.len() > self.max_artifact_bytes {
            return Err(FrelloError::new(
                "ERR_CAS_QUOTA_EXCEEDED",
                format!("artifact={}B max={}B", data.len(), self.max_artifact_bytes),
            ));
        }
        let mut hasher = Sha256::new();
        hasher.update(data);
        let sha = format!("{:x}", hasher.finalize());

        let dst = self.blob_path(&sha)?;
        let exists: Option<String> = db
            .conn
            .query_row("SELECT sha256 FROM cas_blobs WHERE sha256 = ?1;", params![sha], |r| r.get(0))
            .optional()?;
        if exists.is_some() && dst.exists() {
            return Ok(sha);
        }

        let total: i64 = db
            .conn
            .query_row("SELECT COALESCE(SUM(size_bytes), 0) FROM cas_blobs;", [], |r| r.get(0))?;
        if (total as u64) + (data.len() as u64) > (self.max_total_bytes * 85) / 100 {
            self.evict_archived(db, data.len() as u64)?;
        }
        let total2: i64 = db
            .conn
            .query_row("SELECT COALESCE(SUM(size_bytes), 0) FROM cas_blobs;", [], |r| r.get(0))?;
        if (total2 as u64) + (data.len() as u64) > self.max_total_bytes {
            return Err(FrelloError::new(
                "ERR_CAS_QUOTA_EXCEEDED",
                format!("total={}B max={}B", total2 as u64 + data.len() as u64, self.max_total_bytes),
            ));
        }

        if let Some(parent) = dst.parent() {
            fs::create_dir_all(parent)?;
            let tmp = parent.join(format!(".tmp_{}", Uuid::new_v4()));
            let mut f = File::create(&tmp)?;
            f.write_all(data)?;
            f.sync_all()?;
            drop(f);
            fs::rename(&tmp, &dst)?;
        }

        let rel_uri = format!(".frello/cas/{}/{}/{}", &sha[..2], &sha[2..4], sha);
        db.conn.execute(
            "INSERT OR IGNORE INTO cas_blobs(sha256, uri, size_bytes, created_at) VALUES (?1, ?2, ?3, ?4);",
            params![sha, rel_uri, data.len() as i64, now_ms()],
        )?;
        Ok(sha)
    }

    pub fn put_file(&self, db: &FrelloDB, file_path: &Path) -> Result<String> {
        let meta = fs::symlink_metadata(file_path)
            .map_err(|_| FrelloError::new("ERR_FILE_NOT_FOUND", format!("missing file: {}", file_path.display())))?;
        if meta.file_type().is_symlink() {
            return Err(FrelloError::new("ERR_PATH_OUTSIDE_REPO", format!("symlink rejected: {}", file_path.display())));
        }
        let resolved = file_path.canonicalize()?;
        if !resolved.starts_with(&self.repo_root) {
            return Err(FrelloError::new("ERR_PATH_OUTSIDE_REPO", format!("outside repo root: {}", file_path.display())));
        }
        if !meta.file_type().is_file() {
            return Err(FrelloError::new("ERR_PATH_OUTSIDE_REPO", format!("not a regular file: {}", file_path.display())));
        }
        if meta.len() > self.max_artifact_bytes as u64 {
            return Err(FrelloError::new(
                "ERR_CAS_QUOTA_EXCEEDED",
                format!("artifact={}B max={}B", meta.len(), self.max_artifact_bytes),
            ));
        }
        let bytes = fs::read(&resolved)?;
        self.put_bytes(db, &bytes)
    }

    pub fn evict_archived(&self, db: &FrelloDB, needed_bytes: u64) -> Result<u64> {
        let mut stmt = db.conn.prepare(
            "SELECT b.sha256, b.size_bytes FROM cas_blobs b
             WHERE NOT EXISTS (SELECT 1 FROM evidence ev JOIN nodes n ON n.id = ev.node_id WHERE ev.sha256 = b.sha256 AND n.computed_state != 'archived')
               AND NOT EXISTS (SELECT 1 FROM dead_paths dp WHERE dp.evidence_sha = b.sha256)
             ORDER BY b.created_at ASC;",
        )?;
        let rows: Vec<(String, i64)> = stmt
            .query_map([], |r| Ok((r.get(0)?, r.get(1)?)))?
            .collect::<rusqlite::Result<Vec<_>>>()?;
        let mut freed = 0u64;
        for (sha, sz) in rows {
            if let Ok(p) = self.blob_path(&sha) {
                let _ = fs::remove_file(p);
            }
            db.conn.execute("DELETE FROM evidence WHERE sha256 = ?1;", params![sha])?;
            db.conn.execute("DELETE FROM cas_blobs WHERE sha256 = ?1;", params![sha])?;
            freed += sz as u64;
            if needed_bytes > 0 && freed >= needed_bytes {
                break;
            }
        }
        Ok(freed)
    }
}
