"""English-only Deterministic Intent Engine (rules first, context-aware, zero arbitrary shell)."""

from __future__ import annotations

import re
from typing import Optional

from db.database import Database
from schemas.contracts import IntentResult
from services.context_service.engine import ContextEngine
from services.intent_service.normalizer import CommandNormalizer, NormalizedCommand, extract_routing_metadata


def resolve_target_node(local_role: str, norm: NormalizedCommand, override_target: Optional[str] = None) -> str:
    """Default = local node (self). Remote action only when explicitly targeted."""
    if override_target in {"preet", "sonam"}:
        return override_target
    if norm.explicit_target in {"preet", "sonam"}:
        return norm.explicit_target
    return local_role


def split_chained_commands(cleaned_text: str) -> list[str]:
    """Splits multi-step chained commands like 'pause music, volume 20 and lock sonam' safely."""
    txt = cleaned_text.strip()
    if not txt:
        return []
    # Do not split compound browser open+search/play commands or greeting/remember/typing literals
    if re.match(r"^(?:open|launch)\s+[a-z0-9\s]+?\s+(?:and\s+)?(?:search|find|play)\s+", txt):
        return [txt]
    if re.match(r"^(?:save|set|change|update)\s+(?:my\s+)?greeting\b|^when\s+i\s+say\b|^remember\b|^type\b|^write\b", txt, re.I):
        return [txt]
    parts = re.split(
        r"\s*(?:,|\bthen\b|\band\s+(?=(?:lock|pause|play|volume|brightness|mute|open|close|ring|send|read|stop)))\s*",
        txt,
    )
    return [p.strip() for p in parts if p.strip()]

DEVICE_HINTS = {
    "windows": "windows",
    "win": "windows",
    "pc": "windows",
    "mac": "macos",
    "macbook": "macos",
    "macos": "macos",
    "android": "android",
    "phone": "android",
    "mobile": "android",
    "iphone": "ios",
    "ipad": "ios",
    "ios": "ios",
    "linux": "linux",
    "ubuntu": "linux",
}

SITE_URLS = {
    "youtube": "https://www.youtube.com",
    "google": "https://www.google.com",
    "github": "https://github.com",
    "gmail": "https://mail.google.com",
    "wikipedia": "https://www.wikipedia.org",
    "whatsapp": "https://web.whatsapp.com",
    "instagram": "https://www.instagram.com",
    "chatgpt": "https://chatgpt.com",
    "gemini": "https://gemini.google.com",
    "claude": "https://claude.ai",
    "netflix": "https://www.netflix.com",
    "spotify": "https://open.spotify.com",
    "amazon": "https://www.amazon.in",
    "flipkart": "https://www.flipkart.com",
    "linkedin": "https://www.linkedin.com",
    "maps": "https://maps.google.com",
    "drive": "https://drive.google.com",
}

KNOWN_APPS = {
    "chrome",
    "google chrome",
    "safari",
    "firefox",
    "notes",
    "finder",
    "terminal",
    "vscode",
    "visual studio code",
    "spotify",
    "vlc",
    "music",
    "settings",
    "system settings",
    "calculator",
    "notepad",
    "explorer",
    "messages",
    "mail",
    "calendar",
    "preview",
    "photo booth",
}

SHORTCUT_MAP = {
    "copy": "copy",
    "control c": "copy",
    "cmd c": "copy",
    "command c": "copy",
    "paste": "paste",
    "control v": "paste",
    "cmd v": "paste",
    "command v": "paste",
    "cut": "cut",
    "control x": "cut",
    "cmd x": "cut",
    "select all": "select_all",
    "control a": "select_all",
    "cmd a": "select_all",
    "undo": "undo",
    "control z": "undo",
    "cmd z": "undo",
    "save": "save",
    "control s": "save",
    "cmd s": "save",
    "new tab": "new_tab",
    "control t": "new_tab",
    "cmd t": "new_tab",
    "close tab": "close_tab",
    "control w": "close_tab",
    "cmd w": "close_tab",
    "find": "find",
    "control f": "find",
    "cmd f": "find",
    "zoom in": "zoom_in",
    "zoom out": "zoom_out",
    "new window": "new_window",
    "control n": "new_window",
    "cmd n": "new_window",
    "minimize": "minimize",
    "minimize window": "minimize",
}


class IntentEngine:
    """Interprets English commands into structured IntentResults."""

    def __init__(self, db: Database, context_engine: ContextEngine) -> None:
        self.db = db
        self.context = context_engine
        self.normalizer = CommandNormalizer(db)

    def learn_correction(self, raw_phrase: str, canonical_phrase: str, capability: Optional[str] = None) -> None:
        self.normalizer.record_correction(raw_phrase, canonical_phrase, capability)

    def _extract_device_hint(self, text: str) -> Optional[str]:
        for tok in text.split():
            if tok in DEVICE_HINTS:
                return DEVICE_HINTS[tok]
        return None

    def _extract_seconds(self, text: str, default: int = 10) -> int:
        m = re.search(r"\b(\d{1,3})\s*(s|sec|secs|second|seconds)?\b", text)
        if m:
            val = int(m.group(1))
            if 1 <= val <= 600:
                return val
        return default

    def _extract_count(self, text: str, default: int = 1, cap: int = 20) -> int:
        words = {
            "once": "1",
            "twice": "2",
            "thrice": "3",
            "one": "1",
            "two": "2",
            "three": "3",
            "four": "4",
            "five": "5",
            "six": "6",
            "seven": "7",
            "eight": "8",
            "nine": "9",
            "ten": "10",
        }
        mapped = " ".join(words.get(tok, tok) for tok in text.split())
        # Strip explicit duration/percent tokens so "in 5 seconds" isn't counted as 5 repeats
        no_units = re.sub(r"\b\d+\s*(?:s|sec|secs|second|seconds|min|mins|minute|minutes|%|percent)\b", "", mapped)
        m_times = re.search(r"\b(\d{1,2})\s*(?:times?|x)\b", no_units)
        if m_times:
            return max(1, min(cap, int(m_times.group(1))))
        m_any = re.search(r"\b(\d{1,2})\b", no_units)
        if m_any:
            return max(1, min(cap, int(m_any.group(1))))
        return default

    def parse(self, raw_input: str) -> IntentResult:
        routing_meta = extract_routing_metadata(raw_input)
        res = self._parse_single(raw_input, routing_meta)
        res.wake_speaker = routing_meta.wake_speaker
        if res.explicit_target is None:
            res.explicit_target = routing_meta.explicit_target
        return res

    def parse_chain(self, raw_input: str) -> list[IntentResult]:
        routing_meta = extract_routing_metadata(raw_input)
        parts = split_chained_commands(routing_meta.cleaned)
        if len(parts) <= 1:
            return [self.parse(raw_input)]
        results: list[IntentResult] = []
        for part in parts:
            sub_meta = extract_routing_metadata(part)
            if sub_meta.wake_speaker is None:
                sub_meta.wake_speaker = routing_meta.wake_speaker
            if sub_meta.explicit_target is None and len(parts) == 1:
                sub_meta.explicit_target = routing_meta.explicit_target
            r = self._parse_single(part, sub_meta)
            r.wake_speaker = sub_meta.wake_speaker
            if r.explicit_target is None:
                r.explicit_target = sub_meta.explicit_target
            results.append(r)
        return results

    def _parse_single(self, raw_input: str, routing_meta: NormalizedCommand) -> IntentResult:
        text_for_norm = routing_meta.cleaned if (routing_meta.wake_speaker or routing_meta.explicit_target) else raw_input
        normalized, corrected_note, _ = self.normalizer.normalize(text_for_norm)
        target_hint = self._extract_device_hint(normalized)
        if not target_hint and routing_meta.explicit_target == "sonam":
            target_hint = "android"

        clean = re.sub(
            r"\b(on|in|to|from)\s+(windows|win|pc|mac|macbook|macos|android|phone|mobile|iphone|ipad|ios|linux|ubuntu|preet|preetx|sonam|desktop|computer|laptop)\b",
            "",
            normalized,
        )
        clean = re.sub(r"^(?:please|can you|could you|would you|will you|hey preet|hey sonam|preet|sonam|just)\s+", "", clean)
        clean = re.sub(r"\s+", " ", clean).strip()

        if not clean:
            if any(g in raw_input.lower() for g in ("hi", "hello", "hey", "ok", "okay", "yes", "yeah", "hmm", "preet", "sonam")):
                return IntentResult("assistant.chat", "assistant.chat", {"query": raw_input}, target_hint, 0.95, False, None, raw_input, normalized, corrected_note, "Greet or acknowledge owner as PREET.")
            return IntentResult("assistant.chat", "assistant.chat", {"query": raw_input, "unmatched": True}, target_hint, 0.2, False, None, raw_input, normalized, corrected_note)

        # 0.0 Explicit Call Routing & Reader Handoff (PREET <-> SONAM)
        if any(k in clean for k in ("pick my call", "answer call", "accept call", "answer the call", "pick up call", "pick up the call")):
            return IntentResult("call.accept", "call.accept", {"route_audio_hfp": True}, "android", 0.98, False, None, raw_input, normalized, corrected_note, "Accept incoming call on SONAM with HFP routing.", explicit_target="sonam")

        if any(k in clean for k in ("decline call", "reject call", "cut call", "decline the call", "reject the call", "end call")):
            return IntentResult("call.reject", "call.reject", {}, "android", 0.98, False, None, raw_input, normalized, corrected_note, "Reject incoming call on SONAM.", explicit_target="sonam")

        if any(k in clean for k in ("send this reading", "continue reading on phone", "continue reading on sonam", "handoff reading", "send reading")):
            return IntentResult(
                "reader.handoff",
                "reader.handoff",
                {
                    "reader_chunks": list(self.context.reader_chunks),
                    "reader_index": int(self.context.reader_index),
                    "reader_source": self.context.reader_source or "Screen",
                },
                "android",
                0.97,
                False,
                None,
                raw_input,
                normalized,
                corrected_note,
                "Hand off current reading session to SONAM.",
                explicit_target="sonam",
            )

        # 0. Shut Down PREET, Quit, Silent Mode, Force Halt & Task Cancel
        if any(k in clean for k in ("shut down", "shutdown", "turn off preet", "goodnight preet", "sleep preet", "quit preet", "exit preet", "go silent", "silent mode")) or clean in {"quit", "silent"}:
            if not any(hw in clean for hw in ("mac", "macbook", "pc", "windows", "computer", "laptop", "system")):
                return IntentResult("system.assistant_shutdown", "system.assistant_shutdown", {}, target_hint, 0.99, False, None, raw_input, normalized, corrected_note, "Shut down PREET safely until started in Settings.")

        if any(k in clean for k in ("force stop", "force halt", "emergency halt", "force update stop")):
            return IntentResult("system.force_halt", "system.force_halt", {}, target_hint, 0.99, False, None, raw_input, normalized, corrected_note, "Force halt PREET safely.")

        if clean in {"stop", "cancel", "abort"} or "stop task" in clean or "cancel task" in clean or "stop reading" in clean:
            if self.context.reader_active or "reading" in clean:
                return IntentResult("reader.stop", "reader.stop", {}, target_hint, 0.98, False, None, raw_input, normalized, corrected_note, "Pause document/screen reader at current sentence.")
            return IntentResult("task.cancel", "task.cancel", {}, target_hint, 0.98, False, None, raw_input, normalized, corrected_note, "Cancel active task and stop speaking.")

        # 0.1 Screen / PDF Document Reader ("read this", "speak this for me", "continue", "restart")
        if any(k in clean for k in ("read this", "read screen", "read pdf", "speak this", "read for me", "speak for me", "read aloud", "read page", "read document")):
            return IntentResult("reader.start", "reader.start", {}, target_hint, 0.96, False, None, raw_input, normalized, corrected_note, "Extract and read open PDF, page, or selected text aloud.")
        if clean in {"continue", "continue reading", "resume reading", "keep reading"}:
            return IntentResult("reader.continue", "reader.continue", {}, target_hint, 0.96, False, None, raw_input, normalized, corrected_note, "Continue reading from saved position.")
        if any(k in clean for k in ("restart reading", "read from start", "start from beginning")) or (clean == "restart" and (self.context.reader_chunks or self.context.reader_active)):
            return IntentResult("reader.restart", "reader.restart", {}, target_hint, 0.96, False, None, raw_input, normalized, corrected_note, "Restart reading from the beginning.")
        if any(k in clean for k in ("show numbers", "number screen", "numbers on screen", "show video numbers", "show red numbers", "number the screen")):
            return IntentResult("browser.show_numbers", "browser.show_numbers", {}, target_hint, 0.95, False, None, raw_input, normalized, corrected_note, "Overlay red clickable numbers onto active software/browser results.")
        if any(k in clean for k in ("hide numbers", "clear numbers", "remove numbers")):
            return IntentResult("browser.show_numbers", "browser.show_numbers", {"clear": True}, target_hint, 0.95, False, None, raw_input, normalized, corrected_note, "Hide floating red number badges.")

        # 0.2 Numbered or ordinal selection ("open 2", "second", "open 3 in new tab", "select 3")
        ord_map = {"first": "1", "1st": "1", "second": "2", "2nd": "2", "third": "3", "3rd": "3", "fourth": "4", "4th": "4", "fifth": "5", "5th": "5", "sixth": "6", "6th": "6", "seventh": "7", "7th": "7", "eighth": "8", "8th": "8"}
        ord_clean = " ".join(ord_map.get(tok, tok) for tok in clean.split())
        new_tab_sel = re.match(r"^(?:open|launch|show)?\s*(?:result|option|item|number|no|link)?\s*(\d{1,2})\s+(?:in|on)\s+(?:a\s+)?(?:new|background)\s+tab$", ord_clean)
        if new_tab_sel:
            idx = int(new_tab_sel.group(1))
            return IntentResult("browser.select_result", "browser.select_result", {"index": idx, "new_tab": True}, target_hint, 0.96, False, None, raw_input, normalized, corrected_note, f"Open result #{idx} in a new tab.")

        num_sel = re.match(r"^(?:open|play|select|choose|pick|call|show|click|tap)?\s*(?:youtube|google|chrome|safari|edge|brave|arc|firefox|spotify|app|result|item)?\s*(?:number|no|result|option|video|song|link|badge)?\s*(\d{1,2})\s*(?:number|result|option)?$", ord_clean)
        if num_sel and (self.context.pending_contacts or self.context.numbered_results):
            idx = int(num_sel.group(1))
            if self.context.pending_contacts:
                return IntentResult("call.dial", "call.dial", {"choice_index": idx}, target_hint, 0.95, False, None, raw_input, normalized, corrected_note, f"Call contact option #{idx}.")
            if self.context.numbered_results:
                return IntentResult("browser.select_result", "browser.select_result", {"index": idx}, target_hint, 0.95, False, None, raw_input, normalized, corrected_note, f"Open numbered result #{idx}.")
        if clean == "more" and self.context.numbered_results and self.context.active_axis not in {"volume", "brightness", "seek"}:
            self.context.set_sticky_control("scroll", "down", 1)
            return IntentResult("ui.scroll", "ui.scroll", {"direction": "down", "amount": 10, "count": 1, "refresh_numbers": True}, target_hint, 0.95, False, None, raw_input, normalized, corrected_note, "Scroll down and refresh numbered results.")

        # 0.22 Sticky Continuous Follow-Up Axis ("more", "up", "down", "3 times", "50") after scroll / volume / brightness / swipe / seek!
        axis = self.context.active_axis
        sticky_dir_toks = {"up", "down", "left", "right", "increase", "decrease", "higher", "lower", "full", "max", "min"}
        sticky_repeat_toks = {"more", "again", "same", "keep going", "next step"}
        clean_toks = clean.split()
        if axis and (
            clean in sticky_repeat_toks
            or (len(clean_toks) <= 3 and all(t in sticky_dir_toks or t in sticky_repeat_toks or t in {"times", "time", "percent", "%"} or t.isdigit() for t in clean_toks))
        ):
            new_dir = (
                "up" if any(t in clean_toks for t in ("up", "increase", "higher")) else
                ("down" if any(t in clean_toks for t in ("down", "decrease", "lower")) else
                ("left" if "left" in clean_toks else
                ("right" if "right" in clean_toks else (self.context.active_direction or "down"))))
            )
            cnt = self._extract_count(clean, 1, cap=20)
            if axis == "scroll":
                self.context.set_sticky_control("scroll", new_dir, cnt)
                return IntentResult("ui.scroll", "ui.scroll", {"direction": new_dir, "amount": 10, "count": cnt}, target_hint, 0.94, False, None, raw_input, normalized, corrected_note, f"Continue scroll {new_dir} x{cnt}.")
            if axis == "volume":
                if "max" in clean_toks or "full" in clean_toks:
                    return IntentResult("audio.set_volume", "audio.set_volume", {"level": 100}, target_hint, 0.95, False, None, raw_input, normalized, corrected_note, "Set volume to 100%.")
                if clean_toks[0].isdigit() and len(clean_toks) == 1 and int(clean_toks[0]) > 10:
                    return IntentResult("audio.set_volume", "audio.set_volume", {"level": min(100, int(clean_toks[0]))}, target_hint, 0.95, False, None, raw_input, normalized, corrected_note, f"Set volume to {clean_toks[0]}%.")
                self.context.set_sticky_control("volume", new_dir, cnt)
                cap_v = "audio.volume_up" if new_dir == "up" else "audio.volume_down"
                return IntentResult(cap_v, cap_v, {"step": min(100, cnt * 10), "count": cnt}, target_hint, 0.94, False, None, raw_input, normalized, corrected_note, f"Continue volume {new_dir} x{cnt}.")
            if axis == "brightness":
                lvl = None
                if "max" in clean_toks or "full" in clean_toks:
                    lvl = 100
                elif "min" in clean_toks:
                    lvl = 15
                elif clean_toks[0].isdigit() and int(clean_toks[0]) > 10:
                    lvl = min(100, int(clean_toks[0]))
                self.context.set_sticky_control("brightness", new_dir, cnt)
                return IntentResult("display.brightness", "display.brightness", {"direction": new_dir, "count": cnt, **({"level": lvl} if lvl is not None else {})}, target_hint, 0.94, False, None, raw_input, normalized, corrected_note, "Adjust brightness.")
            if axis == "swipe":
                d_sw = new_dir if new_dir in {"left", "right", "up", "down"} else (self.context.active_direction or "left")
                self.context.set_sticky_control("swipe", d_sw, cnt)
                return IntentResult("ui.swipe", "ui.swipe", {"direction": d_sw, "count": cnt}, target_hint, 0.94, False, None, raw_input, normalized, corrected_note, f"Continue slide {d_sw} x{cnt}.")
            if axis == "seek":
                fwd = new_dir != "left" and new_dir != "down"
                cap_s = "media.seek_forward" if fwd else "media.seek_backward"
                return IntentResult(cap_s, cap_s, {"seconds": 10 * cnt, "count": max(1, cnt)}, target_hint, 0.93, False, None, raw_input, normalized, corrected_note, "Continue media seek.")

        # 0.2.2 Browser Interactive Pagination ("next page", "previous page", or "yes"/"no" after page-end prompt)
        if self.context.pagination_pending:
            if clean in {"yes", "yeah", "yep", "sure", "ok", "okay", "next", "next page", "show", "go next"}:
                self.context.set_pagination(True, stage="ask_which", browser=self.context.pagination_browser)
                return IntentResult("browser.paginate", "browser.paginate", {"direction": "next", "from_prompt": True, "browser": self.context.pagination_browser}, target_hint, 0.97, False, None, raw_input, normalized, corrected_note, "Navigate to next browser page.")
            if clean in {"no", "nope", "nah", "cancel", "stop", "stay"}:
                self.context.set_pagination(False, stage="idle")
                return IntentResult("browser.paginate", "browser.paginate", {"direction": "cancel"}, target_hint, 0.97, False, None, raw_input, normalized, corrected_note, "Stay on current browser page.")
            if clean in {"previous", "prev", "previous page", "go back", "back"}:
                return IntentResult("browser.paginate", "browser.paginate", {"direction": "previous", "from_prompt": True, "browser": self.context.pagination_browser}, target_hint, 0.97, False, None, raw_input, normalized, corrected_note, "Navigate to previous browser page.")

        if any(k in clean for k in ("next page", "page next", "show next page")):
            return IntentResult("browser.paginate", "browser.paginate", {"direction": "next", "browser": self.context.pagination_browser}, target_hint, 0.96, False, None, raw_input, normalized, corrected_note, "Show next browser page.")
        if any(k in clean for k in ("previous page", "prev page", "page previous", "last page")):
            return IntentResult("browser.paginate", "browser.paginate", {"direction": "previous", "browser": self.context.pagination_browser}, target_hint, 0.96, False, None, raw_input, normalized, corrected_note, "Show previous browser page.")

        # 0.2.3 Custom Greeting Template Save ("save greeting ...", "when i say good morning say ...")
        greet_save_m = re.match(r"^(?:save|set|change|update)\s+(?:my\s+)?greeting\s+(?:to|as)?\s*(.+)$", raw_input.strip(), re.IGNORECASE)
        when_greet_m = re.match(r"^when\s+i\s+say\s+(?:good\s+)?(?:morning|hello|hi)\s+(?:say|reply|speak)\s+(.+)$", raw_input.strip(), re.IGNORECASE)
        if greet_save_m or when_greet_m:
            tmpl = (greet_save_m.group(1) if greet_save_m else when_greet_m.group(1)).strip(" \"'")
            if tmpl:
                return IntentResult("assistant.save_greeting", "assistant.save_greeting", {"template": tmpl}, target_hint, 0.97, False, None, raw_input, normalized, corrected_note, "Save custom greeting reply.")

        # 0.2.5 Desktop Companion Customization / Show-Hide Desktop Apps / Intro
        if any(k in clean for k in ("show desktop items", "show desktop apps", "show all apps", "show desktop", "show widgets", "show interface", "show all items")):
            return IntentResult("companion.control", "companion.control", {"action": "show_desktop_items"}, target_hint, 0.96, False, None, raw_input, normalized, corrected_note, "Show desktop applications and controls.")
        if any(k in clean for k in ("hide desktop items", "hide desktop apps", "hide all apps", "hide desktop", "hide widgets", "hide interface", "pure view", "pure mode")):
            return IntentResult("companion.control", "companion.control", {"action": "hide_desktop_items"}, target_hint, 0.96, False, None, raw_input, normalized, corrected_note, "Hide other desktop apps for pure animated desktop view.")
        if any(k in clean for k in ("customize desktop", "edit layout", "move character", "resize widget", "desktop companion", "replay intro", "startup animation", "hide character", "show character")):
            act = "replay_intro" if ("intro" in clean or "animation" in clean) else ("hide_character" if "hide" in clean else ("show_character" if "show" in clean else "toggle_customize"))
            return IntentResult("companion.control", "companion.control", {"action": act}, target_hint, 0.94, False, None, raw_input, normalized, corrected_note, f"Desktop companion control: {act}.")

        # 0.3 Shortcuts ("ctrl c", "copy", "paste", etc.) & Click Button ("click download")
        for phrase, shortcut_id in SHORTCUT_MAP.items():
            if phrase == "copy" and "clipboard" in clean:
                continue
            if clean == phrase or clean.startswith(phrase + " "):
                return IntentResult("ui.shortcut", "ui.shortcut", {"shortcut": shortcut_id}, target_hint, 0.95, False, None, raw_input, normalized, corrected_note, f"Execute keyboard shortcut '{shortcut_id}'.")

        if clean.startswith("click ") and "photo" not in clean and "picture" not in clean:
            btn_name = raw_input.strip()[6:].strip()
            if btn_name:
                return IntentResult("ui.click_button", "ui.click_button", {"button_name": btn_name}, target_hint, 0.90, False, None, raw_input, normalized, corrected_note, f"Click UI button '{btn_name}' (requires Accessibility).")

        # 0.4 Calls & Busy Mode
        if any(k in clean for k in ("i am busy", "am busy", "handle my call")):
            mins = None
            m_min = re.search(r"\b(\d{1,3})\s*(min|mins|minute|minutes)\b", clean)
            if m_min:
                mins = int(m_min.group(1))
            return IntentResult("call.busy_mode", "call.busy_mode", {"minutes": mins}, target_hint, 0.95, False, None, raw_input, normalized, corrected_note, "Enable Busy Mode call handler.")

        if any(k in clean for k in ("now i am free", "i am free", "stop busy", "call summary")):
            return IntentResult("call.free_summary", "call.free_summary", {}, target_hint, 0.95, False, None, raw_input, normalized, corrected_note, "Disable Busy Mode and summarize calls.")

        if clean.startswith("call "):
            target = clean[5:].strip()
            if target:
                return IntentResult("call.lookup", "call.lookup", {"query": target}, target_hint, 0.93, False, None, raw_input, normalized, corrected_note, f"Find contact '{target}' to call.")

        # 0.5 Greetings, Farewells, Time/Date/Day, Identity & Basic Conversational Queries (English, Hindi & Hinglish)
        raw_low = raw_input.lower().strip()
        is_scheduling = any(w in clean or w in raw_low for w in ("alarm", "remind", "timer", "note", "task", "schedule"))
        is_time_q = not is_scheduling and (
            clean in {"time", "time now", "current time", "clock"}
            or any(
                k in clean or k in raw_low
                for k in (
                    "what is the time", "what's the time", "whats the time", "what the time",
                    "what time", "time now", "time right now", "tell me time", "tell me the time",
                    "time please", "time kya", "kitne baje", "samay", "waqt", "current time",
                )
            )
        )
        is_date_day_q = not is_scheduling and not any(w in clean for w in ("open", "launch", "search", "find")) and (
            clean in {"date", "today", "day", "today date", "day today", "month", "year"}
            or any(
                k in clean or k in raw_low
                for k in (
                    "today date", "today's date", "todays date", "date today", "what date",
                    "what is the date", "what's the date", "aaj ki date", "aaj kya date",
                    "which day", "what day", "day today", "aaj ka din", "aaj kaun sa din",
                    "which month", "what month", "which year", "what year",
                )
            )
        )
        if (
            is_time_q
            or is_date_day_q
            or clean in {
                "hi", "hii", "hiii", "hello", "helo", "hey", "bye", "goodbye", "tata",
                "help", "thanks", "thank", "ok", "okay", "fine", "good", "nice", "great",
                "cool", "awesome", "yes", "yeah", "yep", "namaste", "welcome",
                "morning", "gm", "afternoon", "evening", "night", "gn",
            }
            or any(
                k in clean or k in raw_low
                for k in (
                    "who are you",
                    "who r u",
                    "what is your name",
                    "what's your name",
                    "your name",
                    "kaun ho",
                    "who created",
                    "your creator",
                    "you creator",
                    "is creator",
                    "creator",
                    "who made",
                    "who built",
                    "who developed",
                    "himanshu sharma",
                    "kisne banaya",
                    "what can you do",
                    "what can do",
                    "kya kar sakti",
                    "what are you doing",
                    "what are doing",
                    "kya kar rahi",
                    "i am tired",
                    "i am sad",
                    "i am happy",
                    "i am fine",
                    "i'm fine",
                    "i am good",
                    "i'm good",
                    "all good",
                    "miss you",
                    "love you",
                    "sorry",
                    "morning preet",
                    "good morning",
                    "good afternoon",
                    "good evening",
                    "good night",
                    "good bye",
                    "goodbye",
                    "bye bye",
                    "see you",
                    "take care",
                    "sweet dreams",
                    "how are you",
                    "how r u",
                    "what's up",
                    "whats up",
                    "kaise ho",
                    "kaisi ho",
                    "kya haal",
                    "are you there",
                    "can you hear",
                    "sun rahi",
                    "wake up",
                    "thank you",
                    "nice to meet",
                    "well done",
                    "namaste",
                )
            )
        ):
            return IntentResult("assistant.chat", "assistant.chat", {"query": raw_input}, target_hint, 0.96, False, None, raw_input, normalized, corrected_note, "Respond conversationally in English or Hinglish as PREET.")

        # 0.6 Accessibility / Desktop Permission Settings
        if any(k in clean for k in ("screen permission", "desktop permission", "accessibility", "grant permission", "permission settings", "permissions")):
            return IntentResult("permission.open_settings", "permission.open_settings", {"pane": "accessibility"}, target_hint, 0.95, False, None, raw_input, normalized, corrected_note, "Open macOS Accessibility settings.")

        # 0.65 Offline Agents Suite (100% offline — zero cloud APIs): Dictionary, Workspace Matrix, Protocols, LAN Scan, Timers, Cerebro Graph, Folder Organizer, Clipboard Write/Clear
        if any(k in clean or k in raw_low for k in ("define ", "definition of ", "meaning of ", "what is the meaning of ", "what does ")) and not any(w in clean for w in ("open", "timer", "remind")):
            w_m = re.search(r"(?:define|definition of|meaning of|what is the meaning of)\s+([a-zA-Z0-9\-\s']{2,40})$", raw_low)
            if not w_m:
                w_m = re.search(r"what does\s+([a-zA-Z0-9\-\s']{2,40}?)\s+mean", raw_low)
            if w_m:
                word = w_m.group(1).strip(" ?.!")
                return IntentResult("dictionary.define", "dictionary.define", {"word": word}, target_hint, 0.96, False, None, raw_input, normalized, corrected_note, f"Define '{word}' offline.")

        if any(k in clean or k in raw_low for k in ("coding mode", "code mode", "coding ka man", "developer mode", "study mode", "padhai mode", "padhai ka man", "gaming mode", "game mode", "cyber audit", "recon mode", "chill mode", "cinema mode", "creator mode", "editing setup")):
            mode_key = (
                "coding" if any(x in raw_low for x in ("coding", "code", "developer")) else
                "study" if any(x in raw_low for x in ("study", "padhai", "research")) else
                "gaming" if any(x in raw_low for x in ("gaming", "game")) else
                "cyber_audit" if any(x in raw_low for x in ("cyber", "audit", "recon")) else
                "chill" if any(x in raw_low for x in ("chill", "cinema", "movie")) else
                "creator"
            )
            return IntentResult("workspace.matrix", "workspace.matrix", {"mode": mode_key}, target_hint, 0.96, False, None, raw_input, normalized, corrected_note, f"Activate offline workspace matrix '{mode_key}'.")

        if any(k in clean or k in raw_low for k in ("protocol lockdown", "lockdown protocol", "protocol focus", "focus protocol", "protocol cinema", "cinema protocol", "protocol night", "night protocol")):
            proto = (
                "lockdown" if "lockdown" in raw_low else
                "focus" if "focus" in raw_low else
                "cinema" if "cinema" in raw_low else
                "night"
            )
            return IntentResult("protocol.run", "protocol.run", {"protocol": proto}, target_hint, 0.96, False, None, raw_input, normalized, corrected_note, f"Run offline macro protocol '{proto}'.")

        if any(k in clean or k in raw_low for k in ("scan network", "scan lan", "network scan", "lan scan", "lan devices", "network devices", "connected on lan", "check lan", "open ports")):
            return IntentResult("network.scan", "network.scan", {"quick": True}, target_hint, 0.96, False, None, raw_input, normalized, corrected_note, "Scan local LAN devices offline.")

        if any(k in clean or k in raw_low for k in ("organize downloads", "clean downloads", "sort downloads", "organize desktop", "sort desktop files")):
            tgt = "desktop" if "desktop" in raw_low else "downloads"
            return IntentResult("file.organize", "file.organize", {"folder": tgt}, target_hint, 0.95, False, None, raw_input, normalized, corrected_note, f"Organize {tgt} folder into categories.")

        if any(k in clean or k in raw_low for k in ("undo organize", "restore organized", "undo sort")):
            return IntentResult("file.undo_organize", "file.undo_organize", {}, target_hint, 0.95, False, None, raw_input, normalized, corrected_note, "Undo last folder organization.")

        if any(k in clean or k in raw_low for k in ("link ", "cerebro link", "connect memory ")) and (" to " in raw_low or " with " in raw_low) and not any(w in clean for w in ("bluetooth", "sonam", "wifi", "bt")):
            lm = re.search(r"(?:link|connect memory)\s+(.+?)\s+(?:to|with|and)\s+(.+)$", raw_input.strip(), re.IGNORECASE)
            if lm:
                a, b = lm.group(1).strip(), lm.group(2).strip(" .")
                return IntentResult("cerebro.link", "cerebro.link", {"entity_a": a, "entity_b": b}, target_hint, 0.95, False, None, raw_input, normalized, corrected_note, f"Link '{a}' to '{b}' in Cerebro graph.")

        if clean.startswith("recall ") or "cerebro recall" in raw_low or raw_low.startswith("search memory "):
            rq = re.sub(r"^(?:cerebro\s+)?(?:recall|search\s+memory)\s+", "", raw_input.strip(), flags=re.IGNORECASE).strip()
            if rq:
                return IntentResult("cerebro.recall", "cerebro.recall", {"query": rq}, target_hint, 0.95, False, None, raw_input, normalized, corrected_note, f"Semantic recall for '{rq}'.")

        if any(k in clean or k in raw_low for k in ("timer", "countdown")) and re.search(r"\b\d+\b", raw_low):
            mins_m = re.search(r"\b(\d{1,3})\s*(?:m|min|mins|minute|minutes)\b", raw_low)
            secs_m = re.search(r"\b(\d{1,4})\s*(?:s|sec|secs|second|seconds)\b", raw_low)
            total_s = (int(mins_m.group(1)) * 60 if mins_m else 0) + (int(secs_m.group(1)) if secs_m else 0)
            if total_s <= 0:
                num_m = re.search(r"\b(\d{1,3})\b", raw_low)
                total_s = (int(num_m.group(1)) * 60) if num_m else 60
            lbl_m = re.search(r"\b(?:for|about|called)\s+([a-zA-Z0-9\s]{2,40})$", raw_input.strip(), re.IGNORECASE)
            lbl = lbl_m.group(1).strip() if lbl_m and not re.match(r"^\d+\s*(?:sec|min|s|m)", lbl_m.group(1).strip(), re.I) else "Countdown Timer"
            return IntentResult("timer.create", "timer.create", {"seconds": total_s, "label": lbl}, target_hint, 0.96, False, None, raw_input, normalized, corrected_note, f"Start {total_s}s offline timer.")

        # 0.7 Notes, Daily Tasks, Clipboard, Alarms & Reminders
        if any(k in clean for k in ("done note", "complete note", "complete task", "done task", "finish task", "mark task done")):
            num_m = re.search(r"\b(\d{1,2})\b", clean)
            idx = int(num_m.group(1)) if num_m else 1
            return IntentResult("note.complete", "note.complete", {"index": idx}, target_hint, 0.95, False, None, raw_input, normalized, corrected_note, f"Mark daily task/note #{idx} complete.")

        if any(k in clean for k in ("show note", "my note", "list note", "notes", "my task", "show task", "list task", "to do list", "todo list")):
            if not any(w in clean for w in ("take", "create", "add", "write")):
                return IntentResult("note.list", "note.list", {}, target_hint, 0.95, False, None, raw_input, normalized, corrected_note, "List saved notes and daily tasks.")

        if any(k in clean for k in ("take a note", "take note", "create note", "add note", "write note", "add task", "daily task", "small task")):
            note_txt = re.sub(r"^.*?\b(?:note|task)\b", "", raw_input, flags=re.IGNORECASE).strip(" :-")
            if note_txt:
                return IntentResult("note.create", "note.create", {"text": note_txt}, target_hint, 0.94, False, None, raw_input, normalized, corrected_note, "Save note or daily task.")

        if "clipboard" in clean:
            if any(w in clean for w in ("clear", "empty", "wipe", "clean")):
                return IntentResult("clipboard.clear", "clipboard.clear", {}, target_hint, 0.95, False, None, raw_input, normalized, corrected_note, "Clear system clipboard.")
            cm = re.search(r"(?:copy|put|set)\s+(.+?)\s+(?:to|in|into|on)\s+clipboard", raw_input.strip(), re.IGNORECASE)
            if cm:
                return IntentResult("clipboard.write", "clipboard.write", {"text": cm.group(1).strip()}, target_hint, 0.95, False, None, raw_input, normalized, corrected_note, "Copy text to clipboard.")
            return IntentResult("clipboard.read", "clipboard.read", {}, target_hint, 0.93, False, None, raw_input, normalized, corrected_note, "Read clipboard.")

        if any(k in clean for k in ("show alarm", "my alarm", "list alarm", "alarms")):
            return IntentResult("alarm.list", "alarm.list", {}, target_hint, 0.95, False, None, raw_input, normalized, corrected_note, "List scheduled alarms.")

        if any(k in clean for k in ("alarm", "wake me", "wakup")):
            return IntentResult("alarm.create", "alarm.create", {"raw_text": raw_input}, target_hint, 0.96, False, None, raw_input, normalized, corrected_note, "Set alarm.")

        if any(k in clean for k in ("complete reminder", "mark reminder", "completed my work", "finished my work", "done work", "finish work", "done reminder", "work done", "task completed")):
            num_m = re.search(r"\b(\d{1,2})\b", clean)
            idx = int(num_m.group(1)) if num_m else None
            return IntentResult("reminder.complete", "reminder.complete", {"query": raw_input, **({"index": idx} if idx else {})}, target_hint, 0.95, False, None, raw_input, normalized, corrected_note, "Mark reminder or work item completed.")

        if any(k in clean for k in ("pending work", "remind me my work", "incomplete work", "missed reminder", "overdue", "show reminder", "my reminder", "list reminder", "reminders", "my work")):
            if not any(w in clean for w in ("set", "add", "create")):
                return IntentResult("reminder.list", "reminder.list", {"include_pending_work": True}, target_hint, 0.95, False, None, raw_input, normalized, corrected_note, "List scheduled reminders and unfinished work.")

        if any(k in clean for k in ("remind", "reminder", "daily", "timer")):
            return IntentResult("reminder.create", "reminder.create", {"raw_text": raw_input}, target_hint, 0.95, False, None, raw_input, normalized, corrected_note, "Create reminder or timer.")

        # 0.8 Torch / Light
        if any(k in clean for k in ("torch", "flashlight")) or ("light" in clean.split() and any(w in clean.split() for w in ("on", "off", "turn", "close", "open"))):
            turn_on = not any(w in clean.split() for w in ("off", "close", "stop"))
            return IntentResult("device.torch", "device.torch", {"on": turn_on}, target_hint, 0.94, False, None, raw_input, normalized, corrected_note, f"Turn {'on' if turn_on else 'off'} torch.")

        # 0.9 Camera & Photo Capture (with optional count & delay: "click 4 photos", "click photo in 5 seconds")
        if "camera" in clean or "photo" in clean:
            if any(w in clean.split() for w in ("click", "take", "capture", "photo")):
                delay = self._extract_seconds(clean, 0) if ("after" in clean or re.search(r"\b\d+\s*(s|sec|secs|second|seconds)\b", clean)) else 0
                count = self._extract_count(clean, 1, cap=10)
                return IntentResult("camera.capture", "camera.capture", {"delay_seconds": delay, "count": count}, target_hint, 0.95, False, None, raw_input, normalized, corrected_note, f"Capture {count} photo(s) (delay {delay}s).")
            return IntentResult("camera.open", "camera.open", {}, target_hint, 0.94, False, None, raw_input, normalized, corrected_note, "Open camera.")

        # 0.95 Slide / Swipe N times ("slide 4 times left", "swipe right 3 times")
        if any(w in clean.split() for w in ("slide", "swipe", "flick")):
            direction = "left" if "left" in clean.split() else ("right" if "right" in clean.split() else ("up" if "up" in clean.split() else ("down" if "down" in clean.split() else "left")))
            count = self._extract_count(clean, 1, cap=20)
            self.context.set_sticky_control("swipe", direction, count)
            return IntentResult("ui.swipe", "ui.swipe", {"direction": direction, "count": count}, target_hint, 0.95, False, None, raw_input, normalized, corrected_note, f"Slide {direction} {count} time(s).")

        # 0.96 Wi-Fi, Nearby Wi-Fi, Bluetooth, Hotspot, Brightness, Clear Notifications, Suspicious Files, Context Analyze
        if "wifi" in clean.split():
            if any(w in clean.split() for w in ("nearby", "scan", "available", "list", "show", "check")):
                return IntentResult("wifi.scan", "wifi.scan", {}, target_hint, 0.95, False, None, raw_input, normalized, corrected_note, "Scan nearby Wi-Fi networks.")
            turn_on = not any(w in clean.split() for w in ("off", "disable", "stop", "close"))
            return IntentResult("wifi.toggle", "wifi.toggle", {"on": turn_on}, target_hint, 0.94, False, None, raw_input, normalized, corrected_note, f"Turn {'on' if turn_on else 'off'} Wi-Fi.")

        if "bluetooth" in clean.split() or clean.startswith("connect to ") or clean.startswith("connect bluetooth "):
            if "bluetooth" in clean.split() and any(w in clean.split() for w in ("off", "disable", "stop", "close")):
                return IntentResult("bluetooth.toggle", "bluetooth.toggle", {"on": False}, target_hint, 0.94, False, None, raw_input, normalized, corrected_note, "Turn off Bluetooth.")
            if "bluetooth" in clean.split() and clean_toks and any(w in clean.split() for w in ("on", "enable")) and "connect" not in clean.split():
                return IntentResult("bluetooth.toggle", "bluetooth.toggle", {"on": True}, target_hint, 0.94, False, None, raw_input, normalized, corrected_note, "Turn on Bluetooth.")
            if "connect" in clean.split():
                dev_q = re.sub(r"\b(connect|bluetooth|to|device|my|the)\b", "", clean).strip()
                if dev_q:
                    return IntentResult("bluetooth.connect", "bluetooth.connect", {"device_name": dev_q}, target_hint, 0.94, False, None, raw_input, normalized, corrected_note, f"Connect Bluetooth device '{dev_q}'.")
            return IntentResult("bluetooth.list", "bluetooth.list", {}, target_hint, 0.93, False, None, raw_input, normalized, corrected_note, "List paired Bluetooth devices.")

        if "hotspot" in clean.split():
            return IntentResult("hotspot.open", "hotspot.open", {}, target_hint, 0.94, False, None, raw_input, normalized, corrected_note, "Open Hotspot settings.")

        if "brightness" in clean.split():
            lvl_m = re.search(r"\b(\d{1,3})\b", clean)
            cnt = self._extract_count(clean, 1, cap=10)
            direction = "down" if any(w in clean.split() for w in ("down", "decrease", "low", "dim", "kam")) else "up"
            params: dict = {"direction": direction, "count": cnt}
            if "full" in clean.split() or "max" in clean.split():
                params["level"] = 100
            elif "min" in clean.split():
                params["level"] = 15
            elif lvl_m and "%" in raw_input or (lvl_m and int(lvl_m.group(1)) > 10):
                params["level"] = max(5, min(100, int(lvl_m.group(1))))
            self.context.set_sticky_control("brightness", direction, cnt)
            return IntentResult("display.brightness", "display.brightness", params, target_hint, 0.95, False, None, raw_input, normalized, corrected_note, "Adjust screen brightness.")

        if "notifications" in clean.split() and any(w in clean.split() for w in ("clear", "clean", "dismiss", "remove")):
            return IntentResult("notifications.clear", "notifications.clear", {}, target_hint, 0.95, False, None, raw_input, normalized, corrected_note, "Clear notifications.")

        if "suspicious" in clean or ("scan" in clean and any(w in clean for w in ("file", "files", "download", "downloads", "security", "virus", "malware"))):
            return IntentResult("security.scan_files", "security.scan_files", {}, target_hint, 0.95, False, None, raw_input, normalized, corrected_note, "Scan Downloads & Desktop for suspicious files.")

        if any(k in clean for k in ("what is playing", "what's playing", "analyze screen", "analyze what is running", "analyze background", "what is open")):
            return IntentResult("context.analyze", "context.analyze", {}, target_hint, 0.94, False, None, raw_input, normalized, corrected_note, "Analyze running apps and background media.")

        # 1. Browser Back / Forward / Refresh / Tabs / Downloads / Bookmarks / History / Open App & Search
        if any(k in clean for k in ("new tab", "open new tab", "open a new tab", "create tab")):
            return IntentResult("browser.action", "browser.action", {"action": "new_tab"}, target_hint, 0.96, False, None, raw_input, normalized, corrected_note, "Open a new browser tab.")
        if any(k in clean for k in ("close tab", "close this tab", "close current tab")):
            return IntentResult("browser.action", "browser.action", {"action": "close_tab"}, target_hint, 0.96, False, None, raw_input, normalized, corrected_note, "Close active browser tab.")
        if any(k in clean for k in ("bookmark", "bookmarks", "show bookmark", "open bookmark")):
            return IntentResult("browser.action", "browser.action", {"action": "bookmarks"}, target_hint, 0.96, False, None, raw_input, normalized, corrected_note, "Open/show bookmarks.")
        if clean in {"downloads", "open downloads", "show downloads", "download", "open download"} or clean.startswith("open download"):
            return IntentResult("browser.action", "browser.action", {"action": "downloads"}, target_hint, 0.96, False, None, raw_input, normalized, corrected_note, "Open browser downloads.")
        if clean in {"history", "open history", "show history", "browser history"}:
            return IntentResult("browser.action", "browser.action", {"action": "history"}, target_hint, 0.96, False, None, raw_input, normalized, corrected_note, "Open browser history.")

        if clean in {"go back", "page back", "back"} or ("browser" in clean or "page" in clean or "tab" in clean) and ("back" in clean or "backward" in clean):
            return IntentResult("browser.back", "browser.back", {}, target_hint, 0.94, False, None, raw_input, normalized, corrected_note, "Navigate browser back.")
        if clean in {"go forward", "page forward"} or ("browser" in clean or "page" in clean or "tab" in clean) and ("forward" in clean or "next" in clean):
            return IntentResult("browser.forward", "browser.forward", {}, target_hint, 0.94, False, None, raw_input, normalized, corrected_note, "Navigate browser forward.")
        if clean in {"refresh", "reload"} or ("browser" in clean or "page" in clean or "tab" in clean) and ("refresh" in clean or "reload" in clean):
            return IntentResult("browser.refresh", "browser.refresh", {}, target_hint, 0.94, False, None, raw_input, normalized, corrected_note, "Refresh browser.")

        # In-app action: "in <app> search/find/open <query>" or "open <item> in <app>"
        in_app_m = re.match(r"^(?:in|inside)\s+([a-z0-9\s]+?)\s+(search|find|open)\s+(.+)$", clean)
        if not in_app_m:
            in_app_m2 = re.match(r"^(search|find|open)\s+(.+?)\s+(?:in|inside)\s+([a-z0-9\s]+)$", clean)
            if in_app_m2:
                act_v, q_v, app_v = in_app_m2.group(1), in_app_m2.group(2).strip(), in_app_m2.group(3).strip()
            else:
                act_v = q_v = app_v = ""
        else:
            app_v, act_v, q_v = in_app_m.group(1).strip(), in_app_m.group(2), in_app_m.group(3).strip()
        if app_v and q_v and app_v not in {"my", "the", "this", "browser", "web"}:
            if any(b in app_v for b in ("safari", "chrome", "brave", "arc", "edge", "firefox", "browser")):
                eng = "youtube" if "youtube" in q_v else ("spotify" if "spotify" in q_v else "google")
                cq = re.sub(r"\b(?:on|in)\s+(?:youtube|spotify|google)\b", "", q_v).strip() or q_v
                bname = "safari" if "safari" in app_v else ("edge" if "edge" in app_v else ("firefox" if "firefox" in app_v else ("arc" if "arc" in app_v else ("brave" if "brave" in app_v else "chrome"))))
                return IntentResult("browser.search", "browser.search", {"engine": eng, "app_name": bname, "query": cq}, target_hint, 0.96, False, None, raw_input, normalized, corrected_note, f"Open {bname} and search '{cq}'.")
            return IntentResult("ui.in_app_command", "ui.in_app_command", {"app_name": app_v, "action": act_v, "query": q_v}, target_hint, 0.94, False, None, raw_input, normalized, corrected_note, f"Run '{act_v} {q_v}' inside {app_v}.")

        open_search_m = re.match(r"^(?:open|launch)\s+([a-z0-9\s]+?)\s+(?:and\s+)?(?:search|find|play)\s+(.+)$", clean)
        if open_search_m:
            app_or_site = open_search_m.group(1).strip()
            q = open_search_m.group(2).strip()
            combined_os = f"{app_or_site} {q}".lower()
            engine = "youtube" if "youtube" in combined_os else ("spotify" if "spotify" in combined_os else "google")
            # Strip chained "for youtube and search ..." / "youtube for ..." noise from query & normalize browser name
            q = re.sub(r"^(?:for\s+)?(?:youtube|spotify|google)\s*(?:and\s+(?:search|find|play)\s*|for\s+)?", "", q, flags=re.IGNORECASE).strip()
            q = re.sub(r"\s+(?:on|in)\s+(?:youtube|spotify|google)\s*$", "", q, flags=re.IGNORECASE).strip()
            target_browser = (
                "safari" if "safari" in app_or_site else
                "edge" if "edge" in app_or_site else
                "firefox" if "firefox" in app_or_site else
                "arc" if "arc" in app_or_site else
                "brave" if "brave" in app_or_site else
                ("chrome" if "chrome" in app_or_site else app_or_site)
            )
            if q:
                return IntentResult("browser.search", "browser.search", {"engine": engine, "app_name": target_browser, "query": q}, target_hint, 0.96, False, None, raw_input, normalized, corrected_note, f"Open {target_browser} and search '{q}' with red numbered badges.")

        if ("youtube" in clean or "google" in clean) and any(w in clean.split() for w in ("search", "play", "find", "for")) or (clean.startswith("youtube ") and len(clean.split()) >= 2):
            engine = "youtube" if "youtube" in clean else "google"
            browser_hint = "safari" if "safari" in clean else ("chrome" if "chrome" in clean else "")
            q = re.sub(r"\b(youtube|google|safari|chrome|search|play|find|for|and|open|show|video|on|in)\b", "", clean).strip()
            if q:
                return IntentResult("browser.search", "browser.search", {"engine": engine, "query": q, **({"app_name": browser_hint} if browser_hint else {})}, target_hint, 0.95, False, None, raw_input, normalized, corrected_note, f"Search {engine} for '{q}'.")

        for site, url in SITE_URLS.items():
            if site in clean.split():
                return IntentResult("browser.open_url", "browser.open_url", {"url": url}, target_hint, 0.93, False, None, raw_input, normalized, corrected_note, f"Open {site}.")

        # 2. Media Playback vs YouTube Song/Video Search
        toks_play = clean.split()
        if any(w in toks_play for w in ("play", "pause", "playpause", "resume")):
            if "play" in toks_play and "pause" not in toks_play and "resume" not in toks_play:
                after_play = re.sub(r"^(?:(?:please|can you|could you|hey\s+preet|preet|just)\s+)*(?:open\s+and\s+)?play\s+", "", raw_input.strip().lower()).strip()
                generic_media = {"", "it", "this", "that", "music", "song", "songs", "video", "videos", "track", "media", "audio", "playback"}
                if after_play and after_play not in generic_media and len(after_play.split()) >= 2:
                    cleaned_q = re.sub(r"\b(?:on youtube|in youtube|on spotify|youtube)\b", "", after_play).strip()
                    eng = "spotify" if "spotify" in after_play else "youtube"
                    if cleaned_q:
                        return IntentResult("browser.search", "browser.search", {"engine": eng, "query": cleaned_q}, target_hint, 0.94, False, None, raw_input, normalized, corrected_note, f"Search and play '{cleaned_q}' on {eng}.")
            mode = "pause" if "pause" in toks_play and "play" not in toks_play else ("play" if "play" in toks_play and "pause" not in toks_play else "toggle")
            return IntentResult("media.play_pause", "media.play_pause", {"mode": mode}, target_hint, 0.95, False, None, raw_input, normalized, corrected_note, f"Media {mode}.")

        if "forward" in clean.split() or "fastforward" in clean.split() or "skip" in clean.split() and re.search(r"\b\d+\s*(s|sec|secs|second|seconds)\b", clean):
            secs = self._extract_seconds(clean, 10)
            steps = max(1, min(12, round(secs / 5)))
            self.context.set_sticky_control("seek", "right", steps)
            return IntentResult("media.seek_forward", "media.seek_forward", {"seconds": secs, "count": steps}, target_hint, 0.94, False, None, raw_input, normalized, corrected_note, f"Seek forward {secs}s.")

        if "backward" in clean.split() or "rewind" in clean.split():
            secs = self._extract_seconds(clean, 10)
            steps = max(1, min(12, round(secs / 5)))
            self.context.set_sticky_control("seek", "left", steps)
            return IntentResult("media.seek_backward", "media.seek_backward", {"seconds": secs, "count": steps}, target_hint, 0.94, False, None, raw_input, normalized, corrected_note, f"Seek backward {secs}s.")

        if "next" in clean.split() or "skip" in clean.split():
            count = self._extract_count(clean, 1, cap=20)
            return IntentResult("media.next", "media.next", {"count": count}, target_hint, 0.95, False, None, raw_input, normalized, corrected_note, f"Next track {count} time(s).")

        if "previous" in clean.split():
            count = self._extract_count(clean, 1, cap=20)
            return IntentResult("media.previous", "media.previous", {"count": count}, target_hint, 0.95, False, None, raw_input, normalized, corrected_note, f"Previous track {count} time(s).")

        # 3. Audio / Volume
        if "mute" in clean.split() or "unmute" in clean.split():
            return IntentResult("audio.mute", "audio.mute", {"muted": "unmute" not in clean.split()}, target_hint, 0.94, False, None, raw_input, normalized, corrected_note, "Toggle mute.")

        if "volume" in clean or "sound" in clean:
            if "full" in clean or "max" in clean:
                self.context.set_sticky_control("volume", "up", 1)
                return IntentResult("audio.set_volume", "audio.set_volume", {"level": 100}, target_hint, 0.95, False, None, raw_input, normalized, corrected_note, "Set volume to 100%.")
            if "up" in clean or "increase" in clean or "high" in clean:
                count = self._extract_count(clean, 1, cap=10)
                self.context.set_sticky_control("volume", "up", count)
                return IntentResult("audio.volume_up", "audio.volume_up", {"step": min(100, count * 10), "count": count}, target_hint, 0.94, False, None, raw_input, normalized, corrected_note, f"Increase volume x{count}.")
            if "down" in clean or "decrease" in clean or "low" in clean:
                count = self._extract_count(clean, 1, cap=10)
                self.context.set_sticky_control("volume", "down", count)
                return IntentResult("audio.volume_down", "audio.volume_down", {"step": min(100, count * 10), "count": count}, target_hint, 0.94, False, None, raw_input, normalized, corrected_note, f"Decrease volume x{count}.")
            level_match = re.search(r"\b(\d{1,3})\b", clean)
            if level_match:
                lvl = max(0, min(100, int(level_match.group(1))))
                self.context.set_sticky_control("volume", "up", 1)
                return IntentResult("audio.set_volume", "audio.set_volume", {"level": lvl}, target_hint, 0.96, False, None, raw_input, normalized, corrected_note, f"Set volume to {lvl}%.")
            return IntentResult("audio.get_volume", "audio.get_volume", {}, target_hint, 0.88, False, None, raw_input, normalized, corrected_note, "Check volume.")

        # 4. Scroll / Type / Send Message / Keypress
        if "scroll" in clean:
            direction = "up" if "up" in clean else ("left" if "left" in clean else ("right" if "right" in clean else "down"))
            count = self._extract_count(clean, 1, cap=20)
            self.context.set_sticky_control("scroll", direction, count)
            return IntentResult("ui.scroll", "ui.scroll", {"direction": direction, "amount": 10, "count": count, "refresh_numbers": bool(self.context.numbered_results)}, target_hint, 0.94, False, None, raw_input, normalized, corrected_note, f"Scroll {direction} {count} time(s).")

        if clean.startswith("type ") or clean.startswith("write ") or normalized.startswith("type "):
            txt = re.sub(r"^(?:hey\s+preet|preet)?\s*(?:type|write|likho|likh)\s*", "", raw_input.strip(), flags=re.IGNORECASE).strip()
            if txt:
                return IntentResult("ui.type_text", "ui.type_text", {"text": txt}, target_hint, 0.93, False, None, raw_input, normalized, corrected_note, f"Type '{txt}'.")

        if clean.startswith("send message ") or clean.startswith("message ") or ("send " in clean and any(k in clean for k in ("whatsapp", "messages", "chat", "sms"))):
            txt = re.sub(r"^(?:hey\s+preet|preet)?\s*(?:send\s+message|message|send)\s*", "", raw_input.strip(), flags=re.IGNORECASE).strip()
            if txt:
                return IntentResult("message.send", "message.send", {"text": txt, "submit": True}, target_hint, 0.92, False, None, raw_input, normalized, corrected_note, f"Send message '{txt}'.")

        if clean.startswith("press "):
            key = clean.replace("press", "", 1).strip()
            if key:
                return IntentResult("ui.key_press", "ui.key_press", {"key": key}, target_hint, 0.90, False, None, raw_input, normalized, corrected_note, f"Press '{key}'.")

        # 4.5 Goal Mode
        if clean.startswith("goal ") or "ready for development" in clean or "prepare" in clean and "environment" in clean:
            return IntentResult("goal.plan", "goal.plan", {"goal": raw_input}, target_hint, 0.93, False, None, raw_input, normalized, corrected_note, "Create Goal Mode plan.")

        # 4.6 Self-Cleanup / Overload Ignore / Diagnostics / Process Guard
        if "clean" in clean and ("storage" in clean or "cache" in clean or "preet" in clean):
            return IntentResult("system.cleanup_self", "system.cleanup_self", {}, target_hint, 0.95, False, None, raw_input, normalized, corrected_note, "Clean PREET temporary cache & rotate logs.")

        if "diagnostic" in clean or "self check" in clean or "preet health" in clean:
            return IntentResult("system.diagnostics", "system.diagnostics", {}, target_hint, 0.94, False, None, raw_input, normalized, corrected_note, "Run self-diagnostics.")

        if any(k in clean for k in ("running", "heavy load", "heavy", "unusual", "process", "scan app", "scan device")):
            if "stop" in clean or "kill" in clean or "close" in clean:
                pid_m = re.search(r"\b(\d{1,7})\b", clean)
                if pid_m:
                    return IntentResult("process.stop", "process.stop", {"pid": int(pid_m.group(1))}, target_hint, 0.91, False, None, raw_input, normalized, corrected_note, f"Request approval to stop PID {pid_m.group(1)}.")
            return IntentResult("process.scan", "process.scan", {}, target_hint, 0.94, False, None, raw_input, normalized, corrected_note, "Scan running processes & apps.")

        # 4.7 Devices & Knowledge
        if "connected devices" in clean or ("offline" in clean and "device" in clean) or "show devices" in clean:
            return IntentResult("device.list", "device.list", {"filter": "offline" if "offline" in clean else "all"}, target_hint, 0.94, False, None, raw_input, normalized, corrected_note, "List devices.")

        if "disconnect" in clean:
            return IntentResult("device.disconnect", "device.disconnect", {"device_query": clean.replace("disconnect", "").strip()}, target_hint, 0.90, False, None, raw_input, normalized, corrected_note, "Disconnect device.")

        if clean.startswith("remember ") or clean.startswith("save fact "):
            fact = re.sub(r"^(?:hey\s+preet|preet|please)?\s*(?:remember\s+(?:that\s+)?|save\s+fact\s+)", "", raw_input.strip(), flags=re.IGNORECASE).strip()
            return IntentResult("knowledge.query", "knowledge.query", {"remember_text": fact, "question": raw_input}, target_hint, 0.95, False, None, raw_input, normalized, corrected_note, "Save personal fact to local SQLite brain.")

        raw_q = raw_input.lower()
        if clean.startswith("knowledge ") or "architecture" in clean or "requirements" in clean or clean.startswith("explain ") or any(k in raw_q or k in clean for k in ("what is python", "what is ai", "what is api", "what is encryption", "what is firewall", "what is cpu", "what is ram", "what did i tell", "what did i say", "do you remember", "what is my ", "tell me about preet")):
            return IntentResult("knowledge.query", "knowledge.query", {"question": raw_input}, target_hint, 0.91, False, None, raw_input, normalized, corrected_note, "Query Knowledge Brain.")

        # 5. System Details Show/Hide (English + Hinglish)
        if any(k in clean for k in ("system details", "system information", "system info", "local ai", "free ram", "cpu usage", "gpu usage", "network speed", "upload speed", "download speed", "free storage", "my ip", "kitni ram", "kitna cpu", "system status")):
            return IntentResult("system.info", "system.info", {"question": raw_input}, target_hint, 0.96, False, None, raw_input, normalized, corrected_note, "Show live system details.")

        if any(k in clean for k in ("battery", "ram", "cpu", "gpu", "status", "storage", "disk", "network")):
            return IntentResult("device.status", "device.status", {}, target_hint, 0.94, False, None, raw_input, normalized, corrected_note, "Check device status.")

        # 6. Screen Capture / Lock / Sleep / Restart
        if "screenshot" in clean or "screen capture" in clean:
            return IntentResult("assistant.chat", "assistant.chat", {"query": raw_input, "unmatched": True}, target_hint, 0.85, False, None, raw_input, normalized, corrected_note, "Screen recording is disabled for privacy.")

        if "lock" in clean.split():
            return IntentResult("system.lock", "system.lock", {}, target_hint, 0.92, False, None, raw_input, normalized, corrected_note, "Lock screen.")

        if "sleep" in clean.split():
            return IntentResult("system.sleep", "system.sleep", {}, target_hint, 0.91, False, None, raw_input, normalized, corrected_note, "Sleep device.")

        if "restart" in clean.split() or "reboot" in clean.split():
            return IntentResult("system.restart", "system.restart", {}, target_hint, 0.91, False, None, raw_input, normalized, corrected_note, "Restart device.")

        # 7. Open URL
        url_match = re.search(r"(https?://\S+|\b[a-z0-9\-]+\.(com|org|in|io|dev|net)\b\S*)", clean)
        if url_match:
            url = url_match.group(1)
            if not url.startswith("http"):
                url = "https://" + url
            return IntentResult("browser.open_url", "browser.open_url", {"url": url}, target_hint, 0.92, False, None, raw_input, normalized, corrected_note, f"Open URL {url}.")

        # 8. File Search / Transfer
        if "transfer" in clean or "send" in clean:
            resolved = self.context.resolve_reference(clean)
            if resolved:
                return IntentResult("file.transfer", "file.transfer", {"source_path": resolved}, target_hint, 0.87, False, None, raw_input, normalized, corrected_note, f"Transfer {resolved}.")

        if "search" in clean or "find" in clean:
            q = re.sub(r"\b(search|find|for|file|files|folder|on|the|web)\b", "", clean).strip()
            if q:
                if any(w in clean for w in ("file", "pdf", "notes", "folder")):
                    return IntentResult("file.search", "file.search", {"query": q}, target_hint, 0.90, False, None, raw_input, normalized, corrected_note, f"Search approved folders for '{q}'.")
                return IntentResult("browser.search", "browser.search", {"engine": "google", "query": q}, target_hint, 0.88, False, None, raw_input, normalized, corrected_note, f"Search web for '{q}'.")

        # 9. App Open / File Open / Close / Folder Open / Context Reference
        if any(w in clean.split() for w in ("open", "launch", "start")):
            if "app store" in clean:
                return IntentResult("app.open", "app.open", {"app_name": "app store"}, target_hint, 0.94, False, None, raw_input, normalized, corrected_note, "Open App Store.")
            if "preet" in raw_input.lower() and "folder" in clean:
                return IntentResult("app.open", "app.open", {"app_name": "preet folder"}, target_hint, 0.94, False, None, raw_input, normalized, corrected_note, "Open PREET folder.")
            file_m = re.match(r"^(?:open|launch|show)\s+(?:file|document|pdf|folder)\s+(.+)$", clean)
            if file_m:
                return IntentResult("file.open", "file.open", {"query": file_m.group(1).strip()}, target_hint, 0.94, False, None, raw_input, normalized, corrected_note, f"Open file '{file_m.group(1).strip()}'.")
            target_text = re.sub(r"\b(open|launch|start|app|application|show|the)\b", "", clean).strip()
            if target_text in {"it", "that", "first", "first result", ""}:
                resolved = self.context.resolve_reference(target_text or "it")
                if resolved:
                    return IntentResult("file.open", "file.open", {"path": resolved}, target_hint, 0.88, False, None, raw_input, normalized, corrected_note, f"Open '{resolved}'.")
            if target_text and re.search(r"\.(?:pdf|txt|md|py|js|swift|docx?|xlsx?|csv|png|jpe?g|mp[34]|mov|zip)$", target_text):
                return IntentResult("file.open", "file.open", {"query": target_text}, target_hint, 0.93, False, None, raw_input, normalized, corrected_note, f"Open file '{target_text}'.")
            if target_text:
                return IntentResult("app.open", "app.open", {"app_name": target_text}, target_hint, 0.90, False, None, raw_input, normalized, corrected_note, f"Open '{target_text}'.")

        if any(w in clean.split() for w in ("close", "quit", "exit")):
            target_text = re.sub(r"\b(close|quit|exit|app|application)\b", "", clean).strip()
            if target_text:
                return IntentResult("app.close", "app.close", {"app_name": target_text}, target_hint, 0.88, False, None, raw_input, normalized, corrected_note, f"Close '{target_text}'.")

        if clean in KNOWN_APPS:
            return IntentResult("app.open", "app.open", {"app_name": clean}, target_hint, 0.85, False, None, raw_input, normalized, corrected_note, f"Open '{clean}'.")

        # 10. Smart Offline Brain: Percentage, Unit Conversions, Math Calculator, Speech Capabilities & General Chat
        pct_m = re.search(r"\b(\d+(?:\.\d+)?)\s*%\s*(?:of)\s*(\d+(?:\.\d+)?)\b", raw_input.lower())
        if pct_m:
            return IntentResult("assistant.chat", "assistant.chat", {"query": raw_input, "pct_a": float(pct_m.group(1)), "pct_b": float(pct_m.group(2))}, target_hint, 0.95, False, None, raw_input, normalized, corrected_note, "Calculate percentage offline.")

        unit_m = re.search(r"\b(?:convert\s+)?(\d+(?:\.\d+)?)\s*(km|kilometers?|miles?|mi|kg|kilograms?|lbs?|pounds?|gb|mb|c|celsius|f|fahrenheit|hours?|hrs?|minutes?|mins?)\s+(?:to|in|into)\s+(km|kilometers?|miles?|mi|m|meters?|grams?|g|kg|lbs?|pounds?|mb|gb|kb|f|fahrenheit|c|celsius|minutes?|mins?|seconds?|secs?|hours?)\b", raw_input.lower())
        if unit_m:
            return IntentResult("assistant.chat", "assistant.chat", {"query": raw_input, "unit_val": float(unit_m.group(1)), "unit_from": unit_m.group(2), "unit_to": unit_m.group(3)}, target_hint, 0.95, False, None, raw_input, normalized, corrected_note, "Convert physical units offline.")

        math_src = raw_input.lower().strip()
        math_src = re.sub(r"\b(?:times|multiplied by|into)\b", "*", math_src)
        math_src = re.sub(r"\bplus\b", "+", math_src)
        math_src = re.sub(r"\bminus\b", "-", math_src)
        math_src = re.sub(r"\bdivided by\b", "/", math_src)
        math_m = re.match(r"^(?:hey\s+preet|preet|please|can you|could you)?\s*(?:what is|calculate|compute|solve)?\s*([\d\s\.\+\-\*\/\%\(\)]+?)\s*(?:equals|\?)?$", math_src)
        if math_m and re.search(r"\d", math_m.group(1)) and re.search(r"[\+\-\*\/\%]", math_m.group(1)):
            return IntentResult("assistant.chat", "assistant.chat", {"query": raw_input, "math_expr": math_m.group(1).strip()}, target_hint, 0.93, False, None, raw_input, normalized, corrected_note, "Compute offline arithmetic expression.")
        if any(k in clean for k in ("today", "date", "what day", "joke", "motivat")):
            return IntentResult("assistant.chat", "assistant.chat", {"query": raw_input}, target_hint, 0.92, False, None, raw_input, normalized, corrected_note, "Answer date/day/conversational question directly.")

        # 11. Crisp Honest Fallback ("Sir, I can't do that.")
        return IntentResult(
            intent="assistant.chat",
            capability="assistant.chat",
            parameters={"query": raw_input, "unmatched": True},
            target_device_hint=target_hint,
            confidence=0.40,
            needs_clarification=False,
            raw_input=raw_input,
            normalized_input=normalized,
            corrected_from=corrected_note,
            explanation="Unsupported or unclear request.",
        )
