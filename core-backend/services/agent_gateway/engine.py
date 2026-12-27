"""Authenticated Agent Gateway: executes typed actions through platform and core intelligence agents."""

from __future__ import annotations

import json
import os
import platform
import subprocess
import sys
import urllib.request
from pathlib import Path
from typing import Optional

from schemas.contracts import AgentResponse, TypedAction
from services.audit_service.engine import AuditAndMemoryService
from services.auth_service.engine import AuthAndProfileService
from services.call_service.engine import CallService
from services.context_service.engine import ContextEngine
from services.device_service.engine import DeviceService
from services.goal_service.engine import GoalAndMultiAgentOrchestrator
from services.knowledge_service.engine import KnowledgeBrainService
from services.offline_suite.engine import OfflineSuiteService, WORKSPACE_PRESETS
from services.proactive_service.engine import ProactiveAndDiagnosticsService
from services.process_monitor.engine import ProcessMonitorService
from services.reminder_service.engine import ReminderService
from services.resource_service.engine import ResourceService


class AgentGateway:
    """Dispatches validated TypedAction payloads to paired local/LAN agents or Core engines."""

    def __init__(
        self,
        device_service: DeviceService,
        audit_service: AuditAndMemoryService,
        auth_service: AuthAndProfileService,
        context_service: ContextEngine,
        calls_service: CallService,
        resources: ResourceService,
        knowledge: KnowledgeBrainService,
        diagnostics: ProactiveAndDiagnosticsService,
        goals: GoalAndMultiAgentOrchestrator,
        processes: ProcessMonitorService,
        reminders: ReminderService,
        storage_root: Path,
        macos_agent_bin: Optional[Path] = None,
    ) -> None:
        self.devices = device_service
        self.audit = audit_service
        self.auth = auth_service
        self.context = context_service
        self.calls = calls_service
        self.resources = resources
        self.knowledge = knowledge
        self.diagnostics = diagnostics
        self.goals = goals
        self.processes = processes
        self.reminders = reminders
        self.storage_root = storage_root
        self.offline = OfflineSuiteService(self.devices.db, Path(__file__).resolve().parents[3])
        self.on_timer_expire = None
        if macos_agent_bin is None:
            default_bin = Path(__file__).resolve().parents[3] / "device-agents" / "macos" / "PreetMacAgent"
            self.macos_agent_bin = default_bin
        else:
            self.macos_agent_bin = macos_agent_bin

    def execute_action(self, action: TypedAction) -> AgentResponse:
        # 1. Core-level System Information, Devices, Diagnostics, Knowledge & Goal Mode
        if action.capability == "assistant.chat":
            import datetime as _dt

            q = str(action.parameters.get("query", ""))
            low = q.lower()
            unmatched = bool(action.parameters.get("unmatched", False))
            prof = self.auth.get_profile()
            owner_first = str(prof.get("display_name") or "Himanshu").split()[0]
            nick = str(prof.get("nickname") or "Sir").strip()
            call_you = nick if nick.lower() != "sir" else "Sir"
            snap = self.resources.snapshot(self.storage_root, macos_agent_exists=self.macos_agent_bin.exists())
            mem = snap.get("memory", {})
            cpu = snap.get("processor", {})
            now = _dt.datetime.now()
            emotion = "warm"

            pct_a = action.parameters.get("pct_a")
            pct_b = action.parameters.get("pct_b")
            if pct_a is not None and pct_b is not None:
                val = (float(pct_a) / 100.0) * float(pct_b)
                ans = str(int(val)) if val.is_integer() else f"{val:.4g}"
                msg = f"{pct_a:g}% of {pct_b:g} is {ans}, {call_you}."
                return AgentResponse(task_id=action.task_id, status="succeeded", verified=True, message=msg, data={"spoken_reply": msg, "emotion": "happy"})

            unit_val = action.parameters.get("unit_val")
            u_from = str(action.parameters.get("unit_from", "")).lower().rstrip("s")
            u_to = str(action.parameters.get("unit_to", "")).lower().rstrip("s")
            if unit_val is not None and u_from and u_to:
                v = float(unit_val)
                aliases = {"kilometer": "km", "mile": "mi", "meter": "m", "kilogram": "kg", "pound": "lb", "gram": "g", "celsius": "c", "fahrenheit": "f", "hour": "hr", "minute": "min", "second": "sec"}
                uf = aliases.get(u_from, u_from)
                ut = aliases.get(u_to, u_to)
                conv = None
                if (uf, ut) == ("km", "mi"): conv = v * 0.621371
                elif (uf, ut) == ("mi", "km"): conv = v * 1.60934
                elif (uf, ut) == ("km", "m"): conv = v * 1000.0
                elif (uf, ut) == ("kg", "lb"): conv = v * 2.20462
                elif (uf, ut) == ("lb", "kg"): conv = v / 2.20462
                elif (uf, ut) == ("kg", "g"): conv = v * 1000.0
                elif (uf, ut) == ("c", "f"): conv = (v * 9.0 / 5.0) + 32.0
                elif (uf, ut) == ("f", "c"): conv = (v - 32.0) * 5.0 / 9.0
                elif (uf, ut) == ("gb", "mb"): conv = v * 1024.0
                elif (uf, ut) == ("mb", "gb"): conv = v / 1024.0
                elif (uf, ut) == ("mb", "kb"): conv = v * 1024.0
                elif (uf, ut) == ("hr", "min"): conv = v * 60.0
                elif (uf, ut) == ("min", "sec"): conv = v * 60.0
                elif (uf, ut) == ("min", "hr"): conv = v / 60.0
                if conv is not None:
                    ans = str(int(conv)) if conv.is_integer() else f"{conv:.4g}"
                    msg = f"{v:g} {u_from} is {ans} {u_to}, {call_you}."
                    return AgentResponse(task_id=action.task_id, status="succeeded", verified=True, message=msg, data={"spoken_reply": msg, "emotion": "happy"})

            math_expr = str(action.parameters.get("math_expr", "")).strip()
            if math_expr:
                import ast, operator
                ops = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.Mod: operator.mod, ast.USub: operator.neg}
                def _safe_eval(node):
                    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
                        return float(node.value)
                    if isinstance(node, ast.BinOp) and type(node.op) in ops:
                        return ops[type(node.op)](_safe_eval(node.left), _safe_eval(node.right))
                    if isinstance(node, ast.UnaryOp) and type(node.op) in ops:
                        return ops[type(node.op)](_safe_eval(node.operand))
                    raise ValueError("unsafe")
                try:
                    val = _safe_eval(ast.parse(math_expr, mode="eval").body)
                    ans = str(int(val)) if val.is_integer() else f"{val:.4g}"
                    return AgentResponse(task_id=action.task_id, status="succeeded", verified=True, message=f"The answer is {ans}, {call_you}.", data={"spoken_reply": f"The answer is {ans}, {call_you}.", "emotion": "happy"})
                except Exception:
                    pass
            if unmatched:
                msg = f"Sorry {call_you}, I can't do that."
                emotion = "concerned"
            elif "joke" in low:
                msg = "Why do programmers prefer dark mode? Because light attracts bugs!"
                emotion = "happy"
            elif "motivat" in low:
                msg = f"Keep building, {owner_first}. Focused consistency beats everything!"
                emotion = "warm"
            elif "time" in low or "baje" in low or "samay" in low or "waqt" in low or "clock" in low:
                msg = f"{call_you}, it's {now.strftime('%I:%M %p')} right now."
            elif any(w in low for w in ("month",)) and "date" not in low:
                msg = f"{call_you}, it's {now.strftime('%B %Y')}."
            elif any(w in low for w in ("year",)) and "date" not in low:
                msg = f"{call_you}, this year is {now.strftime('%Y')}."
            elif any(w in low for w in ("date", "din", "today", "what day", "which day", "day today", "tarikh")):
                msg = f"{call_you}, today is {now.strftime('%A, %d %B %Y')}."
            elif any(w in low for w in ("bye", "goodbye", "see you", "take care", "tata")):
                msg = f"Goodbye, {owner_first}! Take care — I'll be right here whenever you call me."
                emotion = "warm"
            elif any(w in low for w in ("i am tired", "tired", "exhausted", "sleepy")):
                msg = f"Take a little rest, {owner_first}. Let me handle your tasks so you can relax."
                emotion = "caring"
            elif any(w in low for w in ("i am sad", "feeling low", "upset", "stressed")):
                msg = f"Hey {owner_first}, don't worry — I'm right here with you. Want me to play your favourite music?"
                emotion = "caring"
            elif any(w in low for w in ("i am happy", "feeling great", "excited")):
                msg = f"Hearing you happy makes me smile too, {owner_first}!"
                emotion = "excited"
            elif any(w in low for w in ("i am fine", "i'm fine", "i am good", "i'm good", "all good", "nice to meet")):
                msg = f"Glad to hear that, {owner_first}! How can I help you today?"
                emotion = "happy"
            elif any(w in low for w in ("miss you", "love you", "sweet", "cute")):
                msg = f"Aww, thank you {owner_first}! Always right beside you whenever you call me."
                emotion = "warm"
            elif any(w in low for w in ("sorry",)):
                msg = f"Please don't be sorry, {owner_first}. Everything is completely fine."
                emotion = "caring"
            elif any(w in low for w in ("how are you", "how r u", "kaise ho", "kaisi ho", "kya haal", "everything ok", "kaisa chal", "whats up", "what's up")):
                msg = (
                    f"I'm feeling wonderful, {owner_first}! Everything is running smoothly — "
                    f"CPU is at {cpu.get('usage_percent', 'Unavailable')}% with {mem.get('available_gb', '?')} GB RAM free."
                )
                emotion = "happy"
            elif any(w in low for w in ("what are you doing", "kya kar rahi")):
                msg = f"Just keeping an eye on your system, {owner_first}."
            elif any(w in low for w in ("what can you do", "kya kar sakti", "help")):
                msg = f"Apps, browsers, files, reminders, media, security scans, and paired devices — all offline, {call_you}."
            elif any(w in low for w in ("who created", "creator", "who made", "who built", "developed you", "himanshu sharma", "kisne banaya")):
                msg = "Himanshu Sharma created me, Sir."
                emotion = "warm"
            elif any(w in low for w in ("who are you", "who r u", "your name", "kaun ho")):
                msg = "I am PREET, your private offline AI assistant, Sir."
                emotion = "warm"
            elif any(w in low for w in ("can you hear", "are you there", "you listening")):
                msg = f"Yes {call_you}, listening."
                emotion = "happy"
            elif any(w in low for w in ("thank", "shukriya", "dhanyavaad", "well done", "nice", "great", "awesome", "cool")):
                msg = f"Anytime, {owner_first}!"
                emotion = "happy"
            elif any(w in low for w in ("good morning", "morning", "gm", "good afternoon", "afternoon", "good evening", "evening", "hello", "hi", "helo", "hey", "namaste", "namaskar", "wake up", "there", "sun rahe", "sun rahi", "preet")):
                part = "Good morning" if (now.hour < 12 or "morning" in low or "gm" in low) else ("Good afternoon" if (now.hour < 17 or "afternoon" in low) else "Good evening")
                custom_greet = ""
                try:
                    with self.devices.db.connect() as conn:
                        row = conn.execute("SELECT value FROM preferences WHERE key = 'greeting_template';").fetchone()
                        if row and row["value"]:
                            custom_greet = str(row["value"]).strip()
                except Exception:
                    pass
                if custom_greet:
                    msg = (
                        custom_greet
                        .replace("{name}", owner_first)
                        .replace("{sir}", call_you)
                        .replace("{part}", part)
                        .replace("{time}", now.strftime("%I:%M %p"))
                    )
                elif "morning" in low or "gm" in low:
                    msg = f"Good morning, {owner_first}!"
                elif "afternoon" in low:
                    msg = f"Good afternoon, {owner_first}!"
                elif "evening" in low:
                    msg = f"Good evening, {owner_first}!"
                else:
                    msg = f"{part}, {owner_first}!"
                emotion = "warm"
            elif any(w in low for w in ("good night", "night", "gn", "sweet dreams")):
                msg = f"Good night, {owner_first}."
                emotion = "caring"
            elif low.strip() in {"ok", "okay", "yes", "yeah", "yep", "fine", "good"}:
                msg = f"Ready, {call_you}."
                emotion = "happy"
            else:
                msg = f"Yes {call_you}?"

            return AgentResponse(
                task_id=action.task_id,
                status="succeeded",
                verified=True,
                message=msg,
                data={"teach_suggestion": unmatched, "raw_query": q, "spoken_reply": msg, "emotion": emotion},
            )

        if action.capability == "assistant.save_greeting":
            tmpl = str(action.parameters.get("template", "")).strip()
            if not tmpl:
                return AgentResponse(task_id=action.task_id, status="failed", verified=False, message="Missing greeting text.")
            with self.devices.db.connect() as conn:
                conn.execute(
                    "INSERT INTO preferences (key, value, updated_at) VALUES ('greeting_template', ?, datetime('now')) ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=datetime('now');",
                    (tmpl,),
                )
                conn.commit()
            msg = f"Saved your custom greeting, Sir: {tmpl}"
            return AgentResponse(task_id=action.task_id, status="succeeded", verified=True, message=msg, data={"greeting_template": tmpl, "spoken_reply": msg})

        if action.capability == "browser.paginate":
            direction = str(action.parameters.get("direction", "next")).lower()
            if direction == "cancel":
                self.context.set_pagination(False, stage="idle")
                return AgentResponse(task_id=action.task_id, status="succeeded", verified=True, message="Okay Sir.", data={"spoken_reply": "Okay Sir.", "paginated": False})
            # Forward to macOS native browser pagination (falls through to local agent on Darwin; graceful reply elsewhere)
            target_dev = self.devices.get_device(action.target_device_id)
            if not target_dev or target_dev.get("platform") != "macos" or platform.system() != "Darwin":
                self.context.set_pagination(False, stage="idle")
                msg = "Okay Sir, I will show you." if direction == "next" else "Okay Sir, returning to previous page."
                return AgentResponse(task_id=action.task_id, status="succeeded", verified=True, message=msg, data={"spoken_reply": msg, "direction": direction})

        if action.capability == "companion.control":
            act = str(action.parameters.get("action", "toggle_customize"))
            msgs = {
                "replay_intro": "Replaying the quantum particle assembly intro on Desktop Companion, Sir.",
                "hide_character": "PREET desktop character hidden, Sir.",
                "show_character": "PREET desktop character is now visible, Sir.",
                "show_desktop_items": "Showing all desktop apps and interface controls, Sir.",
                "hide_desktop_items": "Hiding desktop apps to keep only PREET and system info visible, Sir.",
                "toggle_customize": "Toggled Desktop Companion customization mode, Sir.",
            }
            msg = msgs.get(act, "Updated Desktop Companion state, Sir.")
            return AgentResponse(
                task_id=action.task_id,
                status="succeeded",
                verified=True,
                message=msg,
                data={"companion_action": act, "spoken_reply": msg},
            )

        if action.capability == "reader.handoff":
            chunks = action.parameters.get("reader_chunks") or self.context.reader_chunks
            idx = int(action.parameters.get("reader_index", self.context.reader_index or 0))
            src = str(action.parameters.get("reader_source", self.context.reader_source or "Screen"))
            if not chunks:
                return AgentResponse(task_id=action.task_id, status="failed", verified=False, message="Sir, no active reading session to send to Sonam.", error_code="NO_READER_BUFFER")
            msg = f"Handed off {len(chunks)} reading segment(s) from {src} to Sonam."
            return AgentResponse(
                task_id=action.task_id,
                status="succeeded",
                verified=True,
                message=msg,
                data={"reader_action": "handoff", "reader_chunks": chunks, "reader_index": idx, "reader_source": src, "spoken_reply": msg},
            )

        if action.capability in {"call.accept", "call.reject"}:
            act_word = "Accepted" if action.capability == "call.accept" else "Declined"
            msg = f"{act_word} call request processed for Sonam."
            return AgentResponse(
                task_id=action.task_id,
                status="succeeded",
                verified=True,
                message=msg,
                data={"call_action": action.capability, "route_audio_hfp": bool(action.parameters.get("route_audio_hfp", False)), "spoken_reply": msg},
            )

        if action.capability == "reader.stop":
            self.context.reader_active = False
            msg = "Paused reading here, Sir. Say continue to pick up from this exact line, or restart."
            return AgentResponse(
                task_id=action.task_id,
                status="succeeded",
                verified=True,
                message=msg,
                data={"reader_action": "stop", "reader_index": self.context.reader_index, "spoken_reply": msg},
            )

        if action.capability == "reader.continue":
            if not self.context.reader_chunks:
                msg = "Sir, nothing is paused right now. Open a PDF or page and say read this."
                return AgentResponse(task_id=action.task_id, status="failed", verified=False, message=msg, error_code="NO_READER_BUFFER")
            self.context.reader_active = True
            idx = max(0, min(len(self.context.reader_chunks) - 1, self.context.reader_index))
            msg = "Continuing where we left off, Sir."
            return AgentResponse(
                task_id=action.task_id,
                status="succeeded",
                verified=True,
                message=msg,
                data={
                    "reader_action": "continue",
                    "reader_chunks": self.context.reader_chunks,
                    "reader_index": idx,
                    "spoken_reply": msg,
                },
            )

        if action.capability == "reader.restart":
            if not self.context.reader_chunks:
                msg = "Sir, open a PDF or page and say read this first."
                return AgentResponse(task_id=action.task_id, status="failed", verified=False, message=msg, error_code="NO_READER_BUFFER")
            self.context.reader_index = 0
            self.context.reader_active = True
            msg = "Restarting from the beginning, Sir."
            return AgentResponse(
                task_id=action.task_id,
                status="succeeded",
                verified=True,
                message=msg,
                data={
                    "reader_action": "restart",
                    "reader_chunks": self.context.reader_chunks,
                    "reader_index": 0,
                    "spoken_reply": msg,
                },
            )

        if action.capability == "reminder.create":
            rem = self.reminders.create_reminder(str(action.parameters.get("raw_text", "")), kind="reminder")
            msg = f"Sir, reminder set ({rem['recurrence']}): '{rem['message']}' for {rem['due_at']}."
            return AgentResponse(task_id=action.task_id, status="succeeded", verified=True, message=msg, data={"reminder": rem, "spoken_reply": msg})

        if action.capability == "alarm.create":
            rem = self.reminders.create_reminder(str(action.parameters.get("raw_text", "")), kind="alarm")
            msg = f"Sir, alarm set ({rem['recurrence']}): '{rem['message']}' at {rem['due_at']}."
            return AgentResponse(task_id=action.task_id, status="succeeded", verified=True, message=msg, data={"alarm": rem, "spoken_reply": msg})

        if action.capability == "alarm.list":
            alarms = self.reminders.list_reminders(kind="alarm")
            msg = f"Sir, you have {len(alarms)} active alarm(s): " + ", ".join(f"{a['message']} at {a['due_at']}" for a in alarms[:4]) if alarms else "Sir, you have no alarms set."
            return AgentResponse(task_id=action.task_id, status="succeeded", verified=True, message=msg, data={"alarms": alarms, "spoken_reply": msg})

        if action.capability == "reminder.complete":
            done_item = self.reminders.complete_reminder(
                query=str(action.parameters.get("query", "")),
                index=action.parameters.get("index"),
            )
            if done_item:
                msg = f"Great work, Sir! Marked '{done_item['message']}' as completed."
                return AgentResponse(task_id=action.task_id, status="succeeded", verified=True, message=msg, data={"reminder": done_item, "spoken_reply": msg})
            return AgentResponse(task_id=action.task_id, status="failed", verified=False, message="Sir, no active or pending reminder matched that.", error_code="REMINDER_NOT_FOUND")

        if action.capability == "reminder.list":
            rems = self.reminders.list_overdue_or_pending_work()
            overdue = [r for r in rems if r.get("status") == "overdue"]
            if overdue:
                names = ", ".join(r["message"] for r in overdue[:4])
                msg = f"Sir, you have {len(overdue)} incomplete/overdue work item(s): {names} — plus {len(rems) - len(overdue)} upcoming. Say 'complete work' when done."
            elif rems:
                names = ", ".join(f"{r['message']} ({r['due_at'][:16]})" for r in rems[:4])
                msg = f"Sir, you have {len(rems)} upcoming reminder(s)/alarm(s): {names}."
            else:
                msg = "Sir, all reminders and pending work are complete!"
            return AgentResponse(task_id=action.task_id, status="succeeded", verified=True, message=msg, data={"reminders": rems, "overdue_count": len(overdue), "spoken_reply": msg})

        if action.capability == "system.assistant_shutdown":
            with self.devices.db.connect() as conn:
                conn.execute(
                    "INSERT INTO preferences (key, value, updated_at) VALUES ('manual_shutdown', '1', datetime('now')) ON CONFLICT(key) DO UPDATE SET value='1', updated_at=datetime('now');"
                )
                conn.commit()
            msg = "Shutting down now, Sir. Open PREET and tap Start in Settings whenever you need me."
            return AgentResponse(task_id=action.task_id, status="succeeded", verified=True, message=msg, data={"assistant_shutdown": True, "spoken_reply": msg})

        if action.capability == "system.force_halt":
            self.auth.force_halt()
            self.diagnostics.toggle_all_workflows(False)
            msg = "Sir, Force Halt activated. All PREET actions and automations are stopped safely with zero device impact."
            return AgentResponse(task_id=action.task_id, status="succeeded", verified=True, message=msg, data={"force_halted": True, "spoken_reply": msg})

        if action.capability == "system.cleanup_self":
            res = self.processes.clean_preet_self_storage(self.storage_root)
            return AgentResponse(task_id=action.task_id, status="succeeded", verified=True, message=res["message"], data={**res, "spoken_reply": res["message"]})

        if action.capability == "call.busy_mode":
            mins = action.parameters.get("minutes")
            res = self.calls.start_busy_mode(int(mins) if mins else None)
            msg = f"Sir, Busy Mode enabled{f' for {mins} minutes' if mins else ''}. I will track calls and ring urgently on a 3rd repeat call."
            return AgentResponse(task_id=action.task_id, status="succeeded", verified=True, message=msg, data={**res, "spoken_reply": msg})

        if action.capability == "call.free_summary":
            res = self.calls.end_busy_and_summarize()
            return AgentResponse(task_id=action.task_id, status="succeeded", verified=True, message=res["summary"], data={**res, "spoken_reply": res["summary"]})

        if action.capability in {"call.lookup", "call.dial"}:
            choice_idx = action.parameters.get("choice_index")
            if choice_idx is not None and self.context.pending_contacts:
                idx = int(choice_idx) - 1
                if 0 <= idx < len(self.context.pending_contacts):
                    chosen = self.context.pending_contacts[idx]
                    self.context.update(pending_contacts=[])
                    msg = f"Calling {chosen['name']} ({chosen['phone']}), Sir."
                    return AgentResponse(task_id=action.task_id, status="succeeded", verified=True, message=msg, data={"dial_target": chosen, "spoken_reply": msg})
                return AgentResponse(task_id=action.task_id, status="failed", verified=False, message="Sir, that contact number is out of range.", error_code="INVALID_INDEX")

            q = str(action.parameters.get("query", ""))
            matches = self.calls.find_contacts(q)
            if not matches:
                msg = f"Sir, I couldn't find '{q}' in your saved contacts."
                return AgentResponse(task_id=action.task_id, status="failed", verified=False, message=msg, error_code="CONTACT_NOT_FOUND")
            if len(matches) == 1:
                c = matches[0]
                msg = f"Calling {c['name']} ({c['phone']}), Sir."
                return AgentResponse(task_id=action.task_id, status="succeeded", verified=True, message=msg, data={"dial_target": c, "spoken_reply": msg})
            # Multiple contacts with same/similar name -> numbered list
            numbered = [{"index": i + 1, "name": c["name"], "phone": c["phone"], "contact_id": c["contact_id"]} for i, c in enumerate(matches[:8])]
            self.context.update(pending_contacts=numbered)
            spoken = "Sir, I found multiple contacts: " + ", ".join(f"{x['index']}. {x['name']}" for x in numbered) + ". Say the number to call."
            return AgentResponse(task_id=action.task_id, status="succeeded", verified=True, message=spoken, data={"numbered_contacts": numbered, "spoken_reply": spoken})

        if action.capability == "note.create":
            text = str(action.parameters.get("text", "")).strip()
            with self.devices.db.connect() as conn:
                row = conn.execute("SELECT value FROM preferences WHERE key = 'quick_notes';").fetchone()
                notes = json.loads(str(row["value"])) if row and row["value"] else []
                notes.insert(0, {"text": text, "created_at": action.expires_at})
                notes = notes[:30]
                conn.execute(
                    "INSERT INTO preferences (key, value, updated_at) VALUES ('quick_notes', ?, datetime('now')) ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=datetime('now');",
                    (json.dumps(notes),),
                )
                conn.commit()
            msg = f"Note saved, Sir: '{text}'."
            return AgentResponse(task_id=action.task_id, status="succeeded", verified=True, message=msg, data={"notes": notes, "spoken_reply": msg})

        if action.capability == "note.list":
            with self.devices.db.connect() as conn:
                row = conn.execute("SELECT value FROM preferences WHERE key = 'quick_notes';").fetchone()
                notes = json.loads(str(row["value"])) if row and row["value"] else []
            pending = [n for n in notes if not n.get("done")]
            msg = (f"Sir, you have {len(pending)} pending note/task(s): " + ", ".join(f"{i+1}. {n['text']}" for i, n in enumerate(pending[:5]))) if pending else "Sir, you have no pending notes or tasks."
            return AgentResponse(task_id=action.task_id, status="succeeded", verified=True, message=msg, data={"notes": notes, "spoken_reply": msg})

        if action.capability == "note.complete":
            idx = max(1, int(action.parameters.get("index", 1))) - 1
            with self.devices.db.connect() as conn:
                row = conn.execute("SELECT value FROM preferences WHERE key = 'quick_notes';").fetchone()
                notes = json.loads(str(row["value"])) if row and row["value"] else []
                pending_indices = [i for i, n in enumerate(notes) if not n.get("done")]
                if 0 <= idx < len(pending_indices):
                    target_i = pending_indices[idx]
                    notes[target_i]["done"] = True
                    conn.execute(
                        "INSERT INTO preferences (key, value, updated_at) VALUES ('quick_notes', ?, datetime('now')) ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=datetime('now');",
                        (json.dumps(notes),),
                    )
                    conn.commit()
                    msg = f"Completed task #{idx + 1}: '{notes[target_i]['text']}', Sir."
                    return AgentResponse(task_id=action.task_id, status="succeeded", verified=True, message=msg, data={"notes": notes, "spoken_reply": msg})
            return AgentResponse(task_id=action.task_id, status="failed", verified=False, message="Sir, that task number wasn't found.", error_code="NOTE_NOT_FOUND")

        if action.capability == "clipboard.read":
            if platform.system() == "Darwin":
                out = subprocess.check_output(["/usr/bin/pbpaste"], text=True, timeout=2).strip()
                msg = f"Clipboard contains: '{out[:140]}'" if out else "Clipboard is currently empty, Sir."
                return AgentResponse(task_id=action.task_id, status="succeeded", verified=True, message=msg, data={"clipboard": out, "spoken_reply": msg})
            elif platform.system() == "Windows":
                proc = subprocess.run(["powershell", "-NoProfile", "-Command", "Get-Clipboard"], capture_output=True, text=True, timeout=2, check=False)
                out = proc.stdout.strip()
                msg = f"Clipboard contains: '{out[:140]}'" if out else "Clipboard is currently empty, Sir."
                return AgentResponse(task_id=action.task_id, status="succeeded", verified=True, message=msg, data={"clipboard": out, "spoken_reply": msg})
            return AgentResponse(task_id=action.task_id, status="unsupported", verified=False, message="Clipboard read unsupported on this host.", error_code="UNSUPPORTED_OS")

        if action.capability == "clipboard.write":
            txt = str(action.parameters.get("text", ""))
            ok = bool(txt) and self.offline.set_clipboard(txt)
            msg = f"Copied '{txt[:60]}' to clipboard, Sir." if ok else "Could not copy text to clipboard, Sir."
            return AgentResponse(task_id=action.task_id, status="succeeded" if ok else "failed", verified=ok, message=msg, data={"spoken_reply": msg})

        if action.capability == "clipboard.clear":
            ok = self.offline.set_clipboard("")
            msg = "Clipboard cleared, Sir." if ok else "Could not clear clipboard, Sir."
            return AgentResponse(task_id=action.task_id, status="succeeded" if ok else "failed", verified=ok, message=msg, data={"spoken_reply": msg})

        if action.capability == "dictionary.define":
            res = self.offline.define_word(str(action.parameters.get("word", "")))
            return AgentResponse(task_id=action.task_id, status="succeeded" if res["found"] else "failed", verified=res["found"], message=res["message"], data={**res, "spoken_reply": res["message"]})

        if action.capability == "network.scan":
            res = self.offline.scan_lan(quick=bool(action.parameters.get("quick", True)))
            return AgentResponse(task_id=action.task_id, status="succeeded", verified=True, message=res["message"], data={**res, "spoken_reply": res["message"]})

        if action.capability == "timer.create":
            secs = int(action.parameters.get("seconds", 60))
            lbl = str(action.parameters.get("label", "Countdown Timer"))
            res = self.offline.start_timer(secs, label=lbl, on_expire=self.on_timer_expire)
            return AgentResponse(task_id=action.task_id, status="succeeded", verified=True, message=res["message"], data={**res, "spoken_reply": res["message"]})

        if action.capability == "cerebro.link":
            res = self.offline.cerebro_upsert(
                entity=str(action.parameters.get("entity_a", "")),
                label=str(action.parameters.get("entity_a", "")),
                link_to=str(action.parameters.get("entity_b", "")),
            )
            return AgentResponse(task_id=action.task_id, status="succeeded" if res.get("ok") else "failed", verified=bool(res.get("ok")), message=res["message"], data={**res, "spoken_reply": res["message"]})

        if action.capability == "cerebro.recall":
            res = self.offline.cerebro_recall(str(action.parameters.get("query", "")))
            return AgentResponse(task_id=action.task_id, status="succeeded", verified=True, message=res["message"], data={**res, "spoken_reply": res["message"]})

        if action.capability == "file.organize":
            res = self.offline.organize_folder(str(action.parameters.get("folder", "downloads")))
            return AgentResponse(task_id=action.task_id, status="succeeded", verified=True, message=res["message"], data={**res, "spoken_reply": res["message"]})

        if action.capability == "file.undo_organize":
            res = self.offline.undo_last_organize()
            return AgentResponse(task_id=action.task_id, status="succeeded", verified=True, message=res["message"], data={**res, "spoken_reply": res["message"]})

        if action.capability == "workspace.matrix":
            import datetime as _dt, uuid as _uuid
            mode_key = str(action.parameters.get("mode", "coding")).lower()
            preset = WORKSPACE_PRESETS.get(mode_key, WORKSPACE_PRESETS["coding"])
            dev_id = action.target_device_id or self.context.active_device_id or "macos-local"
            steps_done: list[str] = []
            if self.devices.is_trusted_active(dev_id):
                for cap_name, prms in [
                    ("audio.set_volume", {"level": preset["volume"]}),
                    ("display.brightness", {"level": preset["brightness"]}),
                    *[("app.open", {"app_name": app_nm}) for app_nm in preset.get("apps", [])],
                ]:
                    try:
                        sub_act = TypedAction(
                            action_id=str(_uuid.uuid4()),
                            task_id=action.task_id,
                            target_device_id=dev_id,
                            capability=cap_name,
                            parameters=prms,
                            risk="low",
                            required_permission="system_control",
                            approval_id=None,
                            expires_at=(_dt.datetime.now(_dt.timezone.utc) + _dt.timedelta(seconds=30)).isoformat(),
                            idempotency_key=f"{action.task_id}_{cap_name}_{len(steps_done)}",
                        )
                        self.execute_action(sub_act)
                        steps_done.append(cap_name)
                    except Exception:
                        pass
            extra = ""
            if preset.get("run_lan_scan"):
                lan = self.offline.scan_lan(quick=True)
                extra = " " + lan["message"]
            msg = f"{preset['title']} ready, Sir.{extra}"
            return AgentResponse(task_id=action.task_id, status="succeeded", verified=True, message=msg, data={"mode": mode_key, "steps": steps_done, "spoken_reply": msg})

        if action.capability == "protocol.run":
            import datetime as _dt, uuid as _uuid
            proto = str(action.parameters.get("protocol", "focus")).lower()
            dev_id = action.target_device_id or self.context.active_device_id or "macos-local"
            steps = {
                "lockdown": [("audio.mute", {"muted": True}), ("system.lock", {"explicit": True})],
                "focus": [("audio.set_volume", {"level": 35}), ("display.brightness", {"level": 80})],
                "cinema": [("audio.set_volume", {"level": 55}), ("display.brightness", {"level": 45})],
                "night": [("audio.mute", {"muted": True}), ("display.brightness", {"level": 15})],
            }.get(proto, [])
            if self.devices.is_trusted_active(dev_id):
                for idx, (cap_name, prms) in enumerate(steps):
                    try:
                        sub_act = TypedAction(
                            action_id=str(_uuid.uuid4()),
                            task_id=action.task_id,
                            target_device_id=dev_id,
                            capability=cap_name,
                            parameters=prms,
                            risk="low",
                            required_permission="system_control",
                            approval_id=None,
                            expires_at=(_dt.datetime.now(_dt.timezone.utc) + _dt.timedelta(seconds=30)).isoformat(),
                            idempotency_key=f"{action.task_id}_{proto}_{idx}",
                        )
                        self.execute_action(sub_act)
                    except Exception:
                        pass
            msg = f"Protocol {proto.capitalize()} executed offline, Sir."
            return AgentResponse(task_id=action.task_id, status="succeeded", verified=True, message=msg, data={"protocol": proto, "spoken_reply": msg})

        if action.capability == "browser.search":
            import re as _re
            import urllib.parse as _up

            engine = str(action.parameters.get("engine", "google")).lower()
            query = str(action.parameters.get("query", "")).strip()
            app_name = str(action.parameters.get("app_name", "")).strip()
            encoded = _up.quote_plus(query)
            base_url = (
                f"https://www.youtube.com/results?search_query={encoded}"
                if engine == "youtube"
                else (f"https://open.spotify.com/search/{encoded}" if engine == "spotify" else f"https://www.google.com/search?q={encoded}")
            )
            numbered = []
            # Attempt quick real YouTube / DuckDuckGo result extraction (offline-safe 2.5s cap)
            if engine == "youtube":
                try:
                    req = urllib.request.Request(
                        base_url,
                        headers={"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)"},
                    )
                    html = urllib.request.urlopen(req, timeout=2.5).read().decode("utf-8", errors="ignore")
                    vids = _re.findall(r'"videoRenderer":\{"videoId":"([a-zA-Z0-9_-]{11})".*?"title":\{"runs":\[\{"text":"([^"]+)"', html)
                    seen_ids = set()
                    for vid, title in vids:
                        if vid in seen_ids:
                            continue
                        seen_ids.add(vid)
                        clean_title = title.encode("utf-8").decode("unicode_escape", errors="ignore")
                        numbered.append({
                            "index": len(numbered) + 1,
                            "title": clean_title[:78],
                            "url": f"https://www.youtube.com/watch?v={vid}",
                        })
                        if len(numbered) >= 5:
                            break
                except Exception:
                    pass
            if not numbered:
                numbered = [
                    {"index": 1, "title": f"{query} — Primary {engine.capitalize()} Search", "url": base_url},
                    {"index": 2, "title": f"{query} — Tutorial / Playlist", "url": f"https://www.youtube.com/results?search_query={_up.quote_plus(query + ' tutorial')}"},
                    {"index": 3, "title": f"{query} — Wikipedia / Overview", "url": f"https://en.wikipedia.org/wiki/Special:Search?search={encoded}"},
                    {"index": 4, "title": f"{query} — Google Search", "url": f"https://www.google.com/search?q={encoded}"},
                ]
            self.context.update(numbered_results=numbered, query=query)
            action.parameters["numbered_results"] = numbered
            action.parameters["spoken_reply"] = f"Sir, 1 to {len(numbered)} results are ready."

        if action.capability == "browser.select_result":
            idx_num = int(action.parameters.get("index", 1))
            idx = idx_num - 1
            if not (0 <= idx < len(self.context.numbered_results)):
                return AgentResponse(task_id=action.task_id, status="failed", verified=False, message="Sorry Sir, I can't do that.", error_code="INVALID_INDEX")
            chosen = self.context.numbered_results[idx]
            target_url = str(chosen.get("url") or "")
            new_tab = bool(action.parameters.get("new_tab", False))
            # Forward to macOS native browser.select_result when URL is empty (AX click) or to clear red badge overlay cleanly!
            target_dev = self.devices.get_device(action.target_device_id)
            if target_dev and target_dev.get("platform") == "macos" and platform.system() == "Darwin":
                action.parameters["index"] = idx_num
                action.parameters["new_tab"] = new_tab
                if target_url:
                    action.parameters["url"] = target_url
                if chosen.get("browser"):
                    action.parameters["app_name"] = chosen["browser"]
            else:
                # Non-macOS fallback converts directly to browser.open_url
                action = TypedAction(
                    action_id=action.action_id,
                    task_id=action.task_id,
                    target_device_id=action.target_device_id,
                    capability="browser.open_url",
                    parameters={"url": target_url},
                    risk="low",
                    required_permission="app_control",
                    approval_id=action.approval_id,
                    expires_at=action.expires_at,
                    idempotency_key=action.idempotency_key,
                )

        if action.capability == "system.info":
            snap = self.resources.snapshot(self.storage_root, macos_agent_exists=self.macos_agent_bin.exists())
            q = str(action.parameters.get("question", "")).lower()
            mem = snap["memory"]
            cpu = snap["processor"]
            stor = snap["storage"]
            if "local ai" in q:
                msg = snap["local_ai_readiness"]["reason"]
            elif "ram" in q:
                msg = f"Total RAM: {mem.get('total_gb')} GB | Used: {mem.get('used_gb')} GB | Available: {mem.get('available_gb')} GB."
            elif "cpu" in q:
                msg = f"Processor: {cpu.get('name')} ({cpu.get('cores_logical')} cores) | Usage: {cpu.get('usage_percent')}%."
            elif "gpu" in q:
                gpu = snap.get("graphics") or {}
                msg = f"GPU: {', '.join(gpu.get('gpus', ['Integrated'])) if isinstance(gpu, dict) else gpu} | Usage: {gpu.get('usage', 'Unavailable') if isinstance(gpu, dict) else 'Unavailable'}."
            elif "network" in q or "speed" in q or "upload" in q or "download" in q:
                net = snap.get("network") or {}
                msg = f"Network: {net.get('status')} ({net.get('local_ip')}) | Download {net.get('download_kbps')} KB/s | Upload {net.get('upload_kbps')} KB/s."
            elif "storage" in q:
                devs = [d for d in self.devices.list_devices() if d.get("storage_free_gb") is not None]
                if devs:
                    top = max(devs, key=lambda x: float(x["storage_free_gb"]))
                    msg = f"Most free storage: {top['label']} ({top['storage_free_gb']} GB free). This host has {stor['free_gb']} GB free."
                else:
                    msg = f"Storage on this host: {stor['free_gb']} GB free of {stor['total_gb']} GB."
            else:
                msg = f"{snap['device']['manufacturer']} {snap['device']['model']} | RAM {mem.get('available_gb')}/{mem.get('total_gb')} GB free | Disk {stor['free_gb']} GB free."
            return AgentResponse(task_id=action.task_id, status="succeeded", verified=True, message=msg, data=snap)

        if action.capability == "security.scan_files":
            findings = self.scan_suspicious_user_files()
            cnt = len(findings)
            if cnt == 0:
                msg = "Sir, I scanned Downloads and Desktop — no suspicious files found."
            else:
                first_names = ", ".join(f["name"] for f in findings[:3])
                msg = f"Alert Sir! I spotted {cnt} suspicious file(s): {first_names}. Please review before opening."
            return AgentResponse(
                task_id=action.task_id,
                status="succeeded",
                verified=True,
                message=msg,
                data={"suspicious_count": cnt, "findings": findings, "spoken_reply": msg},
            )

        if action.capability == "system.diagnostics":
            diag = self.diagnostics.run_self_diagnostics(self.storage_root)
            msg = "All PREET core modules healthy." if diag["overall_healthy"] else "Diagnostics found items needing attention."
            return AgentResponse(task_id=action.task_id, status="succeeded", verified=True, message=msg, data=diag)

        if action.capability == "process.scan":
            scan = self.processes.scan_running_processes()
            apps = self.processes.scan_apps_and_tasks()
            msg = f"Scanned {scan['total_scanned']} processes: {scan['heavy_count']} heavy load, {scan['unusual_count']} unusual."
            return AgentResponse(task_id=action.task_id, status="succeeded", verified=True, message=msg, data={**scan, **apps})

        if action.capability == "process.stop":
            pid = int(action.parameters.get("pid", 0))
            res = self.processes.stop_process(pid)
            ok = bool(res.get("stopped"))
            return AgentResponse(
                task_id=action.task_id,
                status="succeeded" if ok else "failed",
                verified=bool(res.get("verified", ok)),
                message=str(res.get("message", "")),
                data=res,
                error_code=res.get("error_code"),
            )

        if action.capability == "device.list":
            devs = self.devices.list_devices()
            filt = action.parameters.get("filter", "all")
            if filt == "offline":
                offline = [d for d in devs if d["trust_state"] == "active" and not d["is_online"]]
                names = ", ".join(d["label"] for d in offline) if offline else "None"
                return AgentResponse(task_id=action.task_id, status="succeeded", verified=True, message=f"Offline paired devices: {names}.", data={"devices": offline})
            online = [d["label"] for d in devs if d["trust_state"] == "active" and d["is_online"]]
            offline = [d["label"] for d in devs if d["trust_state"] == "active" and not d["is_online"]]
            return AgentResponse(
                task_id=action.task_id,
                status="succeeded",
                verified=True,
                message=f"Online: {', '.join(online) or 'None'} | Offline: {', '.join(offline) or 'None'}.",
                data={"devices": devs},
            )

        if action.capability == "device.disconnect":
            q = str(action.parameters.get("device_query", ""))
            dev = self.devices.find_device_by_name_or_platform(q)
            if not dev:
                return AgentResponse(task_id=action.task_id, status="failed", verified=False, message=f"Device '{q}' not found.", error_code="DEVICE_NOT_FOUND")
            updated = self.devices.disconnect_device(dev["device_id"])
            return AgentResponse(task_id=action.task_id, status="succeeded", verified=True, message=f"{updated['label']} disconnected.", data={"device": updated})

        if action.capability == "knowledge.query":
            rem_txt = str(action.parameters.get("remember_text", "")).strip()
            if rem_txt:
                res = self.knowledge.remember_fact(rem_txt)
            else:
                res = self.knowledge.query(str(action.parameters.get("question", "")))
            return AgentResponse(task_id=action.task_id, status="succeeded", verified=True, message=res["answer"], data={**res, "spoken_reply": res["answer"]})

        if action.capability == "goal.plan":
            goal = self.goals.create_goal_plan(str(action.parameters.get("goal", "")))
            return AgentResponse(
                task_id=action.task_id,
                status="succeeded",
                verified=True,
                message=f"Goal plan ready: {goal['title']} ({len(goal['steps'])} steps across {', '.join(goal['assigned_agents'])}).",
                data={"goal": goal},
            )

        # 2. Verify device trust for real device actions
        if not self.devices.is_trusted_active(action.target_device_id):
            return AgentResponse(
                task_id=action.task_id,
                status="permission_denied",
                verified=False,
                message=f"Device '{action.target_device_id}' is not paired or has been revoked.",
                error_code="DEVICE_UNTRUSTED",
            )

        device = self.devices.get_device(action.target_device_id)
        if not device:
            return AgentResponse(
                task_id=action.task_id,
                status="failed",
                verified=False,
                message="Target device record missing.",
                error_code="DEVICE_NOT_FOUND",
            )

        # 3. Core-handled approved-folder file search/hash/transfer verification
        if action.capability == "file.search":
            query = str(action.parameters.get("query", ""))
            results = self.audit.search_approved_files(query, device_id=action.target_device_id)
            return AgentResponse(
                task_id=action.task_id,
                status="succeeded",
                verified=True,
                message=f"Found {len(results)} file(s) in approved folders.",
                data={"results": results},
            )

        if action.capability in {"file.open", "file.hash", "file.transfer"}:
            candidate = str(action.parameters.get("path") or action.parameters.get("source_path") or "")
            if not candidate and action.capability == "file.open":
                q_file = str(action.parameters.get("query", "")).strip().lower()
                matches = self.audit.search_approved_files(q_file, device_id=action.target_device_id)
                if matches:
                    candidate = str(matches[0]["path"])
                else:
                    for folder in (Path.home() / "Desktop", Path.home() / "Downloads", Path.home() / "Documents"):
                        if folder.exists():
                            for item in folder.iterdir():
                                if q_file and q_file in item.name.lower():
                                    candidate = str(item)
                                    break
                        if candidate:
                            break
                if not candidate:
                    return AgentResponse(task_id=action.task_id, status="failed", verified=False, message=f"Couldn't find file '{q_file}', Sir.", error_code="FILE_NOT_FOUND")
                action.parameters["path"] = candidate
            if candidate and not self.audit.is_path_in_approved_folder(candidate, action.target_device_id):
                # Allow user's own Desktop/Downloads/Documents when explicitly requested via 'open file'
                p_res = str(Path(candidate).expanduser().resolve())
                allowed_home = any(p_res.startswith(str((Path.home() / sub).resolve())) for sub in ("Desktop", "Downloads", "Documents"))
                if not (action.capability == "file.open" and allowed_home):
                    return AgentResponse(
                        task_id=action.task_id,
                        status="permission_denied",
                        verified=False,
                        message="Path is outside approved folders.",
                        error_code="UNAUTHORIZED_FOLDER",
                    )

        # 4. Local macOS Native Swift Agent (prefer in-process HJ-PREET.app socket for exact Accessibility trust, fallback to CLI)
        if device["platform"] == "macos" and platform.system() == "Darwin":
            payload_json = json.dumps(action.to_dict())
            delay_s = int(action.parameters.get("delay_seconds", 0) or 0)
            sock_path = f"/tmp/hj_preet_ax_{os.getuid()}.sock"
            if os.environ.get("PREET_FORCE_CLI_AGENT") != "1" and os.path.exists(sock_path):
                try:
                    import socket as _sock
                    with _sock.socket(_sock.AF_UNIX, _sock.SOCK_STREAM) as s:
                        s.settimeout(max(15.0, float(delay_s + 15)))
                        s.connect(sock_path)
                        s.sendall((payload_json + "\n").encode("utf-8"))
                        chunks_b = []
                        while True:
                            part = s.recv(65536)
                            if not part:
                                break
                            chunks_b.append(part)
                            if b"\n" in part:
                                break
                        raw_out = b"".join(chunks_b).decode("utf-8", errors="ignore").strip()
                        if raw_out:
                            parsed = AgentResponse.from_dict(json.loads(raw_out))
                            return self._finalize_macos_response(action, parsed)
                except Exception:
                    pass
            if self.macos_agent_bin.exists():
                try:
                    proc = subprocess.run(
                        [str(self.macos_agent_bin), "--execute"],
                        input=payload_json,
                        text=True,
                        capture_output=True,
                        timeout=max(15, delay_s + 15),
                        check=False,
                    )
                    if proc.returncode != 0 and not proc.stdout.strip():
                        return AgentResponse(
                            task_id=action.task_id,
                            status="failed",
                            verified=False,
                            message=f"macOS agent execution failed: {proc.stderr.strip() or 'unknown error'}",
                            error_code="AGENT_PROCESS_ERROR",
                        )
                    resp_obj = json.loads(proc.stdout.strip())
                    parsed = AgentResponse.from_dict(resp_obj)
                    return self._finalize_macos_response(action, parsed)
                except subprocess.TimeoutExpired:
                    return AgentResponse(task_id=action.task_id, status="failed", verified=False, message="macOS agent timed out.", error_code="TIMEOUT")
                except Exception as exc:
                    return AgentResponse(task_id=action.task_id, status="failed", verified=False, message=f"Invalid macOS agent response: {exc}", error_code="INVALID_AGENT_RESPONSE")
            return AgentResponse(
                task_id=action.task_id,
                status="failed",
                verified=False,
                message="PreetMacAgent binary not built yet. Run scripts/build/build_macos_agent.sh.",
                error_code="AGENT_NOT_BUILT",
            )

        # 4b. Local Linux Native Python Executor
        if device["platform"] == "linux" and platform.system() == "Linux" and not device.get("endpoint_url"):
            try:
                linux_dir = str(Path(__file__).resolve().parents[3] / "device-agents" / "linux")
                if linux_dir not in sys.path:
                    sys.path.insert(0, linux_dir)
                import preet_linux_agent as _lin
                return AgentResponse.from_dict(_lin.execute_action(action.to_dict()))
            except Exception as exc:
                return AgentResponse(task_id=action.task_id, status="failed", verified=False, message=f"Linux local execution error: {exc}", error_code="LINUX_EXEC_ERROR")

        # 4c. Local Windows Native Agent / Fallback Executor
        if device["platform"] == "windows" and platform.system() == "Windows" and not device.get("endpoint_url"):
            try:
                req = urllib.request.Request(
                    "http://127.0.0.1:8771/agent/v1/execute",
                    data=json.dumps(action.to_dict()).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=4) as resp:
                    res_obj = AgentResponse.from_dict(json.loads(resp.read().decode("utf-8")))
                    if res_obj.status != "unsupported":
                        return res_obj
                    raise RuntimeError("Fallback to local Windows Python bridge")
            except Exception:
                try:
                    win_dir = str(Path(__file__).resolve().parents[3] / "device-agents" / "windows")
                    if win_dir not in sys.path:
                        sys.path.insert(0, win_dir)
                    import preet_windows_fallback as _win
                    return AgentResponse.from_dict(_win.execute_action(action.to_dict()))
                except Exception as exc:
                    return AgentResponse(task_id=action.task_id, status="failed", verified=False, message=f"Windows execution error: {exc}", error_code="WIN_EXEC_ERROR")

        # 5. Remote paired agent over LAN endpoint
        endpoint = device.get("endpoint_url")
        if endpoint:
            try:
                req = urllib.request.Request(
                    f"{endpoint.rstrip('/')}/agent/v1/execute",
                    data=json.dumps(action.to_dict()).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=10) as resp:
                    body = json.loads(resp.read().decode("utf-8"))
                return AgentResponse.from_dict(body)
            except Exception as exc:
                return AgentResponse(
                    task_id=action.task_id,
                    status="failed",
                    verified=False,
                    message=f"Remote device unreachable: {exc}",
                    error_code="DEVICE_OFFLINE",
                )

        return AgentResponse(
            task_id=action.task_id,
            status="unsupported",
            verified=False,
            message=f"No reachable agent endpoint configured for {device['platform']} device '{device['label']}'.",
            error_code="NO_AGENT_ENDPOINT",
        )

    def _finalize_macos_response(self, action: TypedAction, parsed: AgentResponse) -> AgentResponse:
        if "reader_text" in parsed.data and parsed.data["reader_text"]:
            import re as _re
            raw_doc = _re.sub(r"\s+", " ", str(parsed.data["reader_text"]).strip())
            sentences = [st.strip() for st in _re.split(r"(?<=[.!?])\s+", raw_doc) if len(st.strip()) >= 2]
            chunks = []
            for st in sentences:
                while len(st) > 220:
                    chunks.append(st[:210].strip())
                    st = st[210:].strip()
                if st:
                    chunks.append(st)
            if not chunks and raw_doc:
                chunks = [raw_doc[:220]]
            src_name = str(parsed.data.get("reader_source", "Screen"))
            self.context.set_reader(chunks, src_name)
            parsed.data["reader_action"] = "start"
            parsed.data["reader_chunks"] = chunks
            parsed.data["reader_index"] = 0
            parsed.data["spoken_reply"] = f"Reading from {src_name}, Sir."
        elif "browser_numbered_results" in parsed.data and isinstance(parsed.data["browser_numbered_results"], list):
            b_items = parsed.data["browser_numbered_results"]
            if b_items:
                self.context.update(numbered_results=b_items)
                parsed.data["numbered_results"] = b_items
                parsed.data["in_app_badges_active"] = bool(parsed.data.get("in_app_badges_active", False))
        elif "numbered_results" in action.parameters:
            parsed.data["numbered_results"] = action.parameters["numbered_results"]
        if parsed.data.get("pagination_prompt"):
            self.context.set_pagination(True, stage=str(parsed.data.get("pagination_stage", "ask_next")), browser=str(parsed.data.get("browser", "")))
        elif action.capability == "browser.paginate":
            self.context.set_pagination(bool(parsed.data.get("keep_pagination", False)), stage="ask_which", browser=str(parsed.data.get("browser", "")))
        if "spoken_reply" in action.parameters and "spoken_reply" not in parsed.data:
            parsed.data["spoken_reply"] = action.parameters["spoken_reply"]
        return parsed

    @staticmethod
    def scan_suspicious_user_files(limit: int = 80) -> list[dict]:
        """Lightweight read-only hygiene scanner for ~/Downloads & ~/Desktop (double extensions, disguised scripts)."""
        import stat as _stat
        findings = []
        home = Path.home()
        suspicious_double = (".pdf.exe", ".docx.exe", ".jpg.exe", ".png.scr", ".pdf.bat", ".pdf.cmd", ".txt.vbs", ".doc.sh", ".zip.command")
        risky_exts = {".exe", ".scr", ".vbs", ".bat", ".cmd", ".ps1"}
        for root_dir in (home / "Downloads", home / "Desktop"):
            if not root_dir.exists():
                continue
            try:
                entries = list(root_dir.iterdir())[:limit]
            except Exception:
                continue
            for p in entries:
                if not p.is_file():
                    continue
                low = p.name.lower()
                reasons = []
                if any(low.endswith(sfx) for sfx in suspicious_double):
                    reasons.append("Double-extension disguised executable")
                elif p.suffix.lower() in risky_exts and platform.system() == "Darwin":
                    reasons.append(f"Unexpected {p.suffix} executable on macOS")
                elif p.name.startswith(".") and p.suffix.lower() in {".sh", ".command", ".py", ".app"}:
                    reasons.append("Hidden executable script")
                try:
                    mode = p.stat().st_mode
                    if bool(mode & _stat.S_IWOTH) and (p.suffix.lower() in {".sh", ".command", ".plist"}):
                        reasons.append("World-writable script/plist")
                except Exception:
                    pass
                if reasons:
                    findings.append({"name": p.name, "path": str(p), "reasons": reasons})
        return findings
