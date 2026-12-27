"""Contacts, Numbered Disambiguation, Busy Mode, 3rd-Call Urgent Ring & Call Summary Service."""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Any, Dict, List, Optional

from db.database import Database


class CallService:
    """Manages contacts, numbered duplicate selection, Busy Mode, and urgent 3rd-call alerts."""

    def __init__(self, db: Database) -> None:
        self.db = db
        self.busy_active: bool = False
        self.busy_until: Optional[dt.datetime] = None
        self.busy_started_at: Optional[dt.datetime] = None

    def add_contact(self, name: str, phone: str) -> Dict[str, Any]:
        cid = str(uuid.uuid4())
        with self.db.connect() as conn:
            conn.execute("INSERT INTO contacts (contact_id, name, phone) VALUES (?, ?, ?);", (cid, name.strip(), phone.strip()))
            conn.commit()
        return {"contact_id": cid, "name": name.strip(), "phone": phone.strip()}

    def list_contacts(self) -> List[Dict[str, Any]]:
        with self.db.connect() as conn:
            rows = conn.execute("SELECT * FROM contacts ORDER BY name ASC;").fetchall()
        return [dict(r) for r in rows]

    def find_contacts(self, query: str) -> List[Dict[str, Any]]:
        q = query.strip().lower()
        return [c for c in self.list_contacts() if q in c["name"].lower() or q in c["phone"]]

    def start_busy_mode(self, minutes: Optional[int] = None) -> Dict[str, Any]:
        now = dt.datetime.now(dt.timezone.utc)
        self.busy_active = True
        self.busy_started_at = now
        self.busy_until = (now + dt.timedelta(minutes=minutes)) if minutes else None
        return {
            "busy": True,
            "started_at": now.isoformat(),
            "until": self.busy_until.isoformat() if self.busy_until else None,
        }

    def end_busy_and_summarize(self) -> Dict[str, Any]:
        since = self.busy_started_at or (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=12))
        self.busy_active = False
        self.busy_until = None
        self.busy_started_at = None

        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT caller_name, caller_number, source_app, created_at FROM call_events WHERE during_busy = 1 AND created_at >= ? ORDER BY created_at ASC;",
                (since.strftime("%Y-%m-%d %H:%M:%S"),),
            ).fetchall()

        counts: Dict[str, Dict[str, Any]] = {}
        unknown_numbers: List[str] = []
        for r in rows:
            name = r["caller_name"]
            num = r["caller_number"]
            src = r["source_app"]
            key = f"{name}|{num}|{src}"
            if name.lower() in {"unknown", ""}:
                unknown_numbers.append(num)
            if key not in counts:
                counts[key] = {"name": name, "number": num, "source": src, "count": 0}
            counts[key]["count"] += 1

        items = list(counts.values())
        if not items:
            summary = "Sir, nobody called while you were busy."
        else:
            parts = []
            for it in items:
                label = it["name"] if it["name"].lower() != "unknown" else f"unknown number {it['number']}"
                parts.append(f"{label} ({it['count']}x via {it['source']})")
            summary = "Sir, while you were busy, calls came from: " + ", ".join(parts) + "."
            if unknown_numbers:
                summary += f" Unknown numbers: {', '.join(set(unknown_numbers))}."

        return {"busy": False, "summary": summary, "callers": items, "total_calls": len(rows)}

    def record_incoming_call(self, caller_name: str, caller_number: str, source_app: str = "phone") -> Dict[str, Any]:
        # Expire timed busy mode automatically if past deadline
        if self.busy_active and self.busy_until and dt.datetime.now(dt.timezone.utc) > self.busy_until:
            self.busy_active = False

        now = dt.datetime.now(dt.timezone.utc)
        window_start = (now - dt.timedelta(minutes=20)).strftime("%Y-%m-%d %H:%M:%S")
        with self.db.connect() as conn:
            prev_row = conn.execute(
                """
                SELECT COUNT(*) AS cnt FROM call_events
                WHERE (caller_number = ? OR (caller_name != 'Unknown' AND caller_name = ?))
                  AND created_at >= ?;
                """,
                (caller_number, caller_name, window_start),
            ).fetchone()
            call_count = (int(prev_row["cnt"]) if prev_row else 0) + 1
            urgent = self.busy_active and call_count >= 3
            eid = str(uuid.uuid4())
            conn.execute(
                """
                INSERT INTO call_events (event_id, caller_name, caller_number, source_app, during_busy, call_count_in_window, urgent_triggered)
                VALUES (?, ?, ?, ?, ?, ?, ?);
                """,
                (eid, caller_name or "Unknown", caller_number, source_app, int(self.busy_active), call_count, int(urgent)),
            )
            conn.commit()

        busy_reply = (
            "Sir is busy right now and will call you back shortly. / Sir abhi busy hain, thodi der mein call karenge."
            if self.busy_active
            else None
        )
        urgent_alert = (
            f"Sir, I think something is urgent — {caller_name or caller_number} has called you {call_count} times via {source_app}."
            if urgent
            else None
        )
        return {
            "event_id": eid,
            "caller_name": caller_name or "Unknown",
            "caller_number": caller_number,
            "source_app": source_app,
            "during_busy": self.busy_active,
            "call_count": call_count,
            "urgent_ring": urgent,
            "urgent_message": urgent_alert,
            "auto_reply_text": busy_reply,
        }
