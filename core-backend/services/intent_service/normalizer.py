"""Hindi, English, and Hinglish command normalizer and learned background self-corrector for PREET."""

from __future__ import annotations

from dataclasses import dataclass
import difflib
import re
from typing import List, Optional, Tuple

from db.database import Database

DESKTOP_ALIASES = {"preet", "preetx", "pc", "laptop", "mac", "macbook", "desktop", "computer", "windows"}
MOBILE_ALIASES = {"sonam", "phone", "mobile", "android"}

FILLER_WORDS = {
    "hey", "ok", "okay", "please", "pls", "plz", "kindly", "can", "you",
    "bhai", "yaar", "jara", "zara", "meri", "mere", "mera", "karo", "do", "de", "kar", "ke", "ko", "ki", "ka", "se", "par",
}


@dataclass
class NormalizedCommand:
    raw: str
    cleaned: str
    wake_speaker: Optional[str] = None      # "preet" | "sonam" | None
    explicit_target: Optional[str] = None   # "preet" | "sonam" | None


def extract_routing_metadata(raw_input: str) -> NormalizedCommand:
    text = raw_input.strip()
    lower = text.lower()

    wake_speaker = None
    wake_match = re.match(r"^(?:hey|ok|okay)?\s*(preet|sonam)[\s,.:;-]+(.*)$", lower)
    if wake_match:
        wake_speaker = wake_match.group(1)
        lower = wake_match.group(2).strip()

    explicit_target = None
    # Pattern 1: "... on/in/for/to preet|sonam|..." -> strip full preposition+target phrase
    prep_pat = r"\b(?:on|in|for|to)\s+(preet|preetx|pc|laptop|mac|macbook|desktop|computer|windows|sonam|phone|mobile|android)\b"
    m1 = re.search(prep_pat, lower)
    if m1:
        token = m1.group(1)
        explicit_target = "preet" if token in DESKTOP_ALIASES else "sonam"
        lower = (lower[:m1.start()] + " " + lower[m1.end():]).strip()
    else:
        # Pattern 2: "<verb> preet|sonam|..." -> preserve verb, strip only target noun
        verb_pat = r"\b(?:lock|unlock|pause|play|resume|mute|unmute|ring|find|wake|sleep|shutdown|restart)\s+(preet|preetx|pc|laptop|mac|macbook|desktop|computer|windows|sonam|phone|mobile|android)\b"
        m2 = re.search(verb_pat, lower)
        if m2:
            token = m2.group(1)
            explicit_target = "preet" if token in DESKTOP_ALIASES else "sonam"
            lower = (lower[:m2.start(1)] + " " + lower[m2.end(1):]).strip()

    lower = re.sub(r"\s+", " ", lower).strip()
    return NormalizedCommand(raw=raw_input, cleaned=lower, wake_speaker=wake_speaker, explicit_target=explicit_target)

HINGLISH_ALIASES = {
    "kholo": "open",
    "khol": "open",
    "kholna": "open",
    "chalao": "open",
    "chalu": "open",
    "band": "close",
    "roko": "stop",
    "ruk": "stop",
    "ruko": "stop",
    "batao": "show",
    "dikhao": "show",
    "dikhana": "show",
    "bhejo": "transfer",
    "bhej": "transfer",
    "dhundo": "search",
    "khojo": "search",
    "badhao": "up",
    "zyada": "up",
    "jyada": "up",
    "kam": "down",
    "ghatao": "down",
    "aawaz": "volume",
    "awaz": "volume",
    "sound": "volume",
    "gaana": "song",
    "gana": "song",
    "bajao": "play",
    "agla": "next",
    "pichla": "previous",
    "aage": "forward",
    "piche": "backward",
    "peeche": "backward",
    "samay": "time",
    "waqt": "time",
    "tarikh": "date",
    "tareekh": "date",
    "yaad": "remind",
    "dost": "friend",
    "namaste": "namaste",
    "namaskar": "namaste",
    "shukriya": "thanks",
    "dhanyavaad": "thanks",
    "plsy": "play",
    "ply": "play",
    "paus": "pause",
    "forwrd": "forward",
    "forword": "forward",
    "bakward": "backward",
    "backword": "backward",
    "volum": "volume",
    "vol": "volume",
    "crome": "chrome",
    "chrom": "chrome",
    "yt": "youtube",
    "scrol": "scroll",
    "tourch": "torch",
    "flash": "flashlight",
    "pictur": "photo",
    "pictures": "photo",
    "photos": "photo",
    "pic": "photo",
    "pics": "photo",
    "selfie": "photo",
    "clik": "click",
    "shlide": "slide",
    "slaid": "slide",
    "swpie": "swipe",
    "svipe": "swipe",
    "previos": "previous",
    "prev": "previous",
    "bar": "times",
    "baar": "times",
    "ctrl": "control",
    "likho": "type",
    "likh": "type",
    "bhejo": "send",
    "msg": "message",
    "roshni": "brightness",
    "chamk": "brightness",
    "wifi": "wifi",
    "wi-fi": "wifi",
    "bluetooth": "bluetooth",
    "blue": "bluetooth",
    "hot": "hotspot",
    "notif": "notifications",
    "aur": "more",
    "niche": "down",
    "neeche": "down",
    "upar": "up",
    "oopar": "up",
    "tez": "up",
    "dheere": "down",
    "subah": "morning",
    "dopahar": "afternoon",
    "shaam": "evening",
    "raat": "night",
    "alram": "alarm",
    "alaram": "alarm",
    "rmind": "remind",
    "remnd": "remind",
    "rminder": "reminder",
    "tuzday": "tuesday",
    "tusday": "tuesday",
    "wendsday": "wednesday",
    "wednsday": "wednesday",
    "thrusday": "thursday",
    "thrsday": "thursday",
    "fryday": "friday",
    "saterday": "saturday",
    "complt": "complete",
    "compelte": "complete",
    "finesh": "finish",
    "wrk": "work",
    "wakup": "wake",
    "calculater": "calculator",
    "shedule": "schedule",
    "summariz": "summarize",
    "defne": "define",
    "convrt": "convert",
    "pct": "percent",
    "kaam": "work",
    "baki": "pending",
    "baaki": "pending",
    "poora": "complete",
    "pura": "complete",
}

DEVANAGARI_REWRITES = [
    ("नमस्ते", "namaste"),
    ("नमस्कार", "namaste"),
    ("समय", "time"),
    ("बैटरी", "battery"),
    ("खोलो", "open"),
    ("बंद करो", "close"),
    ("रोको", "stop"),
    ("चलाओ", "play"),
    ("आवाज बढ़ाओ", "volume up"),
    ("आवाज कम करो", "volume down"),
    ("सिस्टम", "system"),
    ("जानकारी", "details"),
    ("स्क्रीनशॉट", "screenshot"),
    ("खोजो", "search"),
    ("भेजो", "transfer"),
    ("फोटो", "photo"),
    ("कैमरा", "camera"),
    ("कैसे हो", "how are you"),
    ("कौन हो", "who are you"),
    ("प्रीत", "preet"),
]

FUZZY_VOCAB = sorted(
    {
        "play",
        "pause",
        "next",
        "previous",
        "forward",
        "backward",
        "volume",
        "mute",
        "unmute",
        "open",
        "close",
        "switch",
        "scroll",
        "brightness",
        "bluetooth",
        "wifi",
        "hotspot",
        "notifications",
        "message",
        "suspicious",
        "browser",
        "refresh",
        "search",
        "transfer",
        "screenshot",
        "slide",
        "swipe",
        "left",
        "right",
        "times",
        "battery",
        "status",
        "lock",
        "sleep",
        "restart",
        "cancel",
        "stop",
        "chrome",
        "safari",
        "notes",
        "finder",
        "terminal",
        "youtube",
        "google",
        "camera",
        "photo",
        "torch",
        "flashlight",
        "remind",
        "reminder",
        "alarm",
        "daily",
        "complete",
        "completed",
        "pending",
        "overdue",
        "monday",
        "tuesday",
        "wednesday",
        "thursday",
        "friday",
        "saturday",
        "sunday",
        "convert",
        "calculate",
        "call",
        "busy",
        "free",
        "copy",
        "paste",
        "click",
        "details",
        "system",
        "ignore",
        "clean",
        "force",
        "halt",
        "number",
        "numbers",
        "work",
        "task",
        "tasks",
    }
)


class CommandNormalizer:
    """Normalizes English voice/text commands and applies learned + fuzzy corrections."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def record_correction(self, raw_phrase: str, canonical_phrase: str, capability: Optional[str] = None) -> None:
        clean_raw = raw_phrase.strip().lower()
        clean_canon = canonical_phrase.strip().lower()
        if not clean_raw or not clean_canon or clean_raw == clean_canon:
            return
        with self.db.connect() as conn:
            conn.execute(
                """
                INSERT INTO intent_corrections (phrase, canonical_phrase, capability, hit_count, updated_at)
                VALUES (?, ?, ?, 1, datetime('now'))
                ON CONFLICT(phrase) DO UPDATE SET
                    canonical_phrase = excluded.canonical_phrase,
                    capability = COALESCE(excluded.capability, intent_corrections.capability),
                    hit_count = intent_corrections.hit_count + 1,
                    updated_at = datetime('now');
                """,
                (clean_raw, clean_canon, capability),
            )
            conn.commit()

    def lookup_learned_correction(self, phrase: str) -> Optional[Tuple[str, Optional[str]]]:
        clean = phrase.strip().lower()
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT canonical_phrase, capability FROM intent_corrections WHERE phrase = ?;",
                (clean,),
            ).fetchone()
        if row:
            return str(row["canonical_phrase"]), row["capability"]
        return None

    def normalize(self, raw_text: str) -> Tuple[str, Optional[str], str]:
        original = raw_text.strip()
        if not original:
            return "", None, ""

        learned = self.lookup_learned_correction(original)
        if learned:
            canon, _ = learned
            return canon, original, canon

        text = original.lower()
        for dev, rom in DEVANAGARI_REWRITES:
            if dev in text:
                text = text.replace(dev, f" {rom} ")
        raw_tokens = re.findall(r"[a-z0-9_.\-/:+]+", text)

        corrected_notes: List[str] = []
        out_tokens: List[str] = []

        for tok in raw_tokens:
            if tok in FILLER_WORDS:
                continue
            if tok in HINGLISH_ALIASES:
                mapped = HINGLISH_ALIASES[tok]
                if mapped != tok:
                    corrected_notes.append(f"{tok}->{mapped}")
                out_tokens.append(mapped)
                continue
            if tok.isalpha() and len(tok) >= 4 and tok not in FUZZY_VOCAB:
                matches = difflib.get_close_matches(tok, FUZZY_VOCAB, n=1, cutoff=0.82)
                if matches and matches[0] != tok:
                    corrected_notes.append(f"{tok}->{matches[0]}")
                    out_tokens.append(matches[0])
                    continue
            out_tokens.append(tok)

        normalized = " ".join(out_tokens).strip()
        note = ", ".join(corrected_notes) if corrected_notes else None
        return normalized, note, normalized
