"""Owner Profile & Local Authentication Service (PBKDF2-HMAC-SHA256)."""

from __future__ import annotations

import getpass
import hashlib
import hmac
import os
import pwd
import secrets
import subprocess
from typing import Any, Dict, Optional

from db.database import Database
from services.vault_service.engine import PersistentVaultService


class AuthAndProfileService:
    """Manages owner onboarding, lock/unlock state, force halt, and cross-version vault sync."""

    def __init__(self, db: Database, vault: Optional[PersistentVaultService] = None) -> None:
        self.db = db
        self.vault = vault or PersistentVaultService()
        self._ensure_default_profile()

    @staticmethod
    def detect_system_first_name() -> str:
        """Detects the logged-in OS user's first name only (no last name)."""
        full = ""
        try:
            gecos = pwd.getpwuid(os.getuid()).pw_gecos.split(",")[0].strip()
            if gecos:
                full = gecos
        except Exception:
            pass
        if not full:
            try:
                out = subprocess.check_output(["id", "-F"], text=True, stderr=subprocess.DEVNULL, timeout=2).strip()
                if out:
                    full = out
            except Exception:
                pass
        if not full:
            try:
                full = getpass.getuser() or ""
            except Exception:
                full = ""
        first = (full.split()[0] if full.split() else "").strip()
        if not first or first.lower() in {"root", "nobody", "daemon", "owner", "user", "guest", "admin", "default", "unknown"}:
            return "Himanshu"
        return first[:1].upper() + first[1:]

    def _ensure_default_profile(self) -> None:
        detected = self.detect_system_first_name()
        with self.db.connect() as conn:
            row = conn.execute("SELECT id, display_name, onboarded FROM owner_profile WHERE id = 1;").fetchone()
            if not row:
                # Auto-restore from cross-version persistent vault if app was reinstalled
                saved = self.vault.load()
                if saved.get("onboarded"):
                    saved_name = str(saved.get("display_name", "")).strip()
                    first_only = (saved_name.split()[0] if saved_name and saved_name.lower() != "owner" else detected)
                    conn.execute(
                        """
                        INSERT INTO owner_profile (
                            id, display_name, language, response_style, resource_profile,
                            active_core_host, onboarded
                        ) VALUES (1, ?, 'english', ?, ?, ?, 1);
                        """,
                        (
                            first_only,
                            str(saved.get("response_style", "concise")),
                            str(saved.get("resource_profile", "balanced")),
                            str(saved.get("active_core_host", "macos-primary")),
                        ),
                    )
                else:
                    conn.execute(
                        "INSERT INTO owner_profile (id, display_name, language, response_style, resource_profile) VALUES (1, ?, 'english', 'concise', 'balanced');",
                        (detected,),
                    )
                conn.commit()
            elif str(row["display_name"] or "").strip().lower() in {"", "owner", "user", "guest", "default"}:
                conn.execute("UPDATE owner_profile SET display_name = ? WHERE id = 1;", (detected,))
                conn.commit()

    def get_profile(self) -> Dict[str, Any]:
        with self.db.connect() as conn:
            row = conn.execute(
                """
                SELECT display_name, language, response_style, resource_profile,
                       is_locked, active_core_host, auto_execute_low_risk,
                       operating_mode, startup_enabled, lock_screen_behavior,
                       onboarded, force_halted, voice_enrolled, standby_timeout_sec,
                       (pin_hash IS NOT NULL) AS has_pin, created_at, updated_at
                FROM owner_profile WHERE id = 1;
                """
            ).fetchone()
        if not row:
            return {"display_name": "Himanshu", "nickname": "Sir"}
        d = dict(row)
        raw_dn = str(d.get("display_name") or "").strip()
        if not raw_dn or raw_dn.lower() in {"owner", "user", "guest", "default"}:
            d["display_name"] = "Himanshu"
        d["onboarded"] = bool(d.get("onboarded", 0))
        d["is_locked"] = bool(d.get("is_locked", 0))
        d["has_pin"] = bool(d.get("has_pin", 0))
        d["force_halted"] = bool(d.get("force_halted", 0))
        d["voice_enrolled"] = bool(d.get("voice_enrolled", 0))
        with self.db.connect() as conn:
            pref = conn.execute("SELECT value FROM preferences WHERE key = 'owner_nickname';").fetchone()
            nk = str(pref["value"]).strip() if pref and pref["value"] else "Sir"
            d["nickname"] = nk if nk and nk.lower() not in {"guest", "none"} else "Sir"
        return d

    def force_halt(self) -> Dict[str, Any]:
        with self.db.connect() as conn:
            conn.execute("UPDATE owner_profile SET force_halted = 1, updated_at = datetime('now') WHERE id = 1;")
            conn.commit()
        return self.get_profile()

    def resume_from_halt(self, pin: Optional[str] = None) -> bool:
        with self.db.connect() as conn:
            row = conn.execute("SELECT pin_hash FROM owner_profile WHERE id = 1;").fetchone()
        if row and row["pin_hash"]:
            if not pin or not self.verify_pin(pin):
                return False
        with self.db.connect() as conn:
            conn.execute("UPDATE owner_profile SET force_halted = 0, updated_at = datetime('now') WHERE id = 1;")
            conn.commit()
        return True

    def complete_onboarding(
        self,
        display_name: str,
        language: str = "hinglish",
        response_style: str = "concise",
        resource_profile: str = "balanced",
        pin: Optional[str] = None,
    ) -> Dict[str, Any]:
        clean_name = display_name.strip() or "Owner"
        with self.db.connect() as conn:
            conn.execute(
                """
                UPDATE owner_profile
                SET display_name = ?,
                    language = ?,
                    response_style = ?,
                    resource_profile = ?,
                    onboarded = 1,
                    updated_at = datetime('now')
                WHERE id = 1;
                """,
                (clean_name, language, response_style, resource_profile),
            )
            conn.commit()
        if pin and pin.strip():
            self.set_pin(pin.strip())
        prof = self.get_profile()
        self.vault.save_snapshot(
            {
                "onboarded": True,
                "display_name": prof.get("display_name"),
                "language": "english",
                "response_style": prof.get("response_style"),
                "resource_profile": prof.get("resource_profile"),
                "active_core_host": prof.get("active_core_host"),
            }
        )
        return prof

    def update_profile(
        self,
        display_name: Optional[str] = None,
        nickname: Optional[str] = None,
        language: Optional[str] = None,
        response_style: Optional[str] = None,
        resource_profile: Optional[str] = None,
        auto_execute_low_risk: Optional[bool] = None,
        active_core_host: Optional[str] = None,
    ) -> Dict[str, Any]:
        current = self.get_profile()
        if current.get("is_locked"):
            raise PermissionError("PREET is locked. Unlock as owner first.")
        with self.db.connect() as conn:
            conn.execute(
                """
                UPDATE owner_profile
                SET display_name = COALESCE(?, display_name),
                    language = COALESCE(?, language),
                    response_style = COALESCE(?, response_style),
                    resource_profile = COALESCE(?, resource_profile),
                    auto_execute_low_risk = COALESCE(?, auto_execute_low_risk),
                    active_core_host = COALESCE(?, active_core_host),
                    updated_at = datetime('now')
                WHERE id = 1;
                """,
                (
                    display_name,
                    language,
                    response_style,
                    resource_profile,
                    None if auto_execute_low_risk is None else int(auto_execute_low_risk),
                    active_core_host,
                ),
            )
            if nickname is not None:
                clean_nick = str(nickname).strip() or "Sir"
                conn.execute(
                    "INSERT INTO preferences (key, value, updated_at) VALUES ('owner_nickname', ?, datetime('now')) ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=datetime('now');",
                    (clean_nick,),
                )
            conn.commit()
        return self.get_profile()

    @staticmethod
    def _hash_pin(pin: str, salt_hex: str) -> str:
        dk = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), bytes.fromhex(salt_hex), 120_000)
        return dk.hex()

    def set_pin(self, pin: str) -> None:
        if len(pin.strip()) < 4:
            raise ValueError("PIN/passphrase must be at least 4 characters.")
        salt = secrets.token_hex(16)
        digest = self._hash_pin(pin, salt)
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE owner_profile SET pin_hash = ?, pin_salt = ?, updated_at = datetime('now') WHERE id = 1;",
                (digest, salt),
            )
            conn.commit()

    def verify_pin(self, pin: str) -> bool:
        with self.db.connect() as conn:
            row = conn.execute("SELECT pin_hash, pin_salt FROM owner_profile WHERE id = 1;").fetchone()
        if not row or not row["pin_hash"] or not row["pin_salt"]:
            return False
        candidate = self._hash_pin(pin, row["pin_salt"])
        return hmac.compare_digest(candidate, row["pin_hash"])

    def lock(self) -> Dict[str, Any]:
        with self.db.connect() as conn:
            conn.execute("UPDATE owner_profile SET is_locked = 1, updated_at = datetime('now') WHERE id = 1;")
            conn.commit()
        return self.get_profile()

    def unlock(self, pin: Optional[str] = None) -> bool:
        with self.db.connect() as conn:
            row = conn.execute("SELECT pin_hash FROM owner_profile WHERE id = 1;").fetchone()
        if row and row["pin_hash"]:
            if not pin or not self.verify_pin(pin):
                return False
        with self.db.connect() as conn:
            conn.execute("UPDATE owner_profile SET is_locked = 0, updated_at = datetime('now') WHERE id = 1;")
            conn.commit()
        return True
