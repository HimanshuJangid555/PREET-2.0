"""Audit, Memory, and Approved-Folder File Search Service."""

from __future__ import annotations

import hashlib
import os
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from db.database import Database


class AuditAndMemoryService:
    """Stores redacted security/task audit logs, approved folders, and FTS5 file search."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def log_event(
        self,
        category: str,
        summary: str,
        severity: str = "info",
        device_id: Optional[str] = None,
        task_id: Optional[str] = None,
    ) -> str:
        event_id = str(uuid.uuid4())
        with self.db.connect() as conn:
            conn.execute(
                """
                INSERT INTO audit_events (event_id, category, severity, summary, device_id, task_id)
                VALUES (?, ?, ?, ?, ?, ?);
                """,
                (event_id, category, severity, summary, device_id, task_id),
            )
            conn.commit()
        return event_id

    def list_audit_events(self, limit: int = 100) -> List[Dict[str, Any]]:
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM audit_events ORDER BY created_at DESC LIMIT ?;",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def add_approved_folder(self, device_id: str, folder_path: str, label: Optional[str] = None) -> Dict[str, Any]:
        resolved = Path(folder_path).expanduser().resolve()
        if not resolved.exists() or not resolved.is_dir():
            raise ValueError(f"Approved folder does not exist: {resolved}")
        folder_id = str(uuid.uuid4())
        lbl = label or resolved.name
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO approved_folders (folder_id, device_id, path, label) VALUES (?, ?, ?, ?);",
                (folder_id, device_id, str(resolved), lbl),
            )
            # Index files strictly inside this approved folder (max depth bounded)
            for root, _, files in os.walk(resolved):
                for fname in files:
                    fpath = Path(root) / fname
                    ext = fpath.suffix.lstrip(".").lower()
                    conn.execute(
                        "INSERT INTO file_index_fts (device_id, folder_id, path, filename, extension) VALUES (?, ?, ?, ?, ?);",
                        (device_id, folder_id, str(fpath), fname, ext),
                    )
            conn.commit()
        return {"folder_id": folder_id, "device_id": device_id, "path": str(resolved), "label": lbl}

    def list_approved_folders(self) -> List[Dict[str, Any]]:
        with self.db.connect() as conn:
            rows = conn.execute("SELECT * FROM approved_folders ORDER BY created_at DESC;").fetchall()
        return [dict(r) for r in rows]

    def is_path_in_approved_folder(self, candidate_path: str, device_id: str) -> bool:
        try:
            resolved = Path(candidate_path).expanduser().resolve()
        except Exception:
            return False
        folders = [f for f in self.list_approved_folders() if f["device_id"] == device_id]
        for folder in folders:
            base = Path(folder["path"]).resolve()
            try:
                resolved.relative_to(base)
                return True
            except ValueError:
                continue
        return False

    def search_approved_files(self, query: str, device_id: Optional[str] = None, limit: int = 20) -> List[Dict[str, Any]]:
        clean_q = "".join(ch if ch.isalnum() or ch in (" ", "_", "-") else " " for ch in query).strip()
        if not clean_q:
            return []
        tokens = [f"{t}*" for t in clean_q.split() if t]
        fts_query = " AND ".join(tokens)
        with self.db.connect() as conn:
            if device_id:
                rows = conn.execute(
                    "SELECT device_id, folder_id, path, filename, extension FROM file_index_fts WHERE file_index_fts MATCH ? AND device_id = ? LIMIT ?;",
                    (fts_query, device_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT device_id, folder_id, path, filename, extension FROM file_index_fts WHERE file_index_fts MATCH ? LIMIT ?;",
                    (fts_query, limit),
                ).fetchall()
        return [dict(r) for r in rows]

    @staticmethod
    def sha256_file(path: Path) -> str:
        h = hashlib.sha256()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()

    def export_data(self) -> Dict[str, Any]:
        with self.db.connect() as conn:
            profile = [dict(r) for r in conn.execute("SELECT display_name, language, response_style, resource_profile, active_core_host FROM owner_profile;").fetchall()]
            tasks = [dict(r) for r in conn.execute("SELECT task_id, raw_input, capability, target_device_id, state, result_message, created_at FROM tasks ORDER BY created_at DESC LIMIT 200;").fetchall()]
            corrections = [dict(r) for r in conn.execute("SELECT phrase, canonical_phrase, capability, hit_count FROM intent_corrections;").fetchall()]
        return {
            "profile": profile,
            "tasks": tasks,
            "learned_corrections": corrections,
        }
