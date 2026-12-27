"""Reminder, Alarm, Date/Weekday Scheduler & Persistent Pending Work Service for PREET Core."""

from __future__ import annotations

import calendar
import datetime as dt
import re
import uuid
from typing import Any, Dict, List, Optional, Tuple

from db.database import Database

WEEKDAYS = {
    "monday": 0,
    "mon": 0,
    "somwar": 0,
    "tuesday": 1,
    "tue": 1,
    "tues": 1,
    "mangalwar": 1,
    "wednesday": 2,
    "wed": 2,
    "budhwar": 2,
    "thursday": 3,
    "thu": 3,
    "thurs": 3,
    "guruwar": 3,
    "friday": 4,
    "fri": 4,
    "shukrawar": 4,
    "saturday": 5,
    "sat": 5,
    "shaniwar": 5,
    "sunday": 6,
    "sun": 6,
    "raviwar": 6,
}

MONTHS = {
    "january": 1,
    "jan": 1,
    "february": 2,
    "feb": 2,
    "march": 3,
    "mar": 3,
    "april": 4,
    "apr": 4,
    "may": 5,
    "june": 6,
    "jun": 6,
    "july": 7,
    "jul": 7,
    "august": 8,
    "aug": 8,
    "september": 9,
    "sep": 9,
    "sept": 9,
    "october": 10,
    "oct": 10,
    "november": 11,
    "nov": 11,
    "december": 12,
    "dec": 12,
}


class ReminderService:
    """Parses relative, today/tomorrow, weekday, specific month/date/time reminders & alarms, and persists unfinished work."""

    def __init__(self, db: Database) -> None:
        self.db = db
        self._ensure_columns()

    def _ensure_columns(self) -> None:
        with self.db.connect() as conn:
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(reminders);").fetchall()}
            if "kind" not in cols:
                conn.execute("ALTER TABLE reminders ADD COLUMN kind TEXT NOT NULL DEFAULT 'reminder';")
            if "next_follow_up_at" not in cols:
                conn.execute("ALTER TABLE reminders ADD COLUMN next_follow_up_at TEXT;")
            if "re_remind_count" not in cols:
                conn.execute("ALTER TABLE reminders ADD COLUMN re_remind_count INTEGER NOT NULL DEFAULT 0;")
            conn.commit()

    @staticmethod
    def _extract_time_of_day(text: str) -> Tuple[int, int, bool]:
        low = text.lower()
        # Priority 1: explicit time with AM/PM/baje or HH:MM ("4:30 pm", "6 am", "19:45")
        m = re.search(r"\b(\d{1,2}):(\d{2})\s*(am|pm|baje)?\b", low)
        if not m:
            m = re.search(r"\b(\d{1,2})\s*(am|pm|baje|o'clock)\b", low)
        if not m:
            m = re.search(r"\bat\s+(\d{1,2})(?::(\d{2}))?\b", low)
        if m:
            hour = int(m.group(1))
            has_colon = ":" in m.group(0)
            minute = int(m.group(2)) if (has_colon and m.lastindex and m.lastindex >= 2 and m.group(2)) else 0
            mer = ""
            for gi in range(2, (m.lastindex or 1) + 1):
                val = (m.group(gi) or "").lower()
                if val in {"am", "pm", "baje", "o'clock"}:
                    mer = val
                    break
            if mer == "pm" and hour < 12:
                hour += 12
            elif mer == "am" and hour == 12:
                hour = 0
            elif mer == "baje" or (not mer and hour < 12 and any(w in low for w in ("evening", "night", "shaam", "sham", "raat"))):
                if any(w in low for w in ("shaam", "sham", "raat", "evening", "night")) and hour < 12:
                    hour += 12
            hour = max(0, min(23, hour))
            minute = max(0, min(59, minute))
            return hour, minute, True
        if "morning" in low or "subah" in low:
            return 8, 0, True
        if "afternoon" in low or "dopahar" in low:
            return 13, 0, True
        if "evening" in low or "shaam" in low:
            return 18, 0, True
        if "night" in low or "raat" in low:
            return 21, 0, True
        return 9, 0, False

    @classmethod
    def _extract_explicit_month_date(cls, low: str, now: dt.datetime) -> Optional[dt.date]:
        month_names = "|".join(sorted(MONTHS.keys(), key=len, reverse=True))
        # Match "15 December 2026" or "15th Dec"
        m1 = re.search(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?({month_names})(?:\s+(\d{{4}}))?\b", low)
        # Match "December 15 2026" or "Dec 15th"
        m2 = re.search(rf"\b({month_names})\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:\s*,?\s*(\d{{4}}))?\b", low)
        # Match numeric date "15/12/2026" or "15-12"
        m3 = re.search(r"\b(\d{1,2})[/-](\d{1,2})(?:[/-](\d{2,4}))?\b", low)

        day: Optional[int] = None
        month: Optional[int] = None
        year: Optional[int] = None
        if m1:
            day = int(m1.group(1))
            month = MONTHS[m1.group(2)]
            year = int(m1.group(3)) if m1.group(3) else None
        elif m2:
            month = MONTHS[m2.group(1)]
            day = int(m2.group(2))
            year = int(m2.group(3)) if m2.group(3) else None
        elif m3:
            day = int(m3.group(1))
            month = int(m3.group(2))
            if m3.group(3):
                y = int(m3.group(3))
                year = y + 2000 if y < 100 else y

        if day is None or month is None or not (1 <= month <= 12):
            return None

        target_year = year or now.year
        max_day = calendar.monthrange(target_year, month)[1]
        day = max(1, min(max_day, day))
        candidate = dt.date(target_year, month, day)
        if year is None and candidate < now.date():
            next_max = calendar.monthrange(now.year + 1, month)[1]
            candidate = dt.date(now.year + 1, month, min(day, next_max))
        return candidate

    @classmethod
    def parse_schedule(cls, raw_text: str, now: Optional[dt.datetime] = None) -> Tuple[dt.datetime, str, Optional[int], str]:
        now = now or dt.datetime.now()
        low = raw_text.lower()

        # 1. Relative minutes/hours/seconds: "in 10 minutes", "after 2 hours", "5 minute baad"
        rel_m = re.search(r"\b(?:in|after\s+)?\s*(\d{1,3})\s*(min|mins|minute|minutes|hr|hrs|hour|hours|sec|secs|second|seconds)\b", low)
        if rel_m and any(k in low for k in ("in ", "baad", "after", "timer", "from now")):
            qty = int(rel_m.group(1))
            unit = rel_m.group(2)
            if unit.startswith("sec"):
                due = now + dt.timedelta(seconds=qty)
            elif unit.startswith("h"):
                due = now + dt.timedelta(hours=qty)
            else:
                due = now + dt.timedelta(minutes=qty)
            return due, "once", None, cls._clean_message(raw_text)

        hour, minute, has_time = cls._extract_time_of_day(raw_text)
        recurrence = "once"
        weekday_idx: Optional[int] = None

        # 2. Specific Month + Date ("Tuesday December 15 at 4:30 pm", "25 March at 9am")
        explicit_date = cls._extract_explicit_month_date(low, now)
        if explicit_date is not None:
            due = dt.datetime.combine(explicit_date, dt.time(hour, minute, 0))
            if due <= now and re.search(r"\b\d{4}\b", low) is None:
                due = dt.datetime(explicit_date.year + 1, explicit_date.month, explicit_date.day, hour, minute, 0)
            return due, "once", explicit_date.weekday(), cls._clean_message(raw_text)

        # 3. Daily / Tomorrow / Weekday / Default
        if any(w in low for w in ("daily", "every day", "everyday", "roz", "roj", "har din")):
            recurrence = "daily"
            due = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
            if due <= now:
                due += dt.timedelta(days=1)
        elif any(w in low for w in ("tomorrow", "kal")):
            due = (now + dt.timedelta(days=1)).replace(hour=hour, minute=minute, second=0, microsecond=0)
        else:
            toks = re.findall(r"[a-z]+", low)
            matched_wd = next((WEEKDAYS[t] for t in toks if t in WEEKDAYS), None)
            if matched_wd is not None:
                weekday_idx = matched_wd
                recurrence = "weekly" if ("every" in low or "har" in low) else "once"
                days_ahead = (matched_wd - now.weekday()) % 7
                due = (now + dt.timedelta(days=days_ahead)).replace(hour=hour, minute=minute, second=0, microsecond=0)
                if due <= now:
                    due += dt.timedelta(days=7)
            elif has_time:
                due = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
                if due <= now:
                    due += dt.timedelta(days=1)
            else:
                due = now + dt.timedelta(hours=1)

        return due, recurrence, weekday_idx, cls._clean_message(raw_text)

    @staticmethod
    def _clean_message(raw_text: str) -> str:
        month_words = "|".join(sorted(MONTHS.keys(), key=len, reverse=True))
        wd_words = "|".join(sorted(WEEKDAYS.keys(), key=len, reverse=True))
        msg = re.sub(
            r"\b(hey preet|preet|sir|set a reminder|set reminder|remind me my work|remind me|reminder|set an alarm|set alarm|alarm|wake me up|yaad dilana|yaad dila|daily|every day|everyday|every|roz|roj|today|aaj|tomorrow|kal|next|for|at|on|in|about|to|ki|after|baad)\b",
            " ",
            raw_text,
            flags=re.IGNORECASE,
        )
        msg = re.sub(rf"\b({wd_words}|{month_words})\b", " ", msg, flags=re.IGNORECASE)
        msg = re.sub(r"\b\d{1,2}(?::\d{2})?\s*(am|pm|baje|o'clock|min|mins|minute|minutes|hr|hrs|hour|hours|sec|secs|second|seconds)?\b", " ", msg, flags=re.IGNORECASE)
        msg = re.sub(r"\b\d{1,2}(?:st|nd|rd|th)?\b", " ", msg, flags=re.IGNORECASE)
        msg = re.sub(r"\b(?:am|pm|baje|o'clock)\b", " ", msg, flags=re.IGNORECASE)
        msg = re.sub(r"\b20\d{2}\b", " ", msg)
        cleaned = re.sub(r"\s+", " ", msg).strip(" ,.-:/")
        if not cleaned:
            return "Alarm" if "alarm" in raw_text.lower() or "wake" in raw_text.lower() else "Pending Work Reminder"
        return cleaned

    def create_reminder(self, raw_text: str, now: Optional[dt.datetime] = None, kind: str = "reminder") -> Dict[str, Any]:
        due, recurrence, weekday_idx, message = self.parse_schedule(raw_text, now=now)
        rid = str(uuid.uuid4())
        due_iso = due.isoformat()
        with self.db.connect() as conn:
            conn.execute(
                """
                INSERT INTO reminders (reminder_id, message, due_at, recurrence, weekday, status, kind, re_remind_count)
                VALUES (?, ?, ?, ?, ?, 'pending', ?, 0);
                """,
                (rid, message, due_iso, recurrence, weekday_idx, kind),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM reminders WHERE reminder_id = ?;", (rid,)).fetchone()
        return dict(row) if row else {}

    def list_reminders(self, kind: Optional[str] = None, include_completed: bool = False) -> List[Dict[str, Any]]:
        with self.db.connect() as conn:
            if kind and not include_completed:
                rows = conn.execute("SELECT * FROM reminders WHERE kind = ? AND status != 'completed' ORDER BY due_at ASC;", (kind,)).fetchall()
            elif not include_completed:
                rows = conn.execute("SELECT * FROM reminders WHERE status != 'completed' ORDER BY due_at ASC;").fetchall()
            else:
                rows = conn.execute("SELECT * FROM reminders ORDER BY due_at ASC;").fetchall()
        return [dict(r) for r in rows]

    def list_overdue_or_pending_work(self) -> List[Dict[str, Any]]:
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM reminders WHERE status IN ('overdue', 'pending') ORDER BY CASE WHEN status='overdue' THEN 0 ELSE 1 END, due_at ASC;"
            ).fetchall()
        return [dict(r) for r in rows]

    def complete_reminder(self, query: str = "", index: Optional[int] = None) -> Optional[Dict[str, Any]]:
        active = self.list_reminders(include_completed=False)
        if not active:
            return None
        target: Optional[Dict[str, Any]] = None
        if index is not None and 1 <= index <= len(active):
            target = active[index - 1]
        elif query.strip():
            q_toks = {t for t in re.findall(r"[a-z0-9]+", query.lower()) if t not in {"complete", "done", "finish", "finished", "mark", "my", "work", "task", "reminder", "alarm", "the"}}
            best_score = 0
            for item in active:
                m_toks = set(re.findall(r"[a-z0-9]+", str(item["message"]).lower()))
                score = len(q_toks & m_toks)
                if score > best_score:
                    best_score = score
                    target = item
            if not target and not q_toks:
                # Default to oldest overdue item or first active
                target = next((x for x in active if x.get("status") == "overdue"), active[0])
        else:
            target = next((x for x in active if x.get("status") == "overdue"), active[0])
        if not target:
            return None
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE reminders SET status = 'completed', last_triggered_at = ? WHERE reminder_id = ?;",
                (dt.datetime.now().isoformat(), target["reminder_id"]),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM reminders WHERE reminder_id = ?;", (target["reminder_id"],)).fetchone()
        return dict(row) if row else target

    def process_due_reminders(self, now: Optional[dt.datetime] = None) -> List[Dict[str, Any]]:
        now = now or dt.datetime.now()
        due_items: List[Dict[str, Any]] = []
        with self.db.connect() as conn:
            rows = conn.execute("SELECT * FROM reminders WHERE status IN ('pending', 'overdue');").fetchall()
            for row in rows:
                status = str(row["status"])
                due_dt = dt.datetime.fromisoformat(row["due_at"])
                follow_at = dt.datetime.fromisoformat(row["next_follow_up_at"]) if row["next_follow_up_at"] else None
                cnt = int(row["re_remind_count"] or 0)

                if status == "pending" and due_dt <= now:
                    item = dict(row)
                    due_items.append(item)
                    if row["recurrence"] == "daily":
                        next_due = (due_dt + dt.timedelta(days=1)).isoformat()
                        conn.execute(
                            "UPDATE reminders SET due_at = ?, last_triggered_at = ? WHERE reminder_id = ?;",
                            (next_due, now.isoformat(), row["reminder_id"]),
                        )
                    elif row["recurrence"] == "weekly":
                        next_due = (due_dt + dt.timedelta(days=7)).isoformat()
                        conn.execute(
                            "UPDATE reminders SET due_at = ?, last_triggered_at = ? WHERE reminder_id = ?;",
                            (next_due, now.isoformat(), row["reminder_id"]),
                        )
                    else:
                        # Persistent uncompleted work tracking: keeps reminding every 15 mins until completed!
                        follow_iso = (now + dt.timedelta(minutes=15)).isoformat()
                        conn.execute(
                            "UPDATE reminders SET status = 'overdue', last_triggered_at = ?, next_follow_up_at = ?, re_remind_count = 1 WHERE reminder_id = ?;",
                            (now.isoformat(), follow_iso, row["reminder_id"]),
                        )
                elif status == "overdue" and follow_at and follow_at <= now and cnt < 4:
                    item = dict(row)
                    item["is_follow_up"] = True
                    due_items.append(item)
                    follow_iso = (now + dt.timedelta(minutes=15)).isoformat()
                    conn.execute(
                        "UPDATE reminders SET last_triggered_at = ?, next_follow_up_at = ?, re_remind_count = ? WHERE reminder_id = ?;",
                        (now.isoformat(), follow_iso, cnt + 1, row["reminder_id"]),
                    )
            conn.commit()
        return due_items

    def create_alert(self, category: str, severity: str, title: str, message: str, device_id: Optional[str] = None) -> Dict[str, Any]:
        aid = str(uuid.uuid4())
        with self.db.connect() as conn:
            conn.execute(
                """
                INSERT INTO alerts (alert_id, category, severity, title, message, device_id)
                VALUES (?, ?, ?, ?, ?, ?);
                """,
                (aid, category, severity, title, message, device_id),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM alerts WHERE alert_id = ?;", (aid,)).fetchone()
        return dict(row) if row else {}

    def list_alerts(self, only_unacked: bool = False) -> List[Dict[str, Any]]:
        with self.db.connect() as conn:
            if only_unacked:
                rows = conn.execute("SELECT * FROM alerts WHERE acknowledged = 0 ORDER BY created_at DESC LIMIT 50;").fetchall()
            else:
                rows = conn.execute("SELECT * FROM alerts ORDER BY created_at DESC LIMIT 50;").fetchall()
        return [dict(r) for r in rows]

    def ack_alert(self, alert_id: str) -> None:
        with self.db.connect() as conn:
            conn.execute("UPDATE alerts SET acknowledged = 1 WHERE alert_id = ?;", (alert_id,))
            conn.commit()
