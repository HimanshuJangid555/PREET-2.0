"""Device Registry, Custom Naming, QR/One-Time Pairing & Revocation Service."""

from __future__ import annotations

import datetime as dt
import json
import secrets
from typing import Any, Dict, List, Optional

from db.database import Database


class DeviceService:
    """Manages paired devices, custom names, lock-state reporting, and revocation."""

    MAX_PAIRED_REMOTE_DEVICES = 2

    def __init__(self, db: Database) -> None:
        self.db = db

    def _enforce_pair_limit(self, conn: Any, incoming_device_id: str) -> None:
        rows = conn.execute(
            "SELECT device_id FROM devices WHERE role != 'core+agent' AND trust_state IN ('active', 'pairing_requested');"
        ).fetchall()
        existing_ids = {str(r["device_id"]) for r in rows}
        if incoming_device_id not in existing_ids and len(existing_ids) >= self.MAX_PAIRED_REMOTE_DEVICES:
            raise ValueError("Device limit reached. Remove an existing device first.")

    def register_local_host_device(
        self,
        device_id: str,
        label: str,
        platform: str,
        capabilities: List[str],
        permissions: Dict[str, str],
        storage_free_gb: Optional[float] = None,
        node_role: str = "preet",
    ) -> None:
        with self.db.connect() as conn:
            # Preserve existing owner-chosen custom label if device already registered
            existing = conn.execute("SELECT label FROM devices WHERE device_id = ?;", (device_id,)).fetchone()
            chosen_label = str(existing["label"]) if existing and existing["label"] else label
            now_iso = dt.datetime.now(dt.timezone.utc).isoformat()
            conn.execute(
                """
                INSERT INTO devices (device_id, label, platform, role, node_role, trust_state, is_online, capabilities_json, permissions_json, storage_free_gb, lock_state, last_seen, last_heartbeat_at)
                VALUES (?, ?, ?, 'core+agent', ?, 'active', 1, ?, ?, ?, 'unlocked', datetime('now'), ?)
                ON CONFLICT(device_id) DO UPDATE SET
                    label = ?,
                    platform = excluded.platform,
                    node_role = excluded.node_role,
                    capabilities_json = excluded.capabilities_json,
                    permissions_json = excluded.permissions_json,
                    storage_free_gb = COALESCE(excluded.storage_free_gb, devices.storage_free_gb),
                    is_online = 1,
                    last_seen = datetime('now'),
                    last_heartbeat_at = excluded.last_heartbeat_at;
                """,
                (device_id, chosen_label, platform, node_role, json.dumps(capabilities), json.dumps(permissions), storage_free_gb, now_iso, chosen_label),
            )
            conn.commit()

    def upsert_heartbeat(
        self,
        node_id: str,
        label: str = "SONAM",
        node_role: str = "sonam",
        platform: str = "android",
        battery_pct: int = -1,
        is_charging: bool = False,
        storage_free_gb: Optional[float] = None,
        rssi_ema: float = -100.0,
        endpoint_url: Optional[str] = None,
        capabilities: Optional[List[str]] = None,
    ) -> tuple[Dict[str, Any], bool]:
        """Updates paired/local node telemetry; returns (device_dict, transitioned_offline_to_online)."""
        now_iso = dt.datetime.now(dt.timezone.utc).isoformat()
        with self.db.connect() as conn:
            row = conn.execute("SELECT trust_state, is_online, last_heartbeat_at FROM devices WHERE device_id = ?;", (node_id,)).fetchone()
            if row and row["trust_state"] == "revoked":
                raise PermissionError("Revoked device cannot send heartbeats without re-pairing.")
            was_offline = False
            if not row:
                self._enforce_pair_limit(conn, node_id)
                was_offline = True
                conn.execute(
                    """
                    INSERT INTO devices (
                        device_id, label, platform, role, node_role, trust_state, is_online,
                        endpoint_url, capabilities_json, battery_pct, is_charging, storage_free_gb,
                        rssi_ema, last_seen, last_heartbeat_at
                    ) VALUES (?, ?, ?, 'agent', ?, 'active', 1, ?, ?, ?, ?, ?, ?, datetime('now'), ?);
                    """,
                    (
                        node_id,
                        label,
                        platform,
                        node_role,
                        endpoint_url,
                        json.dumps(capabilities or []),
                        int(battery_pct),
                        int(bool(is_charging)),
                        storage_free_gb,
                        float(rssi_ema),
                        now_iso,
                    ),
                )
            else:
                was_offline = not bool(row["is_online"])
                if not was_offline and row["last_heartbeat_at"]:
                    try:
                        prev_ts = dt.datetime.fromisoformat(str(row["last_heartbeat_at"]))
                        if (dt.datetime.now(dt.timezone.utc) - prev_ts).total_seconds() > 15:
                            was_offline = True
                    except Exception:
                        pass
                conn.execute(
                    """
                    UPDATE devices
                    SET label = COALESCE(NULLIF(?, ''), label),
                        platform = COALESCE(NULLIF(?, ''), platform),
                        node_role = COALESCE(NULLIF(?, ''), node_role),
                        is_online = 1,
                        endpoint_url = COALESCE(NULLIF(?, ''), endpoint_url),
                        capabilities_json = COALESCE(?, capabilities_json),
                        battery_pct = ?,
                        is_charging = ?,
                        storage_free_gb = COALESCE(?, storage_free_gb),
                        rssi_ema = ?,
                        last_seen = datetime('now'),
                        last_heartbeat_at = ?
                    WHERE device_id = ?;
                    """,
                    (
                        label,
                        platform,
                        node_role,
                        endpoint_url or "",
                        json.dumps(capabilities) if capabilities is not None else None,
                        int(battery_pct),
                        int(bool(is_charging)),
                        storage_free_gb,
                        float(rssi_ema),
                        now_iso,
                        node_id,
                    ),
                )
            conn.commit()
        return self.get_device(node_id) or {}, was_offline

    def get_online_peer(self, role: str, max_stale_sec: int = 12) -> Optional[Dict[str, Any]]:
        """Returns an active, recently-seen peer matching role ('preet' or 'sonam'), or None if offline."""
        now = dt.datetime.now(dt.timezone.utc)
        for d in self.list_devices():
            if d.get("trust_state") != "active" or not d.get("is_online"):
                continue
            d_role = (d.get("node_role") or ("sonam" if d.get("platform") in {"android", "ios"} else "preet")).lower()
            if d_role != role.lower():
                continue
            hb = d.get("last_heartbeat_at")
            if hb:
                try:
                    ts = dt.datetime.fromisoformat(str(hb))
                    if ts.tzinfo is None:
                        ts = ts.replace(tzinfo=dt.timezone.utc)
                    if (now - ts).total_seconds() <= max_stale_sec:
                        return d
                except Exception:
                    pass
            elif d.get("endpoint_url"):
                return d
        return None

    def export_paired_nodes(self) -> List[Dict[str, Any]]:
        return [
            {
                "device_id": d["device_id"],
                "label": d["label"],
                "platform": d["platform"],
                "node_role": d.get("node_role", "sonam"),
                "endpoint_url": d.get("endpoint_url"),
                "public_key_fingerprint": d.get("public_key_fingerprint"),
                "capabilities": d.get("capabilities", []),
            }
            for d in self.list_devices()
            if d.get("trust_state") == "active" and d.get("role") != "core+agent"
        ]

    def restore_paired_nodes(self, nodes: List[Dict[str, Any]]) -> None:
        if not nodes:
            return
        with self.db.connect() as conn:
            for n in nodes:
                dev_id = str(n.get("device_id", "")).strip()
                if not dev_id:
                    continue
                exists = conn.execute("SELECT 1 FROM devices WHERE device_id = ?;", (dev_id,)).fetchone()
                if not exists:
                    conn.execute(
                        """
                        INSERT INTO devices (
                            device_id, label, platform, role, node_role, trust_state, is_online,
                            endpoint_url, public_key_fingerprint, capabilities_json
                        ) VALUES (?, ?, ?, 'agent', ?, 'active', 0, ?, ?, ?);
                        """,
                        (
                            dev_id,
                            str(n.get("label", "SONAM")),
                            str(n.get("platform", "android")),
                            str(n.get("node_role", "sonam")),
                            n.get("endpoint_url"),
                            n.get("public_key_fingerprint"),
                            json.dumps(n.get("capabilities") or []),
                        ),
                    )
            conn.commit()

    def rename_device(self, device_id: str, new_label: str) -> Dict[str, Any]:
        clean = new_label.strip()
        if not clean:
            raise ValueError("Custom device name cannot be empty.")
        with self.db.connect() as conn:
            cur = conn.execute("UPDATE devices SET label = ? WHERE device_id = ?;", (clean, device_id))
            conn.commit()
            if cur.rowcount == 0:
                raise ValueError(f"Device '{device_id}' not found.")
        return self.get_device(device_id) or {}

    def disconnect_device(self, device_id: str) -> Dict[str, Any]:
        with self.db.connect() as conn:
            cur = conn.execute("UPDATE devices SET is_online = 0 WHERE device_id = ?;", (device_id,))
            conn.commit()
            if cur.rowcount == 0:
                raise ValueError(f"Device '{device_id}' not found.")
        return self.get_device(device_id) or {}

    def discover_device(self, device_id: str, label: str, platform: str, endpoint_url: Optional[str] = None) -> Dict[str, Any]:
        with self.db.connect() as conn:
            existing = conn.execute("SELECT trust_state FROM devices WHERE device_id = ?;", (device_id,)).fetchone()
            if existing and existing["trust_state"] == "revoked":
                raise PermissionError("Revoked device cannot re-register without fresh owner pairing.")
            if not existing:
                conn.execute(
                    """
                    INSERT INTO devices (device_id, label, platform, role, trust_state, is_online, endpoint_url, last_seen)
                    VALUES (?, ?, ?, 'agent', 'discovered', 1, ?, datetime('now'));
                    """,
                    (device_id, label, platform, endpoint_url),
                )
            else:
                conn.execute(
                    "UPDATE devices SET label = ?, endpoint_url = ?, is_online = 1, last_seen = datetime('now') WHERE device_id = ?;",
                    (label, endpoint_url, device_id),
                )
            conn.commit()
        return self.get_device(device_id) or {}

    def generate_pairing_code(
        self,
        device_id: str,
        ttl_seconds: int = 120,
        label: str = "SONAM",
        platform: str = "android",
        node_role: str = "sonam",
        bt_name: str = "",
    ) -> str:
        with self.db.connect() as conn:
            prev_row = conn.execute(
                "SELECT code FROM pairing_codes WHERE device_id = ? ORDER BY created_at DESC LIMIT 1;",
                (device_id,),
            ).fetchone()
            prev_code = str(prev_row["code"]) if prev_row else ""
            code = f"{secrets.randbelow(900000) + 100000}"
            while code == prev_code:
                code = f"{secrets.randbelow(900000) + 100000}"
            expires_at = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=ttl_seconds)).isoformat()
            # Ensure device record exists so pairing/verify always succeeds cleanly
            existing = conn.execute("SELECT trust_state FROM devices WHERE device_id = ?;", (device_id,)).fetchone()
            if not existing:
                self._enforce_pair_limit(conn, device_id)
                conn.execute(
                    """
                    INSERT INTO devices (device_id, label, platform, role, node_role, trust_state, is_online, bt_name, last_seen)
                    VALUES (?, ?, ?, 'agent', ?, 'pairing_requested', 0, ?, datetime('now'));
                    """,
                    (device_id, label, platform, node_role, bt_name),
                )
            elif existing["trust_state"] != "revoked":
                conn.execute(
                    "UPDATE devices SET trust_state = 'pairing_requested', bt_name = COALESCE(NULLIF(?, ''), bt_name) WHERE device_id = ?;",
                    (bt_name, device_id),
                )
            conn.execute("UPDATE pairing_codes SET used = 1 WHERE device_id = ? AND used = 0;", (device_id,))
            conn.execute(
                "INSERT OR REPLACE INTO pairing_codes (code, device_id, expires_at, used) VALUES (?, ?, ?, 0);",
                (code, device_id, expires_at),
            )
            conn.commit()
        return code

    def verify_and_pair_by_code(
        self,
        code: str,
        device_id: Optional[str] = None,
        label: Optional[str] = None,
        platform: str = "android",
        node_role: str = "sonam",
        bt_name: str = "",
        endpoint_url: Optional[str] = None,
        public_key_fingerprint: str = "bt-lan-verified",
        capabilities: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """Verifies a single-use random pairing code (and optional Bluetooth name) and activates the device."""
        clean_code = code.strip()
        with self.db.connect() as conn:
            if device_id:
                row = conn.execute("SELECT * FROM pairing_codes WHERE code = ? AND device_id = ?;", (clean_code, device_id)).fetchone()
                if not row:
                    row = conn.execute("SELECT * FROM pairing_codes WHERE code = ? ORDER BY created_at DESC LIMIT 1;", (clean_code,)).fetchone()
            else:
                row = conn.execute("SELECT * FROM pairing_codes WHERE code = ? ORDER BY created_at DESC LIMIT 1;", (clean_code,)).fetchone()
            if not row:
                raise ValueError("Invalid pairing code.")
            if row["used"]:
                raise ValueError("Pairing code already used. Generate a fresh code.")
            if dt.datetime.now(dt.timezone.utc) > dt.datetime.fromisoformat(row["expires_at"]):
                raise ValueError("Pairing code expired. Generate a fresh code.")

            target_id = str(device_id or row["device_id"])
            old_id = str(row["device_id"])
            conn.execute("UPDATE pairing_codes SET used = 1 WHERE code = ?;", (clean_code,))
            now_iso = dt.datetime.now(dt.timezone.utc).isoformat()
            existing = conn.execute("SELECT 1 FROM devices WHERE device_id = ?;", (target_id,)).fetchone()
            if not existing:
                self._enforce_pair_limit(conn, target_id)
                conn.execute(
                    """
                    INSERT INTO devices (
                        device_id, label, platform, role, node_role, trust_state, is_online,
                        endpoint_url, public_key_fingerprint, capabilities_json, bt_name, last_seen, last_heartbeat_at
                    ) VALUES (?, ?, ?, 'agent', ?, 'active', 1, ?, ?, ?, ?, datetime('now'), ?);
                    """,
                    (
                        target_id,
                        label or "SONAM",
                        platform,
                        node_role,
                        endpoint_url,
                        public_key_fingerprint,
                        json.dumps(capabilities or []),
                        bt_name,
                        now_iso,
                    ),
                )
            else:
                conn.execute(
                    """
                    UPDATE devices
                    SET trust_state = 'active',
                        label = COALESCE(NULLIF(?, ''), label),
                        platform = COALESCE(NULLIF(?, ''), platform),
                        node_role = COALESCE(NULLIF(?, ''), node_role),
                        endpoint_url = COALESCE(NULLIF(?, ''), endpoint_url),
                        public_key_fingerprint = ?,
                        capabilities_json = COALESCE(?, capabilities_json),
                        bt_name = CASE
                            WHEN bt_name IS NOT NULL AND TRIM(bt_name) != '' THEN bt_name
                            ELSE COALESCE(NULLIF(?, ''), bt_name)
                        END,
                        is_online = 1,
                        last_seen = datetime('now'),
                        last_heartbeat_at = ?
                    WHERE device_id = ?;
                    """,
                    (
                        label or "",
                        platform,
                        node_role,
                        endpoint_url or "",
                        public_key_fingerprint,
                        json.dumps(capabilities) if capabilities is not None else None,
                        bt_name,
                        now_iso,
                        target_id,
                    ),
                )
            if old_id != target_id:
                conn.execute("DELETE FROM devices WHERE device_id = ? AND trust_state = 'pairing_requested';", (old_id,))
            conn.commit()
        return self.get_device(target_id) or {}

    def mark_stale_peers_offline(self, max_stale_sec: int = 15) -> List[Dict[str, Any]]:
        """Marks paired remote devices offline when heartbeat goes stale; returns newly-disconnected peers."""
        now = dt.datetime.now(dt.timezone.utc)
        lost: List[Dict[str, Any]] = []
        for d in self.list_devices():
            if d.get("role") == "core+agent" or d.get("trust_state") != "active" or not d.get("is_online"):
                continue
            hb = d.get("last_heartbeat_at")
            if not hb:
                continue
            try:
                ts = dt.datetime.fromisoformat(str(hb))
                if ts.tzinfo is None:
                    ts = ts.replace(tzinfo=dt.timezone.utc)
                if (now - ts).total_seconds() > max_stale_sec:
                    with self.db.connect() as conn:
                        conn.execute("UPDATE devices SET is_online = 0 WHERE device_id = ?;", (d["device_id"],))
                        conn.commit()
                    d["is_online"] = False
                    lost.append(d)
            except Exception:
                pass
        return lost

    def approve_pairing(
        self,
        code: str,
        device_id: str,
        public_key_fingerprint: str,
        capabilities: Optional[List[str]] = None,
        custom_label: Optional[str] = None,
    ) -> Dict[str, Any]:
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM pairing_codes WHERE code = ? AND device_id = ?;", (code, device_id)).fetchone()
            if not row:
                raise ValueError("Invalid pairing code or device ID.")
            if row["used"]:
                raise ValueError("Pairing code already used.")
            if dt.datetime.now(dt.timezone.utc) > dt.datetime.fromisoformat(row["expires_at"]):
                raise ValueError("Pairing code expired.")

            conn.execute("UPDATE pairing_codes SET used = 1 WHERE code = ?;", (code,))
            conn.execute(
                """
                UPDATE devices
                SET trust_state = 'active',
                    label = COALESCE(?, label),
                    public_key_fingerprint = ?,
                    capabilities_json = COALESCE(?, capabilities_json),
                    is_online = 1,
                    last_seen = datetime('now')
                WHERE device_id = ?;
                """,
                (custom_label, public_key_fingerprint, json.dumps(capabilities) if capabilities is not None else None, device_id),
            )
            conn.commit()
        return self.get_device(device_id) or {}

    def pair_bluetooth_auto(
        self,
        bt_name: str,
        label: Optional[str] = None,
        platform: str = "android",
        node_role: str = "sonam",
        connected: bool = True,
        device_id: Optional[str] = None,
        endpoint_url: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Pairs and verifies a device directly over Bluetooth without static code prompts."""
        clean_bt = bt_name.strip()
        if not clean_bt:
            raise ValueError("Bluetooth device name is required.")
        slug = "".join(ch if ch.isalnum() else "-" for ch in clean_bt.lower()).strip("-") or "bt-device"
        target_id = (device_id or "").strip() or (f"sonam-bt-{slug[:24]}" if node_role == "sonam" else f"bt-{slug[:24]}")
        disp_label = (label or "").strip() or ("SONAM" if node_role == "sonam" else clean_bt)
        now_iso = dt.datetime.now(dt.timezone.utc).isoformat()
        with self.db.connect() as conn:
            # Reuse existing paired node matched by bt_name if present
            by_bt = conn.execute(
                "SELECT device_id FROM devices WHERE LOWER(bt_name) = LOWER(?) AND role != 'core+agent';",
                (clean_bt,),
            ).fetchone()
            if by_bt:
                target_id = str(by_bt["device_id"])
            existing = conn.execute("SELECT 1 FROM devices WHERE device_id = ?;", (target_id,)).fetchone()
            if not existing:
                self._enforce_pair_limit(conn, target_id)
                conn.execute(
                    """
                    INSERT INTO devices (
                        device_id, label, platform, role, node_role, trust_state, is_online,
                        endpoint_url, public_key_fingerprint, bt_name, last_seen, last_heartbeat_at
                    ) VALUES (?, ?, ?, 'agent', ?, 'active', ?, ?, 'bluetooth-auto', ?, datetime('now'), ?);
                    """,
                    (target_id, disp_label, platform, node_role, int(bool(connected)), endpoint_url, clean_bt, now_iso),
                )
            else:
                conn.execute(
                    """
                    UPDATE devices
                    SET trust_state = 'active',
                        label = COALESCE(NULLIF(?, ''), label),
                        platform = COALESCE(NULLIF(?, ''), platform),
                        node_role = COALESCE(NULLIF(?, ''), node_role),
                        bt_name = ?,
                        endpoint_url = COALESCE(NULLIF(?, ''), endpoint_url),
                        public_key_fingerprint = 'bluetooth-auto',
                        is_online = ?,
                        last_seen = datetime('now'),
                        last_heartbeat_at = ?
                    WHERE device_id = ?;
                    """,
                    (disp_label, platform, node_role, clean_bt, endpoint_url or "", int(bool(connected)), now_iso, target_id),
                )
            conn.commit()
        return self.get_device(target_id) or {}

    def remove_device(self, device_id: str) -> bool:
        """Removes a paired non-local device cleanly so another device can take its slot."""
        with self.db.connect() as conn:
            row = conn.execute("SELECT role FROM devices WHERE device_id = ?;", (device_id,)).fetchone()
            if not row:
                return False
            if row["role"] == "core+agent":
                raise ValueError("Cannot remove local host device.")
            conn.execute("DELETE FROM pairing_codes WHERE device_id = ?;", (device_id,))
            cur = conn.execute("DELETE FROM devices WHERE device_id = ?;", (device_id,))
            conn.commit()
            return cur.rowcount > 0

    def revoke_device(self, device_id: str) -> None:
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE devices SET trust_state = 'revoked', is_online = 0, public_key_fingerprint = NULL WHERE device_id = ?;",
                (device_id,),
            )
            conn.commit()

    def is_trusted_active(self, device_id: str) -> bool:
        with self.db.connect() as conn:
            row = conn.execute("SELECT trust_state FROM devices WHERE device_id = ?;", (device_id,)).fetchone()
        return bool(row and row["trust_state"] == "active")

    def get_device(self, device_id: str) -> Optional[Dict[str, Any]]:
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM devices WHERE device_id = ?;", (device_id,)).fetchone()
        if not row:
            return None
        d = dict(row)
        d["capabilities"] = json.loads(d.pop("capabilities_json", "[]"))
        d["permissions"] = json.loads(d.pop("permissions_json", "{}"))
        d["is_online"] = bool(d.get("is_online", 0))
        return d

    def list_devices(self) -> List[Dict[str, Any]]:
        with self.db.connect() as conn:
            rows = conn.execute("SELECT * FROM devices ORDER BY created_at ASC;").fetchall()
        out = []
        for row in rows:
            d = dict(row)
            d["capabilities"] = json.loads(d.pop("capabilities_json", "[]"))
            d["permissions"] = json.loads(d.pop("permissions_json", "{}"))
            d["is_online"] = bool(d.get("is_online", 0))
            out.append(d)
        return out

    def find_device_by_name_or_platform(self, query: str) -> Optional[Dict[str, Any]]:
        q = query.strip().lower()
        for d in self.list_devices():
            if d["device_id"].lower() == q or d["label"].lower() == q or q in d["label"].lower() or d["platform"].lower() == q:
                return d
        return None

    def resolve_target_device(self, platform_or_name_hint: Optional[str], fallback_device_id: Optional[str]) -> str:
        devices = self.list_devices()
        active = [d for d in devices if d["trust_state"] == "active"]
        if platform_or_name_hint:
            hint = platform_or_name_hint.lower()
            for d in active:
                if d["platform"].lower() == hint or hint in d["label"].lower():
                    return str(d["device_id"])
            return f"unpaired-{platform_or_name_hint}"
        if fallback_device_id and any(d["device_id"] == fallback_device_id for d in active):
            return fallback_device_id
        if active:
            return str(active[0]["device_id"])
        return "macos-local"

    def startup_greeting_summary(self, owner_name: str = "Himanshu", nickname: str = "Sir") -> Dict[str, Any]:
        devices = self.list_devices()
        paired = [d for d in devices if d["trust_state"] == "active"]
        online = [d["label"] for d in paired if d["is_online"]]
        offline = [d["label"] for d in paired if not d["is_online"]]
        hour = dt.datetime.now().hour
        part = "Good morning" if hour < 12 else ("Good afternoon" if hour < 17 else "Good evening")
        name_call = nickname if nickname and nickname.lower() != "sir" else owner_name

        return {
            "brand_intro": "HJ presents PREET.",
            "greeting": f"{part}, {name_call}!",
            "online_devices": online,
            "offline_devices": offline,
            "total_paired": len(paired),
        }
