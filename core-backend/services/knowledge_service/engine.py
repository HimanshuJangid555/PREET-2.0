"""Personal Knowledge Brain: folder-scoped document indexing and source-cited Q&A."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, List, Optional

from db.database import Database

TEXT_EXTENSIONS = {".md", ".txt", ".py", ".ts", ".tsx", ".js", ".json", ".swift", ".cs", ".kt", ".yaml", ".yml"}


BUILTIN_KNOWLEDGE = {
    "creator": "I was created by Himanshu Sharma under HJ as an offline-first multi-device AI assistant.",
    "himanshu sharma": "Himanshu Sharma is my creator and the developer behind HJ · PREET.",
    "preet": "HJ · PREET is an offline-first multi-device personal AI assistant working across macOS, Windows, Linux, Android, and iOS.",
    "shortcuts": "You can say copy, paste, cut, select all, undo, save, new tab, close tab, find (Ctrl+F), zoom in, zoom out, or minimize.",
    "python": "Python is a high-level programming language created by Guido van Rossum, known for readability, AI/ML, backend servers, and automation.",
    "ai": "Artificial Intelligence (AI) enables software to understand speech, automate tasks, answer questions, and assist owners locally without cloud dependency.",
    "api": "An API (Application Programming Interface) defines clean contracts allowing software modules or companion devices to communicate safely.",
    "encryption": "Encryption transforms readable data into ciphertext using cryptographic keys (like AES or TLS) so unauthorized viewers cannot read it.",
    "firewall": "A firewall monitors and filters incoming and outgoing network traffic based on security rules to block unauthorized access.",
    "ip": "An IP address identifies a device on a local network or the internet; PREET masks your local IP by default until you click View.",
    "cpu": "The CPU (Central Processing Unit) executes instructions across its physical and logical cores.",
    "ram": "RAM (Random Access Memory) provides fast temporary workspace for running apps; PREET auto-switches to Low-End Fast Mode on <=4GB RAM devices.",
    "algorithm": "An algorithm is a step-by-step finite procedure for solving a problem, sorting data, or planning actions deterministically.",
    "database": "A database stores structured data durably. PREET uses local SQLite with FTS5 full-text search so your reminders, notes, and facts persist completely offline.",
    "security": "PREET keeps all voice, memory, reminders, and device logs local by default, masks your IP until revealed, and enforces risk-based approval on sensitive actions.",
    "battery": "To save battery on laptops and phones, PREET uses Performance Mode (capped FPS, zero idle polling overhead, and zero bundled heavy cloud listeners).",
    "speech": "PREET uses local acoustic noise gating (high-pass filter + adaptive RMS threshold) paired with macOS SFSpeechRecognizer / Windows Speech / Vosk / whisper.cpp when installed.",
    "cloud": "PREET follows a local-first rule: core voice, reminders, alarms, math, knowledge, and OS controls work 100% offline with zero internet or API keys.",
    "productivity": "You can set alarms ('alarm for 6:30 am'), date/weekday reminders ('remind me Tuesday Dec 15 at 4pm'), daily notes/tasks, and review overdue work anytime.",
}


class KnowledgeBrainService:
    """Indexes approved document folders into SQLite FTS5, stores personal facts, and answers offline queries."""

    def __init__(self, db: Database) -> None:
        self.db = db
        with self.db.connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS knowledge_facts (
                    key TEXT PRIMARY KEY,
                    fact TEXT NOT NULL,
                    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
                );
                """
            )
            conn.commit()

    def remember_fact(self, raw_fact: str) -> Dict[str, Any]:
        clean = " ".join(raw_fact.strip().split())
        if not clean:
            return {"saved": False, "answer": "Please tell me what you'd like me to remember, Sir."}
        words = [w for w in clean.lower().split() if w.isalnum() and len(w) >= 3]
        key = "_".join(words[:4]) if words else "fact"
        with self.db.connect() as conn:
            conn.execute(
                """
                INSERT INTO knowledge_facts (key, fact, updated_at) VALUES (?, ?, datetime('now'))
                ON CONFLICT(key) DO UPDATE SET fact = excluded.fact, updated_at = datetime('now');
                """,
                (key, clean),
            )
            conn.commit()
        return {"saved": True, "key": key, "fact": clean, "answer": f"Got it, Sir. I'll remember: '{clean}'."}

    def recall_or_answer(self, question: str) -> Optional[Dict[str, Any]]:
        low = question.lower().strip()
        # 1. Check user-taught SQLite facts first
        with self.db.connect() as conn:
            rows = conn.execute("SELECT key, fact FROM knowledge_facts ORDER BY updated_at DESC;").fetchall()
        q_tokens = {
            "".join(ch for ch in w if ch.isalnum())
            for w in low.split()
            if len(w) >= 3 and w not in {"what", "where", "when", "who", "tell", "about", "remember", "did", "say", "preet", "your", "the", "that"}
        }
        best_fact = None
        best_score = 0
        for r in rows:
            fact_txt = str(r["fact"])
            f_toks = {"".join(ch for ch in w if ch.isalnum()) for w in fact_txt.lower().split() if len(w) >= 3}
            overlap = len(q_tokens & f_toks)
            if overlap > best_score:
                best_score = overlap
                best_fact = fact_txt
        if best_fact and best_score >= 1:
            return {"query": question, "matches": [{"title": "Saved Memory", "excerpt": best_fact}], "answer": f"From your saved memory, Sir: {best_fact}"}

        # 2. Check built-in offline knowledge base
        for topic, ans in BUILTIN_KNOWLEDGE.items():
            if topic in low or (topic == "creator" and any(k in low for k in ("who created", "creator", "who made", "developed you", "built you"))):
                return {"query": question, "matches": [{"title": topic.upper(), "excerpt": ans}], "answer": ans}
        return None

    def index_approved_folder(self, device_id: str, folder_id: str, folder_path: str) -> int:
        resolved = Path(folder_path).expanduser().resolve()
        if not resolved.exists() or not resolved.is_dir():
            return 0

        indexed_count = 0
        with self.db.connect() as conn:
            for root, dirs, files in os.walk(resolved):
                # Skip heavy dependency/build directories
                dirs[:] = [d for d in dirs if d not in {"node_modules", ".git", "target", "__pycache__", "build", ".gradle"}]
                for fname in files:
                    fpath = Path(root) / fname
                    if fpath.suffix.lower() not in TEXT_EXTENSIONS:
                        continue
                    try:
                        if fpath.stat().st_size > 256_000:
                            continue
                        content = fpath.read_text(encoding="utf-8", errors="ignore")
                    except Exception:
                        continue
                    snippet = " ".join(content.split())[:1500]
                    conn.execute(
                        "INSERT INTO knowledge_fts (device_id, folder_id, path, title, snippet) VALUES (?, ?, ?, ?, ?);",
                        (device_id, folder_id, str(fpath), fname, snippet),
                    )
                    indexed_count += 1
            conn.commit()
        return indexed_count

    def query(self, question: str, limit: int = 5) -> Dict[str, Any]:
        remembered = self.recall_or_answer(question)
        if remembered and remembered.get("matches") and remembered["matches"][0].get("title") == "Saved Memory":
            return remembered
        tokens = [
            "".join(ch for ch in w if ch.isalnum() or ch in ("_", "-"))
            for w in question.lower().split()
        ]
        stop = {"what", "where", "how", "kya", "kahan", "hai", "meri", "mere", "maine", "the", "is", "in", "ko", "ki", "ka", "dikhao", "show", "find", "tell"}
        keywords = [t for t in tokens if len(t) >= 3 and t not in stop]
        if not keywords:
            keywords = [t for t in tokens if len(t) >= 2]
        if not keywords:
            return {"query": question, "matches": [], "answer": "Approved folders mein search karne ke liye koi keyword dein."}

        fts_expr = " OR ".join(f"{k}*" for k in keywords[:6])
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT device_id, folder_id, path, title, snippet FROM knowledge_fts WHERE knowledge_fts MATCH ? LIMIT ?;",
                (fts_expr, limit),
            ).fetchall()

        matches = [
            {
                "title": str(r["title"]),
                "path": str(r["path"]),
                "device_id": str(r["device_id"]),
                "excerpt": str(r["snippet"])[:260],
            }
            for r in rows
        ]

        if not matches:
            built_in = self.recall_or_answer(question)
            if built_in:
                return built_in
            return {
                "query": question,
                "matches": [],
                "answer": f"No saved document matched '{question}' yet, Sir. Say 'remember <fact>' to teach me.",
            }

        top_sources = ", ".join(m["title"] for m in matches[:3])
        return {
            "query": question,
            "matches": matches,
            "answer": f"Found {len(matches)} source-cited match(es): {top_sources}. Top source: {matches[0]['path']}",
        }
