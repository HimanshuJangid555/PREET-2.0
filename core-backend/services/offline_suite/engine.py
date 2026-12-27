"""OfflineSuiteService: 100% offline dictionary, workspace matrix, macro protocols, LAN scanner, timers, Cerebro cosine graph & safe folder organizer."""

from __future__ import annotations

import concurrent.futures
import datetime as dt
import difflib
import json
import math
import platform
import re
import shutil
import socket
import subprocess
import threading
import time
import urllib.parse
import webbrowser
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from db.database import Database


WORKSPACE_PRESETS: Dict[str, Dict[str, Any]] = {
    "coding": {
        "title": "Focus Workspace",
        "apps": ["terminal"],
        "volume": 35,
        "brightness": 80,
        "description": "Terminal ready with balanced focus lighting and audio.",
    },
    "study": {
        "title": "Academic & Research Sanctuary",
        "apps": ["notes", "safari" if platform.system() == "Darwin" else "chrome"],
        "volume": 25,
        "brightness": 75,
        "description": "Notes + clean research browser + quiet focus levels (25% volume, 75% brightness).",
    },
    "gaming": {
        "title": "Tactical Gaming Overdrive",
        "apps": ["discord", "steam"],
        "volume": 75,
        "brightness": 95,
        "description": "Gaming hubs + boosted audio & display clarity (75% volume, 95% brightness).",
    },
    "cyber_audit": {
        "title": "Cyber Recon & Security Audit",
        "apps": ["terminal"],
        "volume": 40,
        "brightness": 85,
        "run_lan_scan": True,
        "description": "Terminal + live offline LAN perimeter scan (100% offline).",
    },
    "chill": {
        "title": "Cinematic Relaxation Lounge",
        "apps": ["vlc"],
        "volume": 55,
        "brightness": 45,
        "description": "Relaxed cinema brightness (45%) and balanced audio (55%).",
    },
    "creator": {
        "title": "Creative Studio Matrix",
        "apps": ["notes", "preview" if platform.system() == "Darwin" else "explorer"],
        "volume": 50,
        "brightness": 90,
        "description": "Studio display clarity (90%) and balanced monitoring volume (50%).",
    },
}

ORGANIZE_CATEGORIES: Dict[str, set[str]] = {
    "Images": {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".heic", ".bmp", ".ico"},
    "Documents": {".pdf", ".doc", ".docx", ".txt", ".md", ".rtf", ".csv", ".xlsx", ".xls", ".pptx", ".ppt"},
    "Videos": {".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v"},
    "Audio": {".mp3", ".wav", ".aac", ".flac", ".m4a", ".ogg"},
    "Archives": {".zip", ".tar", ".gz", ".rar", ".7z", ".bz2"},
    "Code": {".py", ".js", ".ts", ".tsx", ".swift", ".java", ".cs", ".kt", ".html", ".css", ".json", ".sh"},
    "Installers": {".dmg", ".pkg", ".exe", ".msi", ".apk", ".deb", ".rpm", ".appimage"},
}


class OfflineSuiteService:
    """Provides 100% offline utilities with zero cloud or external API dependencies."""

    def __init__(self, db: Database, root_dir: Path) -> None:
        self.db = db
        self.root_dir = root_dir
        self._dict_cache: Optional[Dict[str, Any]] = None
        self._dict_lock = threading.Lock()
        self._active_timers: List[Dict[str, Any]] = []
        self._ensure_tables()

    def _ensure_tables(self) -> None:
        with self.db.connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS cerebro_nodes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    entity TEXT UNIQUE NOT NULL,
                    node_type TEXT NOT NULL DEFAULT 'concept',
                    label TEXT NOT NULL,
                    properties_json TEXT NOT NULL DEFAULT '{}',
                    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS cerebro_edges (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source_id INTEGER NOT NULL,
                    target_id INTEGER NOT NULL,
                    relation TEXT NOT NULL DEFAULT 'related_to',
                    created_at TEXT NOT NULL DEFAULT (datetime('now')),
                    UNIQUE(source_id, target_id, relation)
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS offline_undo_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    kind TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT (datetime('now'))
                );
                """
            )
            conn.commit()

    # ── 1. Offline English Dictionary (from J.A.R.V.I.S data.json) ─────────────
    def _load_dictionary(self) -> Dict[str, Any]:
        if self._dict_cache is not None:
            return self._dict_cache
        with self._dict_lock:
            if self._dict_cache is not None:
                return self._dict_cache
            dict_path = self.root_dir / "shared" / "data" / "dictionary.json"
            if dict_path.exists():
                try:
                    self._dict_cache = json.loads(dict_path.read_text(encoding="utf-8", errors="ignore"))
                except Exception:
                    self._dict_cache = {}
            else:
                self._dict_cache = {}
        return self._dict_cache

    def define_word(self, word: str) -> Dict[str, Any]:
        clean = re.sub(r"[^a-zA-Z0-9\s\-']", "", (word or "")).strip().lower()
        if not clean:
            return {"found": False, "word": "", "definitions": [], "message": "Please say a word to define, Sir."}
        data = self._load_dictionary()
        if not data:
            return {"found": False, "word": clean, "definitions": [], "message": "Offline dictionary file is not bundled on this installation."}

        defs = data.get(clean) or data.get(clean.title())
        matched_word = clean if defs else ""
        if not defs:
            candidates = difflib.get_close_matches(clean, list(data.keys()), n=2, cutoff=0.80)
            if candidates:
                matched_word = candidates[0]
                defs = data.get(matched_word)
        if not defs:
            return {"found": False, "word": clean, "definitions": [], "message": f"I couldn't find '{clean}' in the offline dictionary, Sir."}
        items = defs if isinstance(defs, list) else [str(defs)]
        top_text = " ".join(str(x) for x in items[:2])
        prefix = f"{matched_word.capitalize()}: " if matched_word == clean else f"Closest match — {matched_word.capitalize()}: "
        return {"found": True, "word": matched_word, "definitions": items[:3], "message": prefix + top_text}

    # ── 2. Offline LAN Perimeter & Port Scanner ────────────────────────────────
    def _local_ip(self) -> str:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect(("10.255.255.255", 1))
                ip = s.getsockname()[0]
                if ip and not ip.startswith("127."):
                    return ip
        except Exception:
            pass
        return "127.0.0.1"

    def scan_lan(self, quick: bool = True) -> Dict[str, Any]:
        local_ip = self._local_ip()
        devices: List[Dict[str, str]] = []
        if local_ip != "127.0.0.1":
            prefix = ".".join(local_ip.split(".")[:3])
            targets = [f"{prefix}.{i}" for i in range(1, 30 if quick else 120)]
            if f"{prefix}.1" not in targets:
                targets.append(f"{prefix}.1")

            def _probe(ip: str) -> None:
                for port in (80, 443, 8765, 8766, 22):
                    try:
                        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                            s.settimeout(0.08)
                            if s.connect_ex((ip, port)) == 0:
                                return
                    except Exception:
                        pass

            with concurrent.futures.ThreadPoolExecutor(max_workers=24) as pool:
                list(pool.map(_probe, targets))

        try:
            arp_out = subprocess.run(["arp", "-a"], capture_output=True, text=True, timeout=4, check=False).stdout or ""
            seen = set()
            for line in arp_out.splitlines():
                m_ip = re.search(r"(?:^|\s|\()([0-9]{1,3}(?:\.[0-9]{1,3}){3})(?:\s|\)|$)", line)
                m_mac = re.search(r"([0-9a-fA-F]{1,2}(?:[:-][0-9a-fA-F]{1,2}){5})", line)
                if m_ip and m_mac:
                    ip = m_ip.group(1)
                    if ip in seen or ip.endswith(".255") or ip.startswith("224."):
                        continue
                    seen.add(ip)
                    devices.append({"ip": ip, "mac": m_mac.group(1)})
        except Exception:
            pass

        msg = (
            f"Offline LAN scan found {len(devices)} active neighbor(s) near {local_ip}: "
            + ", ".join(d["ip"] for d in devices[:6])
            if devices
            else f"Offline LAN scan completed from host {local_ip}; no active ARP neighbors detected."
        )
        return {"local_ip": local_ip, "device_count": len(devices), "devices": devices[:20], "message": msg}

    # ── 3. Offline Countdown Timer ─────────────────────────────────────────────
    def start_timer(
        self,
        seconds: int,
        label: str = "Timer complete",
        on_expire: Optional[Callable[[str, int], None]] = None,
    ) -> Dict[str, Any]:
        secs = max(1, min(86400, int(seconds)))
        clean_lbl = (label or "Countdown finished").strip()
        due_at = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=secs)).isoformat()
        timer_entry = {"seconds": secs, "label": clean_lbl, "due_at": due_at, "done": False}
        self._active_timers.append(timer_entry)

        def _wait() -> None:
            time.sleep(secs)
            timer_entry["done"] = True
            if on_expire:
                try:
                    on_expire(clean_lbl, secs)
                except Exception:
                    pass

        threading.Thread(target=_wait, daemon=True).start()
        mins, rem = divmod(secs, 60)
        desc = f"{mins}m {rem}s" if mins and rem else (f"{mins} minute(s)" if mins else f"{secs} second(s)")
        return {
            "seconds": secs,
            "label": clean_lbl,
            "due_at": due_at,
            "message": f"Timer set for {desc} ({clean_lbl}), Sir. I'll alert you even if the window is closed.",
        }

    # ── 4. Offline Cerebro Semantic Memory Graph (Pure Stdlib TF-IDF Cosine) ───
    @staticmethod
    def _tokens(text: str) -> List[str]:
        low = (text or "").lower()
        words = re.findall(r"[a-z0-9_-]{2,}", low)
        tris = [low[i : i + 3] for i in range(max(0, len(low) - 2)) if " " not in low[i : i + 3]]
        return words + tris[:40]

    def cerebro_upsert(self, entity: str, node_type: str = "concept", label: str = "", link_to: str = "", relation: str = "related_to") -> Dict[str, Any]:
        clean_ent = re.sub(r"\s+", "_", (entity or "").strip().lower())
        if not clean_ent:
            return {"ok": False, "message": "Specify a concept or name to remember in Cerebro, Sir."}
        with self.db.connect() as conn:
            conn.execute(
                """
                INSERT INTO cerebro_nodes (entity, node_type, label, updated_at) VALUES (?, ?, ?, datetime('now'))
                ON CONFLICT(entity) DO UPDATE SET node_type=excluded.node_type, label=excluded.label, updated_at=datetime('now');
                """,
                (clean_ent, node_type, label or entity.strip()),
            )
            src_id = int(conn.execute("SELECT id FROM cerebro_nodes WHERE entity = ?;", (clean_ent,)).fetchone()["id"])
            if link_to.strip():
                tgt_ent = re.sub(r"\s+", "_", link_to.strip().lower())
                conn.execute(
                    """
                    INSERT INTO cerebro_nodes (entity, node_type, label, updated_at) VALUES (?, 'concept', ?, datetime('now'))
                    ON CONFLICT(entity) DO NOTHING;
                    """,
                    (tgt_ent, link_to.strip()),
                )
                tgt_id = int(conn.execute("SELECT id FROM cerebro_nodes WHERE entity = ?;", (tgt_ent,)).fetchone()["id"])
                conn.execute(
                    "INSERT OR IGNORE INTO cerebro_edges (source_id, target_id, relation) VALUES (?, ?, ?);",
                    (src_id, tgt_id, relation),
                )
            conn.commit()
        msg = f"Cerebro linked '{label or clean_ent}' -> '{link_to}' ({relation})." if link_to.strip() else f"Cerebro indexed node '{label or clean_ent}'."
        return {"ok": True, "entity": clean_ent, "message": msg}

    def cerebro_recall(self, query: str, top_k: int = 4) -> Dict[str, Any]:
        q_toks = self._tokens(query)
        if not q_toks:
            return {"matches": [], "message": "Specify what to recall from Cerebro memory, Sir."}
        with self.db.connect() as conn:
            nodes = conn.execute("SELECT id, entity, node_type, label FROM cerebro_nodes;").fetchall()
            edges = conn.execute(
                """
                SELECT e.source_id, e.target_id, e.relation, n1.label AS src_label, n2.label AS tgt_label
                FROM cerebro_edges e
                JOIN cerebro_nodes n1 ON n1.id = e.source_id
                JOIN cerebro_nodes n2 ON n2.id = e.target_id;
                """
            ).fetchall()
        if not nodes:
            return {"matches": [], "message": f"No semantic links stored for '{query}' yet, Sir."}

        q_counts: Dict[str, float] = {}
        for t in q_toks:
            q_counts[t] = q_counts.get(t, 0.0) + 1.0
        q_norm = math.sqrt(sum(v * v for v in q_counts.values())) or 1.0

        scored: List[Dict[str, Any]] = []
        for n in nodes:
            ntoks = self._tokens(f"{n['entity']} {n['label']}")
            if not ntoks:
                continue
            d_counts: Dict[str, float] = {}
            for t in ntoks:
                d_counts[t] = d_counts.get(t, 0.0) + 1.0
            d_norm = math.sqrt(sum(v * v for v in d_counts.values())) or 1.0
            dot = sum(q_counts.get(t, 0.0) * d_counts[t] for t in d_counts)
            sim = dot / (q_norm * d_norm)
            if sim > 0.05:
                conns = [
                    f"{e['relation']} -> {e['tgt_label']}" if e["source_id"] == n["id"] else f"<- {e['relation']} {e['src_label']}"
                    for e in edges
                    if e["source_id"] == n["id"] or e["target_id"] == n["id"]
                ]
                scored.append({"label": n["label"], "entity": n["entity"], "score": round(sim, 3), "connections": conns[:4]})
        scored.sort(key=lambda x: x["score"], reverse=True)
        top = scored[:top_k]
        if not top:
            return {"matches": [], "message": f"No semantic match for '{query}' in Cerebro graph."}
        summary = "; ".join(
            f"{m['label']}" + (f" ({', '.join(m['connections'])})" if m["connections"] else "")
            for m in top[:3]
        )
        return {"matches": top, "message": f"Cerebro recall: {summary}"}

    # ── 5. Safe Offline Folder Organizer + Undo ────────────────────────────────
    def organize_folder(self, folder_name: str = "downloads") -> Dict[str, Any]:
        target_name = "Desktop" if "desktop" in (folder_name or "").lower() else "Downloads"
        target_dir = Path.home() / target_name
        if not target_dir.exists() or not target_dir.is_dir():
            return {"moved": 0, "message": f"Folder '{target_name}' does not exist, Sir."}

        moves: List[Dict[str, str]] = []
        for entry in sorted(target_dir.iterdir()):
            if not entry.is_file() or entry.name.startswith("."):
                continue
            ext = entry.suffix.lower()
            dest_cat = "Other"
            for cat, exts in ORGANIZE_CATEGORIES.items():
                if ext in exts:
                    dest_cat = cat
                    break
            dest_dir = target_dir / dest_cat
            dest_dir.mkdir(exist_ok=True)
            dest_path = dest_dir / entry.name
            if dest_path.exists():
                stem = entry.stem
                dest_path = dest_dir / f"{stem}_{int(time.time())}{ext}"
            try:
                shutil.move(str(entry), str(dest_path))
                moves.append({"src": str(entry), "dst": str(dest_path)})
            except Exception:
                pass

        if moves:
            with self.db.connect() as conn:
                conn.execute(
                    "INSERT INTO offline_undo_log (kind, payload_json) VALUES ('organize_folder', ?);",
                    (json.dumps(moves),),
                )
                conn.commit()
        return {
            "folder": target_name,
            "moved": len(moves),
            "message": f"Organized {len(moves)} file(s) inside {target_name} into categorized folders, Sir." if moves else f"{target_name} is already neatly organized, Sir.",
        }

    def undo_last_organize(self) -> Dict[str, Any]:
        with self.db.connect() as conn:
            row = conn.execute("SELECT id, payload_json FROM offline_undo_log WHERE kind = 'organize_folder' ORDER BY id DESC LIMIT 1;").fetchone()
            if not row:
                return {"restored": 0, "message": "Nothing to undo from folder organization, Sir."}
            moves = json.loads(str(row["payload_json"]))
            conn.execute("DELETE FROM offline_undo_log WHERE id = ?;", (row["id"],))
            conn.commit()
        restored = 0
        for m in moves:
            dst, src = Path(m["dst"]), Path(m["src"])
            if dst.exists() and not src.exists():
                try:
                    shutil.move(str(dst), str(src))
                    restored += 1
                except Exception:
                    pass
        return {"restored": restored, "message": f"Restored {restored} file(s) back to original positions, Sir."}

    # ── 6. Offline Clipboard Set / Clear ───────────────────────────────────────
    @staticmethod
    def set_clipboard(text: str) -> bool:
        sys_p = platform.system()
        try:
            if sys_p == "Darwin":
                subprocess.run(["/usr/bin/pbcopy"], input=text, text=True, timeout=2, check=True)
                return True
            if sys_p == "Windows":
                safe = text.replace("'", "''")
                subprocess.run(["powershell", "-NoProfile", "-Command", f"Set-Clipboard -Value '{safe}'"], timeout=3, check=True)
                return True
            for cmd in (["wl-copy"], ["xclip", "-selection", "clipboard"], ["xsel", "-ib"]):
                if shutil.which(cmd[0]):
                    subprocess.run(cmd, input=text, text=True, timeout=2, check=True)
                    return True
        except Exception:
            pass
        return False
