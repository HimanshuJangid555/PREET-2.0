"""Unified PREET Core Runtime & HTTP API v1 + Offline Standalone UI Server."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import platform
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import uuid
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import parse_qs, urlparse


DEFAULT_COMPANION_CONFIG: Dict[str, Any] = {
    "quality_mode": "balanced",  # auto | performance | balanced | high
    "startup_animation_enabled": True,
    "startup_duration_sec": 6.5,
    "indian_gestures_enabled": True,
    "lock_screen_privacy": True,
    "continuous_mic": True,
    "app_character_visible": True,
    "desktop_items_visible": False,
    "voice_language": "en-US",
    "dock_btn": {"x": -1, "y": -1},
    "character": {"x": 0.50, "y": 0.52, "scale": 1.0, "visible": True},
    "widgets": {
        "clock": {"visible": True, "x": 20, "y": 20, "w": 300, "h": 130},
        "telemetry": {"visible": True, "x": 20, "y": 162, "w": 300, "h": 265},
        "link": {"visible": True, "x": 20, "y": 440, "w": 300, "h": 140},
        "security": {"visible": True, "x": 1100, "y": 20, "w": 310, "h": 175},
        "activity": {"visible": True, "x": 1100, "y": 208, "w": 310, "h": 210},
        "radar": {"visible": True, "x": 1100, "y": 430, "w": 310, "h": 170},
    },
}

CORE_ROOT = Path(__file__).resolve().parent
PREET_ROOT = CORE_ROOT.parent
if str(CORE_ROOT) not in sys.path:
    sys.path.insert(0, str(CORE_ROOT))

from db.database import Database
from schemas.contracts import CAPABILITY_CATALOG
from services.agent_gateway.engine import AgentGateway
from services.audit_service.engine import AuditAndMemoryService
from services.auth_service.engine import AuthAndProfileService
from services.call_service.engine import CallService
from services.context_service.engine import ContextEngine
from services.device_service.engine import DeviceService
from services.evaluation_service.engine import EvaluationEngine
from services.goal_service.engine import GoalAndMultiAgentOrchestrator
from services.intent_service.engine import IntentEngine, resolve_target_node, split_chained_commands
from services.intent_service.normalizer import extract_routing_metadata
from services.knowledge_service.engine import KnowledgeBrainService
from services.planner_service.engine import PlannerEngine
from services.policy_service.engine import PolicyEngine
from services.proactive_service.engine import ProactiveAndDiagnosticsService
from services.process_monitor.engine import ProcessMonitorService
from services.reminder_service.engine import ReminderService
from services.resource_service.engine import ResourceService
from services.speech_service.engine import SpeechEngineService
from services.task_service.engine import TaskService
from services.vault_service.engine import PersistentVaultService
from services.voice_auth.engine import VoiceAuthService


DEFAULT_PERMISSIONS_CONFIG: Dict[str, Any] = {
    "microphone": "pending",       # pending | allowed | denied
    "accessibility": "pending",    # pending | allowed | denied
    "system_control": "pending",   # pending | allowed | denied
    "first_launch_done": False,
}


class PreetCoreRuntime:
    """Wires all HJ · PREET Core services, Multi-Agent Goal Mode, Knowledge Brain, and Diagnostics."""

    def __init__(
        self,
        db_path: Optional[Path] = None,
        macos_agent_bin: Optional[Path] = None,
        vault_path: Optional[Path] = None,
        enforce_permissions: bool = False,
        enforce_voice_auth: bool = False,
    ) -> None:
        self.storage_root = CORE_ROOT / "storage"
        self.db = Database(db_path=db_path)
        self.vault = PersistentVaultService(vault_path=vault_path)
        self.auth = AuthAndProfileService(self.db, vault=self.vault)
        self.voice_auth = VoiceAuthService(self.db)
        self.calls = CallService(self.db)
        self.context = ContextEngine()
        self.intent_engine = IntentEngine(self.db, self.context)
        self.planner = PlannerEngine()
        self.policy = PolicyEngine(self.db)
        self.devices = DeviceService(self.db)
        self.audit = AuditAndMemoryService(self.db)
        self.resources = ResourceService()
        self.evaluation = EvaluationEngine()
        self.knowledge = KnowledgeBrainService(self.db)
        agent_bin = macos_agent_bin or (PREET_ROOT / "device-agents" / "macos" / "PreetMacAgent")
        self.processes = ProcessMonitorService()
        self.reminders = ReminderService(self.db)
        self.speech = SpeechEngineService(self.storage_root / "models")
        self.diagnostics = ProactiveAndDiagnosticsService(self.db, self.devices, self.resources, agent_bin)
        self.goals = GoalAndMultiAgentOrchestrator(self.db, self.resources, self.diagnostics, self.knowledge, self.storage_root)
        self.gateway = AgentGateway(
            device_service=self.devices,
            audit_service=self.audit,
            auth_service=self.auth,
            context_service=self.context,
            calls_service=self.calls,
            resources=self.resources,
            knowledge=self.knowledge,
            diagnostics=self.diagnostics,
            goals=self.goals,
            processes=self.processes,
            reminders=self.reminders,
            storage_root=self.storage_root,
            macos_agent_bin=agent_bin,
        )
        self.gateway.on_timer_expire = self._handle_timer_expired
        self.tasks = TaskService(
            db=self.db,
            auth=self.auth,
            context=self.context,
            intent_engine=self.intent_engine,
            planner=self.planner,
            policy=self.policy,
            devices=self.devices,
            gateway=self.gateway,
            audit=self.audit,
            permissions_provider=self.get_permissions_config,
            enforce_permissions=enforce_permissions,
            enforce_voice_auth=enforce_voice_auth,
        )
        self._state_lock = threading.Lock()
        self._cached_sec_report: Optional[Dict[str, Any]] = None
        self._cached_sec_ts: float = 0.0
        self.node_role = os.environ.get("PREET_NODE_ROLE", "preet").lower()
        self._event_subscribers: List[Callable[[Dict[str, Any]], None]] = []
        self._event_log: List[Dict[str, Any]] = []
        self._companion_state: Dict[str, Any] = {
            "seq": 1,
            "mode": "idle",
            "expression": "idle",
            "gesture": "none",
            "caption": "",
            "audio_level": 0.0,
            "session_locked": False,
            "customize_mode": False,
            "replay_intro_nonce": 0,
            "last_event": None,
        }
        self._restore_vault_extensions()
        self._register_local_host()

    def _get_hmac_secret(self) -> str:
        with self.db.connect() as conn:
            row = conn.execute("SELECT value FROM preferences WHERE key = 'hmac_secret';").fetchone()
            if row and row["value"]:
                return str(row["value"])
            saved = (self.vault.load() or {}).get("hmac_secret")
            secret_val = str(saved) if saved else secrets.token_hex(32)
            conn.execute(
                "INSERT INTO preferences (key, value, updated_at) VALUES ('hmac_secret', ?, datetime('now')) ON CONFLICT(key) DO UPDATE SET value=excluded.value;",
                (secret_val,),
            )
            conn.commit()
            self.vault.save_snapshot({"hmac_secret": secret_val})
            return secret_val

    def sign_payload(self, raw_bytes: bytes) -> str:
        key = self._get_hmac_secret().encode("utf-8")
        return hmac.new(key, raw_bytes, hashlib.sha256).hexdigest()

    def verify_signature(self, signature: str, raw_bytes: bytes) -> bool:
        expected = self.sign_payload(raw_bytes)
        return hmac.compare_digest(expected, (signature or "").strip())

    def _restore_vault_extensions(self) -> None:
        saved = self.vault.load()
        if not saved:
            return
        toggles = saved.get("feature_toggles")
        if isinstance(toggles, dict) and toggles:
            with self.db.connect() as conn:
                for k, v in toggles.items():
                    conn.execute(
                        "INSERT INTO feature_toggles (key, value_json, updated_at) VALUES (?, ?, datetime('now')) ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json;",
                        (str(k), json.dumps(v)),
                    )
                conn.commit()
        paired_nodes = saved.get("paired_nodes")
        if isinstance(paired_nodes, list) and paired_nodes:
            self.devices.restore_paired_nodes(paired_nodes)

    def get_feature_toggles(self) -> Dict[str, Any]:
        defaults: Dict[str, Any] = {
            "proximity_auto_lock": False,
            "corner_hud_toast": True,
            "hfp_call_routing": True,
            "clipboard_sync": True,
            "file_browser_sync": True,
            "auto_pause_media": True,
            "low_ram_lite_mode": "auto",
            "show_network_ip": False,
        }
        with self.db.connect() as conn:
            rows = conn.execute("SELECT key, value_json FROM feature_toggles;").fetchall()
        for r in rows:
            try:
                defaults[str(r["key"])] = json.loads(str(r["value_json"]))
            except Exception:
                pass
        return defaults

    def update_feature_toggles(self, patch: Dict[str, Any]) -> Dict[str, Any]:
        cur = self.get_feature_toggles()
        updated: Dict[str, Any] = {}
        with self.db.connect() as conn:
            for k, v in patch.items():
                if k in cur:
                    val = str(v) if k == "low_ram_lite_mode" else bool(v)
                    conn.execute(
                        """
                        INSERT INTO feature_toggles (key, value_json, updated_at)
                        VALUES (?, ?, datetime('now'))
                        ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = datetime('now');
                        """,
                        (k, json.dumps(val)),
                    )
                    updated[k] = val
            conn.commit()
        merged = self.get_feature_toggles()
        if updated:
            self.vault.save_snapshot({"feature_toggles": merged})
            self.push_companion_event("toggle_changed", updated)
        return merged

    def log_proximity_event(self, node_id: str, node_role: str, event_type: str, rssi_ema: Optional[float] = None, detail: str = "") -> None:
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO proximity_audit_log (node_id, node_role, event_type, rssi_ema, detail) VALUES (?, ?, ?, ?, ?);",
                (node_id, node_role, event_type, rssi_ema, detail),
            )
            conn.commit()

    def _get_local_lan_ip(self) -> str:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect(("10.255.255.255", 1))
                ip = s.getsockname()[0]
                if ip and not ip.startswith("127."):
                    return ip
        except Exception:
            pass
        try:
            for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
                cand = str(info[4][0])
                if cand and not cand.startswith("127."):
                    return cand
        except Exception:
            pass
        if platform.system() == "Darwin":
            try:
                for iface in ("en0", "en1", "bridge100"):
                    p = subprocess.run(["ipconfig", "getifaddr", iface], capture_output=True, text=True, timeout=1, check=False)
                    ip = p.stdout.strip()
                    if ip and not ip.startswith("127."):
                        return ip
            except Exception:
                pass
        return "127.0.0.1"

    def get_nearby_bluetooth_devices(self) -> List[Dict[str, Any]]:
        """Scans paired/connected Bluetooth devices on macOS, Windows, or Linux."""
        sys_name = platform.system()
        out_list: List[Dict[str, Any]] = []
        try:
            if sys_name == "Darwin":
                if self.macos_agent_bin_exists():
                    from schemas.contracts import TypedAction
                    import datetime as _dt
                    act = TypedAction(
                        action_id=str(uuid.uuid4()),
                        task_id=str(uuid.uuid4()),
                        target_device_id=self.context.active_device_id or "macos-local",
                        capability="bluetooth.list",
                        parameters={},
                        risk="low",
                        required_permission="system_status",
                        approval_id=None,
                        expires_at=(_dt.datetime.now(_dt.timezone.utc) + _dt.timedelta(seconds=30)).isoformat(),
                        idempotency_key=str(uuid.uuid4()),
                    )
                    resp = self.gateway.execute_action(act)
                    for item in (resp.data.get("devices") or []):
                        s = str(item)
                        connected = "(Connected)" in s
                        nm = s.replace("(Connected)", "").replace("(Paired)", "").strip()
                        if nm:
                            out_list.append({"name": nm, "connected": connected, "platform": "bluetooth"})
            elif sys_name == "Windows":
                proc = subprocess.run(
                    ["powershell", "-NoProfile", "-Command", "Get-PnpDevice -Class Bluetooth | Select-Object FriendlyName,Status | ConvertTo-Json -Compress"],
                    capture_output=True, text=True, timeout=4, check=False,
                )
                if proc.returncode == 0 and proc.stdout.strip():
                    raw = json.loads(proc.stdout.strip())
                    rows = raw if isinstance(raw, list) else [raw]
                    for r in rows:
                        nm = str(r.get("FriendlyName") or "").strip()
                        if nm:
                            out_list.append({"name": nm, "connected": str(r.get("Status", "")).upper() == "OK", "platform": "bluetooth"})
            elif sys_name == "Linux" and shutil.which("bluetoothctl"):
                proc = subprocess.run(["bluetoothctl", "devices"], capture_output=True, text=True, timeout=3, check=False)
                for line in proc.stdout.splitlines():
                    parts = line.strip().split(" ", 2)
                    if len(parts) == 3 and parts[0] == "Device":
                        mac, nm = parts[1], parts[2].strip()
                        info = subprocess.run(["bluetoothctl", "info", mac], capture_output=True, text=True, timeout=2, check=False).stdout
                        out_list.append({"name": nm, "address": mac, "connected": "Connected: yes" in info, "platform": "bluetooth"})
        except Exception:
            pass
        return out_list

    def macos_agent_bin_exists(self) -> bool:
        return bool(self.gateway and self.gateway.macos_agent_bin and self.gateway.macos_agent_bin.exists())

    def trigger_desktop_lock(self, reason: str = "proximity_disconnect", node_id: str = "sonam-android") -> Dict[str, Any]:
        """Locks the local desktop immediately when proximity_auto_lock is enabled and a paired node disconnects."""
        import time as _t
        now_m = _t.monotonic()
        last_m = getattr(self, "_last_auto_lock_ts", None)
        if "proximity" in reason or "disconnected" in reason or "far_rssi" in reason:
            if last_m is not None and (now_m - last_m) < 60.0:
                return {"locked": False, "message": "Auto-lock cooldown active", "reason": reason}
            self._last_auto_lock_ts = now_m
        self.log_proximity_event(node_id, "sonam", "auto_lock_triggered", detail=reason)
        self.push_companion_event("proximity_locked", {"node_id": node_id, "reason": reason})
        from schemas.contracts import TypedAction
        import datetime as _dt
        act = TypedAction(
            action_id=str(uuid.uuid4()),
            task_id=str(uuid.uuid4()),
            target_device_id=self.context.active_device_id or "macos-local",
            capability="system.lock",
            parameters={"proximity_trigger": True, "proximity_auto_lock": True, "explicit": True},
            risk="high",
            required_permission="system_power",
            approval_id=None,
            expires_at=(_dt.datetime.now(_dt.timezone.utc) + _dt.timedelta(seconds=30)).isoformat(),
            idempotency_key=str(uuid.uuid4()),
        )
        resp = self.gateway.execute_action(act)
        return {"locked": resp.status == "succeeded", "message": resp.message, "reason": reason}

    def check_proximity_and_links(self, max_stale_sec: int = 30) -> Dict[str, Any]:
        """Checks paired remote devices & Bluetooth link state; emits link_lost and auto-locks if enabled."""
        import datetime as _dt
        toggles = self.get_feature_toggles()
        lost = self.devices.mark_stale_peers_offline(max_stale_sec=max_stale_sec)
        bt_devices = self.get_nearby_bluetooth_devices() if any(d.get("bt_name") for d in self.devices.list_devices()) else []
        bt_entries = [(str(b.get("name", "")).lower(), bool(b.get("connected"))) for b in bt_devices if b.get("name")]

        def _bt_state_for(bt_nm: str) -> Optional[bool]:
            for k, conn_flag in bt_entries:
                if bt_nm == k or bt_nm in k or k in bt_nm:
                    return conn_flag
            return None

        def _has_fresh_lan_hb(dev: Dict[str, Any]) -> bool:
            hb_raw = str(dev.get("last_heartbeat_at") or "").strip()
            ep = str(dev.get("endpoint_url") or "").strip()
            if not hb_raw or not ep:
                return False
            try:
                hb_dt = _dt.datetime.fromisoformat(hb_raw.replace("Z", "+00:00"))
                return (_dt.datetime.now(_dt.timezone.utc) - hb_dt).total_seconds() < max_stale_sec
            except Exception:
                return False

        for d in self.devices.list_devices():
            bt_nm = str(d.get("bt_name") or "").strip().lower()
            if not bt_nm or d.get("trust_state") != "active":
                continue
            bt_conn = _bt_state_for(bt_nm)
            if d.get("is_online") and bt_conn is False and not _has_fresh_lan_hb(d):
                self.devices.disconnect_device(d["device_id"])
                d["is_online"] = False
                if d not in lost:
                    lost.append(d)
            elif not d.get("is_online") and bt_conn is True:
                _, was_off = self.devices.upsert_heartbeat(
                    node_id=d["device_id"],
                    label=d.get("label", "SONAM"),
                    node_role=str(d.get("node_role") or "sonam"),
                    platform=str(d.get("platform") or "android"),
                    battery_pct=int(d.get("battery_pct") if d.get("battery_pct") is not None else -1),
                    is_charging=bool(d.get("is_charging")),
                    storage_free_gb=d.get("storage_free_gb"),
                    rssi_ema=-52.0,
                    endpoint_url=d.get("endpoint_url"),
                )
                if was_off and toggles.get("corner_hud_toast", True):
                    self.push_companion_event(
                        "link_restored",
                        {"node_id": d["device_id"], "label": d.get("label", "SONAM"), "node_role": d.get("node_role", "sonam"), "battery_pct": d.get("battery_pct", -1)},
                    )

        locked_triggered = False
        for d in lost:
            self.push_companion_event("link_lost", {"node_id": d["device_id"], "label": d.get("label", "SONAM"), "reason": "disconnected"})
            self.log_proximity_event(d["device_id"], str(d.get("node_role", "sonam")), "link_lost", detail="Heartbeat/Bluetooth disconnected")
            if toggles.get("proximity_auto_lock", False):
                res = self.trigger_desktop_lock(reason="paired_device_disconnected", node_id=d["device_id"])
                locked_triggered = bool(res.get("locked")) or locked_triggered
        return {"lost_devices": [d["device_id"] for d in lost], "auto_locked": locked_triggered}

    def record_notification(
        self,
        source_node: str,
        category: str,
        title: str,
        body: str = "",
        sender: str = "",
        source_app: str = "system",
        device_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        notif_id = str(uuid.uuid4())
        node_key = "sonam" if str(source_node).lower() == "sonam" else "local"
        with self.db.connect() as conn:
            conn.execute(
                """
                INSERT INTO notifications (notif_id, source_node, category, title, body, sender, source_app, device_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (notif_id, node_key, category, title, body, sender, source_app, device_id),
            )
            conn.commit()
        item = {
            "notif_id": notif_id,
            "source_node": node_key,
            "category": category,
            "title": title,
            "body": body,
            "sender": sender,
            "source_app": source_app,
            "device_id": device_id,
            "dismissed": 0,
            "replied_text": "",
        }
        self.push_companion_event("notification_added", item)
        return item

    def get_unified_notifications(self, limit: int = 60) -> Dict[str, Any]:
        sonam_peer = self.devices.get_online_peer(role="sonam", max_stale_sec=20)
        if not sonam_peer:
            # Also treat BT-online SONAM node as connected even without heartbeat timestamp
            sonam_peer = next(
                (
                    d for d in self.devices.list_devices()
                    if d.get("trust_state") == "active"
                    and d.get("is_online")
                    and ((d.get("node_role") or "").lower() == "sonam" or d.get("platform") == "android")
                ),
                None,
            )
        sonam_connected = sonam_peer is not None
        with self.db.connect() as conn:
            local_rows = conn.execute(
                "SELECT * FROM notifications WHERE source_node = 'local' AND dismissed = 0 ORDER BY created_at DESC LIMIT ?;",
                (limit,),
            ).fetchall()
            sonam_rows = (
                conn.execute(
                    "SELECT * FROM notifications WHERE source_node = 'sonam' AND dismissed = 0 ORDER BY created_at DESC LIMIT ?;",
                    (limit,),
                ).fetchall()
                if sonam_connected
                else []
            )
        return {
            "sonam_connected": sonam_connected,
            "sonam_label": (sonam_peer.get("label") or sonam_peer.get("bt_name") or "Connected Device") if sonam_peer else "",
            "sonam": [dict(r) for r in sonam_rows],
            "local": [dict(r) for r in local_rows],
        }

    def dismiss_notification(self, notif_id: str) -> bool:
        with self.db.connect() as conn:
            cur = conn.execute("UPDATE notifications SET dismissed = 1 WHERE notif_id = ?;", (notif_id,))
            conn.commit()
            return cur.rowcount > 0

    def clear_notifications(self, source_node: Optional[str] = None) -> int:
        with self.db.connect() as conn:
            if source_node in {"sonam", "local"}:
                cur = conn.execute("UPDATE notifications SET dismissed = 1 WHERE source_node = ? AND dismissed = 0;", (source_node,))
            else:
                cur = conn.execute("UPDATE notifications SET dismissed = 1 WHERE dismissed = 0;")
            conn.commit()
            return int(cur.rowcount)

    def reply_notification(self, notif_id: str, reply_text: str) -> Dict[str, Any]:
        txt = reply_text.strip()
        if not txt:
            raise ValueError("Reply cannot be empty.")
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM notifications WHERE notif_id = ?;", (notif_id,)).fetchone()
            if not row:
                raise ValueError("Notification not found.")
            notif = dict(row)
            conn.execute("UPDATE notifications SET replied_text = ? WHERE notif_id = ?;", (txt, notif_id))
            conn.commit()
        delivered = False
        peer = self.devices.get_online_peer(role="sonam", max_stale_sec=20)
        if notif.get("source_node") == "sonam" and peer and peer.get("endpoint_url"):
            code, _ = self._forward_to_peer(
                peer,
                f"reply to {notif.get('sender') or 'message'} {txt}",
                {"input_source": "api", "reply_to": notif.get("sender"), "source_app": notif.get("source_app"), "text": txt},
            )
            delivered = (code == 200)
        return {"ok": True, "notif_id": notif_id, "replied_text": txt, "forwarded_to_sonam": delivered}

    def record_incoming_message(self, sender: str, preview: str, source_app: str = "sms", device_id: Optional[str] = None) -> Dict[str, Any]:
        msg_id = str(uuid.uuid4())
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO incoming_messages (msg_id, sender, preview, source_app, device_id) VALUES (?, ?, ?, ?, ?);",
                (msg_id, sender, preview, source_app, device_id),
            )
            conn.commit()
        notif = self.record_notification(
            source_node="sonam",
            category="message",
            title=f"{sender} ({source_app.upper()})",
            body=preview,
            sender=sender,
            source_app=source_app,
            device_id=device_id,
        )
        payload = {"msg_id": msg_id, "notif_id": notif["notif_id"], "sender": sender, "preview": preview, "source_app": source_app, "device_id": device_id}
        self.push_companion_event("incoming_message", payload)
        if not self.get_companion_state().get("session_locked"):
            _notify_macos(f"HJ · {source_app.upper()} Message from {sender}", preview, speak=False)
        return payload

    def list_recent_messages(self, limit: int = 15) -> List[Dict[str, Any]]:
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT msg_id, sender, preview, source_app, device_id, dismissed, created_at FROM incoming_messages ORDER BY created_at DESC LIMIT ?;",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def register_event_subscriber(self, cb: Callable[[Dict[str, Any]], None]) -> None:
        with self._state_lock:
            self._event_subscribers.append(cb)

    def unregister_event_subscriber(self, cb: Callable[[Dict[str, Any]], None]) -> None:
        with self._state_lock:
            self._event_subscribers = [s for s in self._event_subscribers if s is not cb]

    def _handle_timer_expired(self, label: str, seconds: int) -> None:
        msg = f"Timer finished, Sir: {label}"
        self.reminders.create_alert("timer", "high", "PREET Timer Alert", msg, device_id=self.context.active_device_id)
        self.record_notification(source_node="local", category="system", title="Timer Finished", body=label, source_app="timer", device_id=self.context.active_device_id)
        unlocked = not self.get_companion_state().get("session_locked")
        _notify_macos("HJ · PREET Timer", msg, speak=unlocked)
        self.push_companion_event("timer_expired", {"label": label, "seconds": seconds, "message": msg})

    def get_permissions_config(self) -> Dict[str, Any]:
        cfg = dict(DEFAULT_PERMISSIONS_CONFIG)
        with self.db.connect() as conn:
            row = conn.execute("SELECT value FROM preferences WHERE key = 'permissions_config';").fetchone()
        if row and row["value"]:
            try:
                saved = json.loads(str(row["value"]))
                if isinstance(saved, dict):
                    for k in ("microphone", "accessibility", "system_control"):
                        if saved.get(k) in {"pending", "allowed", "denied"}:
                            cfg[k] = saved[k]
                    if "first_launch_done" in saved:
                        cfg["first_launch_done"] = bool(saved["first_launch_done"])
            except Exception:
                pass
        return cfg

    def update_permissions_config(self, patch: Dict[str, Any]) -> Dict[str, Any]:
        cfg = self.get_permissions_config()
        for k in ("microphone", "accessibility", "system_control"):
            if patch.get(k) in {"pending", "allowed", "denied"}:
                cfg[k] = patch[k]
        if "first_launch_done" in patch:
            cfg["first_launch_done"] = bool(patch["first_launch_done"])
        with self.db.connect() as conn:
            conn.execute(
                """
                INSERT INTO preferences (key, value, updated_at) VALUES ('permissions_config', ?, datetime('now'))
                ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = datetime('now');
                """,
                (json.dumps(cfg),),
            )
            conn.commit()
        return cfg

    def get_manual_shutdown(self) -> bool:
        with self.db.connect() as conn:
            row = conn.execute("SELECT value FROM preferences WHERE key = 'manual_shutdown';").fetchone()
        return bool(row and row["value"] == "1")

    def set_manual_shutdown(self, state: bool) -> Dict[str, Any]:
        with self.db.connect() as conn:
            conn.execute(
                """
                INSERT INTO preferences (key, value, updated_at) VALUES ('manual_shutdown', ?, datetime('now'))
                ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = datetime('now');
                """,
                ("1" if state else "0",),
            )
            conn.commit()
        return {"manual_shutdown": state}

    def get_audio_routing_config(self) -> Dict[str, Any]:
        cfg = {
            "mic_policy": "system_only",  # system_only | preferred
            "preferred_mic_uid": "",
            "preferred_mic_name": "Built-in System Microphone",
            "speaker_policy": "system_follow",  # system_follow | preferred
            "preferred_speaker_uid": "",
            "preferred_speaker_name": "System Output (Auto-Connect)",
        }
        with self.db.connect() as conn:
            row = conn.execute("SELECT value FROM preferences WHERE key = 'audio_routing';").fetchone()
        if row and row["value"]:
            try:
                saved = json.loads(str(row["value"]))
                if isinstance(saved, dict):
                    cfg.update({k: saved[k] for k in cfg if k in saved})
            except Exception:
                pass
        return cfg

    def update_audio_routing_config(self, patch: Dict[str, Any]) -> Dict[str, Any]:
        cfg = self.get_audio_routing_config()
        for k in ("mic_policy", "preferred_mic_uid", "preferred_mic_name", "speaker_policy", "preferred_speaker_uid", "preferred_speaker_name"):
            if k in patch and patch[k] is not None:
                cfg[k] = str(patch[k])
        with self.db.connect() as conn:
            conn.execute(
                """
                INSERT INTO preferences (key, value, updated_at) VALUES ('audio_routing', ?, datetime('now'))
                ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = datetime('now');
                """,
                (json.dumps(cfg),),
            )
            conn.commit()
        return cfg

    def get_auth_mode(self) -> Dict[str, Any]:
        guest = False
        with self.db.connect() as conn:
            row = conn.execute("SELECT value FROM preferences WHERE key = 'guest_mode';").fetchone()
        if row and row["value"] == "1":
            guest = True
        return {
            "guest_mode": guest,
            "voice_enrolled": self.voice_auth.is_enrolled(),
            "voice_auth_mandatory": self.tasks.enforce_voice_auth,
        }

    def set_auth_mode(self, guest_mode: bool) -> Dict[str, Any]:
        with self.db.connect() as conn:
            conn.execute(
                """
                INSERT INTO preferences (key, value, updated_at) VALUES ('guest_mode', ?, datetime('now'))
                ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = datetime('now');
                """,
                ("1" if guest_mode else "0",),
            )
            conn.commit()
        return self.get_auth_mode()

    def get_companion_config(self) -> Dict[str, Any]:
        cfg = json.loads(json.dumps(DEFAULT_COMPANION_CONFIG))
        with self.db.connect() as conn:
            row = conn.execute("SELECT value FROM preferences WHERE key = 'companion_config';").fetchone()
        if row and row["value"]:
            try:
                saved = json.loads(str(row["value"]))
                if isinstance(saved, dict):
                    for k in ("quality_mode", "startup_animation_enabled", "startup_duration_sec", "indian_gestures_enabled", "lock_screen_privacy", "continuous_mic", "app_character_visible", "desktop_items_visible", "voice_language"):
                        if k in saved:
                            cfg[k] = saved[k]
                    if isinstance(saved.get("dock_btn"), dict):
                        cfg["dock_btn"].update(saved["dock_btn"])
                    if isinstance(saved.get("character"), dict):
                        cfg["character"].update(saved["character"])
                    if isinstance(saved.get("widgets"), dict):
                        for wk, wv in saved["widgets"].items():
                            if wk in cfg["widgets"] and isinstance(wv, dict):
                                cfg["widgets"][wk].update(wv)
                        # Remove legacy network speed widget clutter if previously persisted
                        cfg["widgets"].pop("network", None)
            except Exception:
                pass
        if cfg.get("quality_mode") == "auto":
            mem = self.resources._get_system_memory()
            if float(mem.get("total_gb") or 8.0) <= 4.5:
                cfg["quality_mode"] = "performance"
        dur = float(cfg.get("startup_duration_sec", 6.5))
        cfg["startup_duration_sec"] = max(5.0, min(8.0, dur))
        return cfg

    def update_companion_config(self, patch: Dict[str, Any]) -> Dict[str, Any]:
        cfg = self.get_companion_config()
        if isinstance(patch.get("quality_mode"), str) and patch["quality_mode"] in {"auto", "performance", "balanced", "high"}:
            cfg["quality_mode"] = patch["quality_mode"]
        if "startup_animation_enabled" in patch:
            cfg["startup_animation_enabled"] = bool(patch["startup_animation_enabled"])
        if "startup_duration_sec" in patch:
            cfg["startup_duration_sec"] = max(5.0, min(8.0, float(patch["startup_duration_sec"])))
        if "indian_gestures_enabled" in patch:
            cfg["indian_gestures_enabled"] = bool(patch["indian_gestures_enabled"])
        if "lock_screen_privacy" in patch:
            cfg["lock_screen_privacy"] = bool(patch["lock_screen_privacy"])
        if "continuous_mic" in patch:
            cfg["continuous_mic"] = bool(patch["continuous_mic"])
        if "app_character_visible" in patch:
            cfg["app_character_visible"] = bool(patch["app_character_visible"])
        if "desktop_items_visible" in patch:
            cfg["desktop_items_visible"] = bool(patch["desktop_items_visible"])
        if isinstance(patch.get("dock_btn"), dict):
            cfg.setdefault("dock_btn", {"x": -1, "y": -1}).update(patch["dock_btn"])
        if isinstance(patch.get("voice_language"), str) and patch["voice_language"] in {"en-IN", "hi-IN", "en-US"}:
            cfg["voice_language"] = patch["voice_language"]
        if isinstance(patch.get("character"), dict):
            cfg["character"].update(patch["character"])
        if isinstance(patch.get("widgets"), dict):
            for wk, wv in patch["widgets"].items():
                if wk in cfg["widgets"] and isinstance(wv, dict):
                    cfg["widgets"][wk].update(wv)
        with self.db.connect() as conn:
            conn.execute(
                """
                INSERT INTO preferences (key, value, updated_at) VALUES ('companion_config', ?, datetime('now'))
                ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = datetime('now');
                """,
                (json.dumps(cfg),),
            )
            conn.commit()
        with self._state_lock:
            self._companion_state["seq"] += 1
        return cfg

    def get_companion_state(self) -> Dict[str, Any]:
        with self._state_lock:
            return dict(self._companion_state)

    def push_companion_event(self, payload_or_type: Any, payload: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        broadcast_ev: Optional[Dict[str, Any]] = None
        with self._state_lock:
            if isinstance(payload_or_type, str):
                ev_type = payload_or_type
                ev_data = dict(payload or {})
                self._companion_state["seq"] += 1
                seq = int(self._companion_state["seq"])
                broadcast_ev = {"seq": seq, "event_type": ev_type, "payload": ev_data}
                self._companion_state["last_event"] = broadcast_ev
                self._event_log.append(broadcast_ev)
                if len(self._event_log) > 40:
                    self._event_log = self._event_log[-40:]
            elif isinstance(payload_or_type, dict):
                p = payload_or_type
                for k in ("mode", "expression", "gesture", "caption"):
                    if k in p and p[k] is not None:
                        self._companion_state[k] = str(p[k])
                if "audio_level" in p:
                    self._companion_state["audio_level"] = float(p["audio_level"] or 0.0)
                if "session_locked" in p:
                    self._companion_state["session_locked"] = bool(p["session_locked"])
                if "customize_mode" in p:
                    self._companion_state["customize_mode"] = bool(p["customize_mode"])
                if "replay_intro" in p and p.get("replay_intro"):
                    self._companion_state["replay_intro_nonce"] += 1
                if "desktop_items_visible" in p:
                    self._companion_state["desktop_items_visible"] = bool(p["desktop_items_visible"])
                self._companion_state["seq"] += 1
                if "event_type" in p:
                    broadcast_ev = {
                        "seq": int(self._companion_state["seq"]),
                        "event_type": str(p["event_type"]),
                        "payload": dict(p.get("payload") or p),
                    }
                    self._companion_state["last_event"] = broadcast_ev
                    self._event_log.append(broadcast_ev)
                    if len(self._event_log) > 40:
                        self._event_log = self._event_log[-40:]
            state_copy = dict(self._companion_state)
            subs = list(self._event_subscribers)
        if broadcast_ev:
            for cb in subs:
                try:
                    cb(broadcast_ev)
                except Exception:
                    pass
        return state_copy

    def _forward_to_peer(self, peer: Dict[str, Any], raw_input: str, body: Dict[str, Any]) -> tuple[int, Dict[str, Any]]:
        endpoint = str(peer.get("endpoint_url") or "").strip().rstrip("/")
        target_role = str(peer.get("node_role") or "sonam")
        if not endpoint:
            msg = f"Sir, {'Sonam' if target_role == 'sonam' else 'Preet'} is not connected."
            return 200, {
                "ok": False,
                "status": "target_offline",
                "state": "FAILED",
                "target_node": target_role,
                "result_message": msg,
                "speak_text": msg,
                "caption": msg,
            }
        fwd_payload = {
            "input": raw_input,
            "input_source": body.get("input_source", "remote"),
            "override_target": target_role,
            "from_node": self.node_role,
            "idempotency_key": body.get("idempotency_key"),
        }
        raw_bytes = json.dumps(fwd_payload, sort_keys=True).encode("utf-8")
        sig = self.sign_payload(raw_bytes)
        req = urllib.request.Request(
            f"{endpoint}/api/v1/remote/execute",
            data=raw_bytes,
            headers={
                "Content-Type": "application/json",
                "X-Preet-Signature": sig,
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                data.setdefault("forwarded_to", target_role)
                return 200, data
        except Exception:
            msg = f"Sir, {'Sonam' if target_role == 'sonam' else 'Preet'} is not connected."
            return 200, {
                "ok": False,
                "status": "target_offline",
                "state": "FAILED",
                "target_node": target_role,
                "result_message": msg,
                "speak_text": msg,
                "caption": msg,
            }

    def _register_local_host(self) -> None:
        sys_name = platform.system().lower()
        plat = "macos" if sys_name == "darwin" else ("windows" if sys_name == "windows" else "linux")
        device_id = f"{plat}-local"
        disk_free = round(shutil.disk_usage("/").free / (1024**3), 2)
        default_label = "My MacBook" if plat == "macos" else (f"This {plat.capitalize()}")
        self.devices.register_local_host_device(
            device_id=device_id,
            label=default_label,
            platform=plat,
            capabilities=sorted(CAPABILITY_CATALOG.keys()),
            permissions={"local_core": "granted"},
            storage_free_gb=disk_free,
        )
        self.context.update(device_id=device_id)

    def handle_request(
        self,
        method: str,
        path: str,
        body: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> tuple[int, Dict[str, Any]]:
        body = body or {}
        headers = {k.lower(): v for k, v in (headers or {}).items()}
        if method == "GET" and path == "/api/v1/health":
            return 200, {
                "status": "ok",
                "brand": "HJ",
                "product": "PREET",
                "version": "2.0.1",
                "build_id": "2.0.1-preetx-sonam",
                "node_role": self.node_role,
                "active_core_host": self.auth.get_profile().get("active_core_host"),
                "offline_ready": True,
                "llm_loaded": False,
            }
        if method == "GET" and path == "/api/v1/toggles":
            return 200, {"toggles": self.get_feature_toggles()}
        if method == "PUT" and path == "/api/v1/toggles":
            return 200, {"toggles": self.update_feature_toggles(body)}
        if method == "GET" and path == "/api/v1/permissions":
            return 200, self.get_permissions_config()
        if method == "PUT" and path == "/api/v1/permissions":
            return 200, self.update_permissions_config(body)
        if method == "POST" and path == "/api/v1/permissions/verify":
            # Track real OS permission verification separately without silently overwriting user toggles to denied
            with self.db.connect() as conn:
                conn.execute(
                    """
                    INSERT INTO preferences (key, value, updated_at) VALUES ('os_permissions', ?, datetime('now'))
                    ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = datetime('now');
                    """,
                    (json.dumps(body),),
                )
                conn.commit()
            patch: Dict[str, Any] = {}
            for k in ("microphone", "accessibility"):
                if body.get(k) is True:
                    patch[k] = "allowed"
            if body.get("system_control") is True:
                patch["system_control"] = "allowed"
            return 200, {"os_verified": body, "permissions": self.update_permissions_config(patch) if patch else self.get_permissions_config()}
        if method == "GET" and path == "/api/v1/auth/mode":
            return 200, self.get_auth_mode()
        if method == "POST" and path == "/api/v1/auth/mode":
            return 200, self.set_auth_mode(bool(body.get("guest_mode", False)))
        if method == "GET" and path == "/api/v1/companion/config":
            return 200, self.get_companion_config()
        if method == "PUT" and path == "/api/v1/companion/config":
            return 200, self.update_companion_config(body)
        if method == "GET" and path == "/api/v1/companion/state":
            return 200, {
                "state": self.get_companion_state(),
                "config": self.get_companion_config(),
                "permissions": self.get_permissions_config(),
                "auth_mode": self.get_auth_mode(),
                "devices": self.devices.list_devices(),
                "toggles": self.get_feature_toggles(),
                "events": list(self._event_log[-20:]),
                "node_role": self.node_role,
                "force_halted": bool(self.auth.get_profile().get("force_halted")),
            }
        if method == "POST" and path == "/api/v1/companion/event":
            return 200, self.push_companion_event(body)
        if method == "POST" and path == "/api/v1/system/shutdown-for-upgrade":
            import threading as _th, time as _tm
            def _bye() -> None:
                _tm.sleep(0.15)
                os._exit(0)
            _th.Thread(target=_bye, daemon=True).start()
            return 200, {"shutting_down": True}
        if method == "POST" and path == "/api/v1/assistant/shutdown":
            return 200, self.set_manual_shutdown(True)
        if method == "POST" and path == "/api/v1/assistant/start":
            return 200, self.set_manual_shutdown(False)
        if method == "GET" and path == "/api/v1/startup":
            prof = self.auth.get_profile()
            greet = self.devices.startup_greeting_summary(
                str(prof.get("display_name", "Himanshu")),
                str(prof.get("nickname", "Sir")),
            )
            diag = self.diagnostics.run_self_diagnostics(self.storage_root)
            due = self.reminders.process_due_reminders()
            pending_work = [r for r in self.reminders.list_overdue_or_pending_work() if r.get("status") == "overdue"]
            return 200, {
                "brand": "HJ",
                "assistant": "PREET",
                "profile": prof,
                "permissions": self.get_permissions_config(),
                "auth_mode": self.get_auth_mode(),
                "audio_routing": self.get_audio_routing_config(),
                "greeting": greet,
                "due_reminders": due,
                "pending_work": pending_work,
                "speech_capabilities": self.speech.detect_engines(float(self.resources._get_system_memory().get("total_gb") or 8.0)),
                "security_locked": bool(prof.get("is_locked")),
                "manual_shutdown": self.get_manual_shutdown(),
                "diagnostics": diag,
            }
        if method == "GET" and path == "/api/v1/speech/capabilities":
            mem = self.resources._get_system_memory()
            return 200, self.speech.detect_engines(float(mem.get("total_gb") or 8.0))
        if method == "GET" and path == "/api/v1/reminders/due":
            due = self.reminders.process_due_reminders()
            return 200, {
                "due_reminders": due,
                "overdue_work": [r for r in self.reminders.list_overdue_or_pending_work() if r.get("status") == "overdue"],
                "all_reminders": self.reminders.list_reminders(),
            }
        if method == "GET" and path == "/api/v1/audio-routing":
            return 200, self.get_audio_routing_config()
        if method == "PUT" and path == "/api/v1/audio-routing":
            return 200, self.update_audio_routing_config(body)
        if method == "GET" and path == "/api/v1/security/scan":
            findings = self.gateway.scan_suspicious_user_files()
            return 200, {"suspicious_count": len(findings), "findings": findings}
        if method == "GET" and path == "/api/v1/context/live":
            return 200, self.context.snapshot()
        if method == "POST" and path == "/api/v1/reader/progress":
            self.context.set_reader_progress(int(body.get("index", 0)), bool(body.get("active", False)))
            return 200, {"reader_index": self.context.reader_index, "reader_active": self.context.reader_active}
        if method == "GET" and path == "/api/v1/system-info":
            return 200, self.resources.snapshot(self.storage_root, macos_agent_exists=self.gateway.macos_agent_bin.exists(), reveal_sensitive=bool(body.get("reveal")))
        if method == "GET" and path == "/api/v1/system-info/full":
            return 200, self.resources.snapshot(self.storage_root, macos_agent_exists=self.gateway.macos_agent_bin.exists(), reveal_sensitive=True)
        if method == "GET" and path == "/api/v1/desktop-report":
            import time as _t
            sys_snap = self.resources.snapshot(self.storage_root, macos_agent_exists=self.gateway.macos_agent_bin.exists(), reveal_sensitive=False)
            now_m = _t.monotonic()
            if self._cached_sec_report is None or (now_m - self._cached_sec_ts) > 10.0:
                findings = self.gateway.scan_suspicious_user_files(limit=40)
                proc_scan = self.processes.scan_running_processes(limit=60)
                self._cached_sec_report = {
                    "suspicious_count": len(findings),
                    "suspicious_names": [f["name"] for f in findings[:3]],
                    "total_processes": proc_scan.get("total_scanned", 0),
                    "heavy_count": proc_scan.get("heavy_count", 0),
                    "unusual_count": proc_scan.get("unusual_count", 0),
                    "core_healthy": True,
                }
                self._cached_sec_ts = now_m
            notifs = self.get_unified_notifications(limit=15)
            rems = self.reminders.list_overdue_or_pending_work()
            recent_tasks = [
                {
                    "input": str(t.get("raw_input", ""))[:44],
                    "state": str(t.get("state", "")),
                    "reply": str(t.get("result_message", ""))[:58],
                }
                for t in self.tasks.list_tasks()[:5]
            ]
            return 200, {
                "system": sys_snap,
                "security": self._cached_sec_report,
                "notifications": notifs,
                "reminders_count": len(rems),
                "next_reminder": rems[0]["message"] if rems else "All clear",
                "recent_tasks": recent_tasks,
                "devices": self.devices.list_devices(),
                "mode": self.get_companion_state().get("mode", "idle"),
                "lan_ip": self._get_local_lan_ip(),
                "lan_port": int(os.environ.get("PREET_PORT", "8765")),
            }
        if method == "GET" and path == "/api/v1/processes":
            return 200, self.processes.scan_running_processes()
        if method == "GET" and path == "/api/v1/device-scan":
            return 200, self.processes.scan_apps_and_tasks()
        if method == "POST" and path == "/api/v1/onboarding":
            prof = self.auth.complete_onboarding(
                display_name=str(body.get("display_name", "Owner")),
                language=str(body.get("language", "hinglish")),
                response_style=str(body.get("response_style", "concise")),
                resource_profile=str(body.get("resource_profile", "balanced")),
                pin=body.get("pin"),
            )
            dev_name = str(body.get("device_name", "")).strip()
            if dev_name:
                self.devices.rename_device(self.context.active_device_id or "macos-local", dev_name)
            return 200, {"profile": prof, "devices": self.devices.list_devices()}
        if method == "GET" and path == "/api/v1/resources":
            return 200, self.resources.snapshot(self.storage_root, macos_agent_exists=self.gateway.macos_agent_bin.exists())
        if method == "GET" and path == "/api/v1/profile":
            return 200, self.auth.get_profile()
        if method == "PUT" and path == "/api/v1/profile":
            try:
                return 200, self.auth.update_profile(**body)
            except (PermissionError, TypeError) as exc:
                return 403, {"error": str(exc)}
        if method == "POST" and path == "/api/v1/auth/pin":
            try:
                self.auth.set_pin(str(body.get("pin", "")))
                return 200, {"status": "pin_set"}
            except ValueError as exc:
                return 400, {"error": str(exc)}
        if method == "POST" and path == "/api/v1/auth/lock":
            return 200, self.auth.lock()
        if method == "POST" and path == "/api/v1/auth/unlock":
            ok = self.auth.unlock(body.get("pin"))
            return (200 if ok else 401), {"unlocked": ok}
        if method == "GET" and path == "/api/v1/devices":
            return 200, {"devices": self.devices.list_devices()}
        if method == "POST" and path.startswith("/api/v1/devices/") and path.endswith("/rename"):
            dev_id = path.split("/")[4]
            try:
                return 200, {"device": self.devices.rename_device(dev_id, str(body.get("label", "")))}
            except ValueError as exc:
                return 400, {"error": str(exc)}
        if method == "POST" and path.startswith("/api/v1/devices/") and path.endswith("/disconnect"):
            dev_id = path.split("/")[4]
            try:
                return 200, {"device": self.devices.disconnect_device(dev_id)}
            except ValueError as exc:
                return 404, {"error": str(exc)}
        if method == "GET" and path == "/api/v1/bluetooth/nearby":
            return 200, {"devices": self.get_nearby_bluetooth_devices(), "lan_core_url": f"http://{self._get_local_lan_ip()}:{os.environ.get('PREET_PORT', '8765')}"}
        if method == "POST" and path == "/api/v1/bluetooth/pair-auto":
            try:
                bt_name = str(body.get("bt_name") or "").strip()
                dev = self.devices.pair_bluetooth_auto(
                    bt_name=bt_name,
                    label=body.get("label"),
                    platform=str(body.get("platform") or "android"),
                    node_role=str(body.get("node_role") or "sonam"),
                    connected=bool(body.get("connected", True)),
                    device_id=body.get("device_id"),
                    endpoint_url=body.get("endpoint_url"),
                )
                self.vault.save_snapshot({"paired_nodes": self.devices.export_paired_nodes()})
                if dev.get("is_online") and self.get_feature_toggles().get("corner_hud_toast", True):
                    self.push_companion_event(
                        "link_restored",
                        {"node_id": dev["device_id"], "label": dev.get("label", "SONAM"), "node_role": dev.get("node_role", "sonam"), "battery_pct": dev.get("battery_pct", -1)},
                    )
                return 200, {"paired": True, "device": dev}
            except ValueError as exc:
                return 400, {"paired": False, "error": str(exc)}
        if method == "POST" and path == "/api/v1/devices/check-proximity":
            return 200, self.check_proximity_and_links(max_stale_sec=int(body.get("max_stale_sec", 15)))
        if method == "POST" and path == "/api/v1/devices/heartbeat":
            try:
                node_id = str(body.get("node_id") or body.get("device_id") or "sonam-android")
                label = str(body.get("label") or "SONAM")
                role = str(body.get("node_role") or "sonam").lower()
                plat = str(body.get("platform") or ("android" if role == "sonam" else "macos"))
                battery_pct = int(body.get("battery_pct", -1))
                is_charging = bool(body.get("is_charging", False))
                storage_free = body.get("storage_free_gb")
                rssi_ema = float(body.get("rssi_ema", -100.0))
                endpoint_url = body.get("endpoint_url")
                client_ip = str(headers.get("x-client-ip") or "").strip()
                if (not endpoint_url or "127.0.0.1" in str(endpoint_url) or "localhost" in str(endpoint_url)) and client_ip and client_ip not in {"127.0.0.1", "::1"}:
                    endpoint_url = f"http://{client_ip}:8766"
                caps = body.get("capabilities")
                dev, was_offline = self.devices.upsert_heartbeat(
                    node_id=node_id,
                    label=label,
                    node_role=role,
                    platform=plat,
                    battery_pct=battery_pct,
                    is_charging=is_charging,
                    storage_free_gb=float(storage_free) if storage_free is not None else None,
                    rssi_ema=rssi_ema,
                    endpoint_url=str(endpoint_url) if endpoint_url else None,
                    capabilities=list(caps) if isinstance(caps, list) else None,
                )
                self.vault.save_snapshot({"paired_nodes": self.devices.export_paired_nodes()})
                toggles = self.get_feature_toggles()
                if was_offline and toggles.get("corner_hud_toast", True):
                    self.push_companion_event(
                        "link_restored",
                        {
                            "node_id": node_id,
                            "label": label,
                            "node_role": role,
                            "battery_pct": battery_pct,
                            "rssi_ema": rssi_ema,
                        },
                    )
                self.push_companion_event(
                    "device_telemetry",
                    {
                        "node_id": node_id,
                        "label": label,
                        "node_role": role,
                        "battery_pct": battery_pct,
                        "is_charging": is_charging,
                        "storage_free_gb": storage_free,
                        "rssi_ema": rssi_ema,
                    },
                )
                if toggles.get("proximity_auto_lock", False) and rssi_ema > -99.0 and rssi_ema < -85.0:
                    self.devices.disconnect_device(node_id)
                    self.trigger_desktop_lock(reason=f"far_rssi_{rssi_ema:.1f}", node_id=node_id)
                return 200, {"ok": True, "device": dev, "was_offline": was_offline}
            except (PermissionError, ValueError) as exc:
                return 400, {"error": str(exc)}
        if method == "POST" and path.startswith("/api/v1/devices/") and path.endswith("/ring"):
            dev_id = path.split("/")[4]
            dev = self.devices.get_device(dev_id)
            if not dev or not dev.get("is_online"):
                msg = f"Sir, {'Sonam' if (dev or {}).get('node_role', 'sonam') == 'sonam' else 'Preet'} is not connected."
                return 200, {"ok": False, "status": "target_offline", "speak_text": msg, "caption": msg}
            return self._forward_to_peer(dev, "ring phone", {"input_source": "api"})
        if method == "POST" and path.startswith("/api/v1/devices/") and path.endswith("/revoke"):
            dev_id = path.split("/")[4]
            self.devices.revoke_device(dev_id)
            self.vault.save_snapshot({"paired_nodes": self.devices.export_paired_nodes()})
            return 200, {"status": "revoked", "device_id": dev_id}
        if (method == "POST" and path.startswith("/api/v1/devices/") and path.endswith("/remove")) or (method == "DELETE" and path.startswith("/api/v1/devices/")):
            dev_id = path.split("/")[4]
            try:
                removed = self.devices.remove_device(dev_id)
                if not removed:
                    return 404, {"error": "Device not found."}
                self.vault.save_snapshot({"paired_nodes": self.devices.export_paired_nodes()})
                return 200, {"removed": True, "device_id": dev_id}
            except ValueError as exc:
                return 400, {"error": str(exc)}
        if method == "POST" and path == "/api/v1/pairing/code":
            dev_id = str(body.get("device_id") or f"sonam-{secrets.token_hex(3)}")
            bt_name = str(body.get("bt_name") or "").strip()
            try:
                code = self.devices.generate_pairing_code(
                    dev_id,
                    ttl_seconds=int(body.get("ttl_seconds", 120)),
                    label=str(body.get("label") or "SONAM"),
                    platform=str(body.get("platform") or "android"),
                    node_role=str(body.get("node_role") or "sonam"),
                    bt_name=bt_name,
                )
            except ValueError as exc:
                return 400, {"error": str(exc)}
            port = int(os.environ.get("PREET_PORT", "8765"))
            core_url = f"http://{self._get_local_lan_ip()}:{port}"
            bt_host = socket.gethostname()
            return 200, {
                "code": code,
                "device_id": dev_id,
                "core_url": core_url,
                "bluetooth_host": bt_host,
                "expires_in_sec": int(body.get("ttl_seconds", 120)),
                "hmac_secret": self._get_hmac_secret(),
                "qr_payload": json.dumps({"core_url": core_url, "code": code, "device_id": dev_id, "bt_host": bt_host}),
            }
        if method == "POST" and path == "/api/v1/pairing/verify":
            try:
                client_ip = str(headers.get("x-client-ip") or "").strip()
                ep_url = body.get("endpoint_url")
                if (not ep_url or "127.0.0.1" in str(ep_url) or "localhost" in str(ep_url)) and client_ip and client_ip not in {"127.0.0.1", "::1"}:
                    ep_url = f"http://{client_ip}:8766"
                dev = self.devices.verify_and_pair_by_code(
                    code=str(body.get("code", "")),
                    device_id=body.get("device_id"),
                    label=body.get("label"),
                    platform=str(body.get("platform", "android")),
                    node_role=str(body.get("node_role", "sonam")),
                    bt_name=str(body.get("bt_name", "")),
                    endpoint_url=ep_url,
                    public_key_fingerprint=str(body.get("public_key_fingerprint", "bt-lan-verified")),
                    capabilities=body.get("capabilities"),
                )
                self.vault.save_snapshot({"paired_nodes": self.devices.export_paired_nodes()})
                if self.get_feature_toggles().get("corner_hud_toast", True):
                    self.push_companion_event(
                        "link_restored",
                        {"node_id": dev["device_id"], "label": dev.get("label", "SONAM"), "node_role": dev.get("node_role", "sonam"), "battery_pct": dev.get("battery_pct", -1)},
                    )
                return 200, {"paired": True, "device": dev, "hmac_secret": self._get_hmac_secret()}
            except ValueError as exc:
                return 400, {"paired": False, "error": str(exc)}
        if method == "POST" and path == "/api/v1/pairing/approve":
            dev = self.devices.approve_pairing(
                str(body["code"]),
                str(body["device_id"]),
                str(body.get("public_key_fingerprint", "local-fp")),
                body.get("capabilities"),
                custom_label=body.get("label"),
            )
            self.vault.save_snapshot({"paired_nodes": self.devices.export_paired_nodes()})
            return 200, {"device": dev, "hmac_secret": self._get_hmac_secret()}
        if method == "POST" and path == "/api/v1/remote/execute":
            sig = headers.get("x-preet-signature") or str(body.get("signature", ""))
            raw_b = json.dumps(
                {k: v for k, v in body.items() if k != "signature"},
                sort_keys=True,
            ).encode("utf-8")
            if sig and not self.verify_signature(sig, raw_b):
                return 403, {"error": "Invalid HMAC-SHA256 signature."}
            cmd = str(body.get("input", "")).strip()
            if not cmd:
                return 400, {"error": "Missing remote input"}
            res = self.tasks.submit_command(
                cmd,
                target_device_id=body.get("target_device_id"),
                idempotency_key=body.get("idempotency_key"),
                voice_verified=True,
                guest_mode=False,
                input_source=str(body.get("input_source", "remote")),
            )
            return 200, res
        if method == "GET" and path == "/api/v1/capabilities":
            return 200, {"capabilities": CAPABILITY_CATALOG}
        if method == "GET" and path == "/api/v1/tasks":
            return 200, {"tasks": self.tasks.list_tasks()}
        if method == "POST" and path == "/api/v1/tasks":
            try:
                raw_input = str(body.get("input", ""))
                override_target = body.get("override_target")
                if override_target not in {"preet", "sonam"}:
                    override_target = None

                auth_mode = self.get_auth_mode()
                guest_mode = bool(body.get("guest_mode", auth_mode["guest_mode"] if self.tasks.enforce_voice_auth else False))
                input_source = str(body.get("input_source", "api"))
                voice_ok = True
                voice_score = 1.0
                if not guest_mode and (self.tasks.enforce_voice_auth or "voice_features" in body):
                    feats = body.get("voice_features")
                    if self.voice_auth.is_enrolled():
                        if isinstance(feats, list) and len(feats) >= 4:
                            voice_ok, voice_score = self.voice_auth.verify(feats)
                        else:
                            voice_ok, voice_score = False, 0.0

                norm_full = extract_routing_metadata(raw_input)
                chain_parts = split_chained_commands(norm_full.cleaned)
                if len(chain_parts) > 1 and not re.match(r"^(?:open|launch)\s+[a-z0-9\s]+?\s+(?:and\s+)?(?:search|find|play)\s+", raw_input.strip(), re.I):
                    step_results: List[Dict[str, Any]] = []
                    for step_txt in chain_parts:
                        step_norm = extract_routing_metadata(step_txt)
                        step_target = resolve_target_node(self.node_role, step_norm, override_target)
                        if step_target != self.node_role:
                            peer = self.devices.get_online_peer(role=step_target, max_stale_sec=12)
                            if not peer:
                                msg = f"Sir, {'Sonam' if step_target == 'sonam' else 'Preet'} is not connected."
                                step_results.append({
                                    "ok": False,
                                    "status": "target_offline",
                                    "state": "FAILED",
                                    "target_node": step_target,
                                    "result_message": msg,
                                    "speak_text": msg,
                                    "caption": msg,
                                })
                                continue
                            _, f_res = self._forward_to_peer(peer, step_txt, body)
                            step_results.append(f_res)
                        else:
                            step_results.append(
                                self.tasks.submit_command(
                                    step_txt,
                                    target_device_id=body.get("target_device_id"),
                                    voice_verified=voice_ok,
                                    guest_mode=guest_mode,
                                    input_source=input_source,
                                )
                            )
                    last_res = dict(step_results[-1]) if step_results else {"state": "SUCCEEDED"}
                    combined_msg = " | ".join(
                        str(r.get("result_message") or r.get("speak_text") or r.get("message") or "")
                        for r in step_results if (r.get("result_message") or r.get("speak_text") or r.get("message"))
                    )
                    last_res["chained_results"] = step_results
                    last_res["result_message"] = combined_msg or last_res.get("result_message", "Done, Sir.")
                    last_res["voice_match_score"] = voice_score
                    return 200, last_res

                target_node = resolve_target_node(self.node_role, norm_full, override_target)
                if target_node != self.node_role:
                    peer = self.devices.get_online_peer(role=target_node, max_stale_sec=12)
                    if not peer:
                        msg = f"Sir, {'Sonam' if target_node == 'sonam' else 'Preet'} is not connected."
                        self.push_companion_event({"expression": "concerned", "gesture": "none", "caption": msg})
                        return 200, {
                            "ok": False,
                            "status": "target_offline",
                            "state": "FAILED",
                            "target_node": target_node,
                            "result_message": msg,
                            "speak_text": msg,
                            "caption": msg,
                        }
                    return self._forward_to_peer(peer, raw_input, body)

                res = self.tasks.submit_command(
                    raw_input,
                    target_device_id=body.get("target_device_id"),
                    idempotency_key=body.get("idempotency_key"),
                    voice_verified=voice_ok,
                    guest_mode=guest_mode,
                    input_source=input_source,
                )
                if isinstance(res, dict):
                    res["voice_match_score"] = voice_score
                if isinstance(res, dict) and "task_id" in res:
                    res["evaluation"] = self.evaluation.evaluate_task(res)
                if isinstance(res, dict):
                    anim = res.get("animation") or {}
                    rdata = res.get("result_data") or {}
                    comp_act = rdata.get("companion_action")
                    if comp_act == "replay_intro":
                        self.push_companion_event({"replay_intro": True, "gesture": "pulse", "expression": "happy"})
                    elif comp_act == "hide_character":
                        cfg = self.get_companion_config()
                        cfg["character"]["visible"] = False
                        self.update_companion_config({"character": cfg["character"]})
                    elif comp_act == "show_character":
                        cfg = self.get_companion_config()
                        cfg["character"]["visible"] = True
                        self.update_companion_config({"character": cfg["character"]})
                    elif comp_act == "show_desktop_items":
                        self.update_companion_config({"desktop_items_visible": True})
                    elif comp_act == "hide_desktop_items":
                        self.update_companion_config({"desktop_items_visible": False})
                    elif comp_act == "toggle_customize":
                        cur = self.get_companion_state().get("customize_mode", False)
                        self.push_companion_event({"customize_mode": not cur})
                    self.push_companion_event(
                        {
                            "expression": anim.get("expression", "idle"),
                            "gesture": anim.get("gesture", "none"),
                            "caption": str(rdata.get("spoken_reply") or res.get("result_message") or ""),
                        }
                    )
                return 200, res
            except PermissionError as exc:
                return 403, {"error": str(exc)}
        if method == "POST" and path == "/api/v1/voice/enroll":
            try:
                res = self.voice_auth.enroll(list(body.get("samples") or []))
                self.vault.save_snapshot({"voice_enrolled": True})
                return 200, res
            except ValueError as exc:
                return 400, {"error": str(exc)}
        if method == "POST" and path == "/api/v1/voice/delete":
            self.voice_auth.delete_template()
            self.vault.save_snapshot({"voice_enrolled": False})
            return 200, {"deleted": True}
        if method == "POST" and path == "/api/v1/force-halt":
            prof = self.auth.force_halt()
            self.diagnostics.toggle_all_workflows(False)
            return 200, {"force_halted": True, "profile": prof}
        if method == "POST" and path == "/api/v1/resume":
            ok = self.auth.resume_from_halt(body.get("pin"))
            return (200 if ok else 401), {"resumed": ok, "profile": self.auth.get_profile()}
        if method == "GET" and path == "/api/v1/contacts":
            return 200, {"contacts": self.calls.list_contacts()}
        if method == "POST" and path == "/api/v1/contacts":
            c = self.calls.add_contact(str(body.get("name", "")), str(body.get("phone", "")))
            return 200, {"contact": c}
        if method == "POST" and path == "/api/v1/calls/incoming":
            caller_name = str(body.get("caller_name", "Unknown"))
            caller_number = str(body.get("caller_number", "Unknown"))
            source_app = str(body.get("source_app", "phone"))
            ev = self.calls.record_incoming_call(caller_name, caller_number, source_app)
            notif = self.record_notification(
                source_node="sonam",
                category="call",
                title=f"Incoming Call: {caller_name}",
                body=f"{caller_number} via {source_app.capitalize()}",
                sender=caller_name,
                source_app=source_app,
                device_id=body.get("device_id"),
            )
            toggles = self.get_feature_toggles()
            if toggles.get("auto_pause_media", True):
                try:
                    self.tasks.submit_command("pause", input_source="api")
                except Exception:
                    pass
            self.push_companion_event(
                "incoming_call",
                {
                    "notif_id": notif["notif_id"],
                    "caller_name": caller_name,
                    "caller_number": caller_number,
                    "source_app": source_app,
                    "urgent_ring": bool(ev.get("urgent_ring")),
                },
            )
            if ev.get("urgent_ring"):
                self.reminders.create_alert("call", "high", "Urgent Call Alert", str(ev["urgent_message"]), device_id=self.context.active_device_id)
                _notify_macos("PREET Urgent Call", str(ev["urgent_message"]), speak=True)
            else:
                _notify_macos(f"HJ · Incoming {source_app.capitalize()} Call", f"{caller_name}", speak=False)
            return 200, {**ev, "notif_id": notif["notif_id"]}
        if method == "GET" and path == "/api/v1/notifications":
            return 200, self.get_unified_notifications()
        if method == "POST" and path == "/api/v1/notifications/ingest":
            items = body.get("items") if isinstance(body.get("items"), list) else [body]
            created = []
            for it in items:
                if not isinstance(it, dict):
                    continue
                title = str(it.get("title") or it.get("sender") or "Notification").strip()
                created.append(self.record_notification(
                    source_node=str(it.get("source_node") or ("sonam" if it.get("device_id") else "local")),
                    category=str(it.get("category") or "notification"),
                    title=title,
                    body=str(it.get("body") or it.get("preview") or ""),
                    sender=str(it.get("sender") or ""),
                    source_app=str(it.get("source_app") or "system"),
                    device_id=it.get("device_id"),
                ))
            return 200, {"ingested": len(created), "items": created}
        if method == "POST" and path == "/api/v1/notifications/clear":
            cnt = self.clear_notifications(source_node=body.get("source_node"))
            return 200, {"cleared": cnt}
        if method == "POST" and path.startswith("/api/v1/notifications/") and path.endswith("/dismiss"):
            nid = path.split("/")[4]
            return (200 if self.dismiss_notification(nid) else 404), {"dismissed": True, "notif_id": nid}
        if method == "POST" and path.startswith("/api/v1/notifications/") and path.endswith("/reply"):
            nid = path.split("/")[4]
            try:
                return 200, self.reply_notification(nid, str(body.get("text") or body.get("reply") or ""))
            except ValueError as exc:
                return 400, {"error": str(exc)}
        if method == "POST" and path == "/api/v1/messages/incoming":
            sender = str(body.get("sender") or "Unknown")
            preview = str(body.get("preview") or body.get("text") or "").strip()
            source_app = str(body.get("source_app") or "sms")
            if not preview:
                return 400, {"error": "Empty message preview"}
            rec = self.record_incoming_message(sender, preview, source_app=source_app, device_id=body.get("device_id"))
            return 200, {"ok": True, "message": rec}
        if method == "GET" and path == "/api/v1/messages/recent":
            return 200, {"messages": self.list_recent_messages()}
        if method == "POST" and path.startswith("/api/v1/processes/") and path.endswith("/ignore"):
            pid = int(path.split("/")[4])
            self.processes.ignore_pid(pid)
            return 200, {"ignored_pid": pid}
        if method == "POST" and path.startswith("/api/v1/tasks/") and path.endswith("/approve"):
            task_id = path.split("/")[4]
            try:
                res = self.tasks.approve_task(task_id, pin=body.get("pin"))
                res["evaluation"] = self.evaluation.evaluate_task(res)
                return 200, res
            except ValueError as exc:
                return 404, {"error": str(exc)}
        if method == "POST" and path.startswith("/api/v1/tasks/") and path.endswith("/reject"):
            task_id = path.split("/")[4]
            return 200, self.tasks.reject_task(task_id)
        if method == "POST" and path.startswith("/api/v1/tasks/") and path.endswith("/cancel"):
            task_id = path.split("/")[4]
            return 200, self.tasks.cancel_task(task_id)
        if method == "GET" and path == "/api/v1/goals":
            return 200, {"goals": self.goals.list_goals()}
        if method == "POST" and path == "/api/v1/goals":
            return 200, {"goal": self.goals.create_goal_plan(str(body.get("goal", "")))}
        if method == "POST" and path.startswith("/api/v1/goals/") and path.endswith("/redirect"):
            goal_id = path.split("/")[4]
            return 200, {"goal": self.goals.interrupt_and_redirect(goal_id, str(body.get("instruction", "")))}
        if method == "POST" and path == "/api/v1/folders":
            try:
                folder = self.audit.add_approved_folder(str(body.get("device_id", "macos-local")), str(body["path"]), body.get("label"))
                indexed_docs = self.knowledge.index_approved_folder(folder["device_id"], folder["folder_id"], folder["path"])
                return 200, {"folder": folder, "indexed_knowledge_docs": indexed_docs}
            except ValueError as exc:
                return 400, {"error": str(exc)}
        if method == "GET" and path == "/api/v1/folders":
            return 200, {"folders": self.audit.list_approved_folders()}
        if method == "POST" and path == "/api/v1/knowledge/query":
            return 200, self.knowledge.query(str(body.get("question", "")))
        if method == "GET" and path == "/api/v1/diagnostics":
            return 200, self.diagnostics.run_self_diagnostics(self.storage_root)
        if method == "GET" and path == "/api/v1/workflows":
            return 200, {"workflows": self.diagnostics.list_workflows()}
        if method == "POST" and path == "/api/v1/workflows":
            wf = self.diagnostics.create_workflow(
                str(body.get("name", "Workflow")),
                str(body.get("trigger_type", "manual")),
                str(body.get("capability", "system.diagnostics")),
                str(body.get("target_device_id", "macos-local")),
            )
            return 200, {"workflow": wf}
        if method == "POST" and path == "/api/v1/brain/correct":
            self.intent_engine.learn_correction(
                str(body.get("raw_phrase", "")),
                str(body.get("canonical_phrase", "")),
                body.get("capability"),
            )
            return 200, {"status": "learned"}
        if method == "POST" and path == "/api/v1/speech/speak":
            text = str(body.get("text", "")).strip()
            if not text:
                return 400, {"error": "Empty speech text"}
            sys_plat = platform.system()
            if sys_plat == "Darwin" and shutil.which("say"):
                subprocess.Popen(["/usr/bin/say", text])
                return 200, {"speaking": True, "engine": "macos-say"}
            if sys_plat == "Windows":
                safe_t = text.replace("'", "''").replace('"', ' ')
                ps_cmd = (
                    "Add-Type -AssemblyName System.Speech; "
                    "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                    "try{$s.SelectVoiceByHints([System.Speech.Synthesis.VoiceGender]::Female)}catch{}; "
                    f"$s.Speak('{safe_t}')"
                )
                subprocess.Popen(["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_cmd])
                return 200, {"speaking": True, "engine": "windows-sapi"}
            if sys_plat == "Linux":
                for tts_bin in ("spd-say", "espeak-ng", "espeak"):
                    if shutil.which(tts_bin):
                        subprocess.Popen([tts_bin, text])
                        return 200, {"speaking": True, "engine": f"linux-{tts_bin}"}
            return 200, {"speaking": False, "engine": "unavailable"}
        if method == "POST" and path == "/api/v1/speech/stop":
            sys_plat = platform.system()
            if sys_plat == "Darwin" and shutil.which("killall"):
                subprocess.run(["killall", "say"], stderr=subprocess.DEVNULL, check=False)
            elif sys_plat == "Linux" and shutil.which("killall"):
                for tts_bin in ("spd-say", "espeak-ng", "espeak"):
                    subprocess.run(["killall", tts_bin], stderr=subprocess.DEVNULL, check=False)
            return 200, {"stopped": True}
        if method == "GET" and path == "/api/v1/reminders":
            return 200, {"reminders": self.reminders.list_reminders()}
        if method == "POST" and path == "/api/v1/reminders":
            rem = self.reminders.create_reminder(str(body.get("text", "")))
            return 200, {"reminder": rem}
        if method == "GET" and path == "/api/v1/alerts":
            return 200, {"alerts": self.reminders.list_alerts()}
        if method == "POST" and path.startswith("/api/v1/alerts/") and path.endswith("/ack"):
            alert_id = path.split("/")[4]
            self.reminders.ack_alert(alert_id)
            return 200, {"acknowledged": True}
        if method == "GET" and path == "/api/v1/lan-info":
            snap = self.resources.snapshot(self.storage_root)
            return 200, {
                "local_ip": "Hidden (Protected)",
                "network_status": snap["network"].get("status"),
                "port": int(os.environ.get("PREET_PORT", "8765")),
                "bind_host": os.environ.get("PREET_BIND", "127.0.0.1"),
            }
        if method == "GET" and path == "/api/v1/memory":
            return 200, {"context": self.context.snapshot(), "export": self.audit.export_data()}
        if method == "GET" and path == "/api/v1/audit":
            return 200, {"events": self.audit.list_audit_events()}
        return 404, {"error": f"Endpoint not found: {method} {path}"}


def _notify_macos(title: str, message: str, speak: bool = False) -> None:
    sys_plat = platform.system()
    safe_t = title.replace('"', "'").replace("'", " ")
    safe_m = message.replace('"', "'").replace("'", " ")
    try:
        if sys_plat == "Darwin":
            if shutil.which("osascript"):
                subprocess.Popen(["/usr/bin/osascript", "-e", f'display notification "{safe_m}" with title "{safe_t}"'])
            if speak and shutil.which("say"):
                subprocess.Popen(["/usr/bin/say", message])
        elif sys_plat == "Linux":
            if shutil.which("notify-send"):
                subprocess.Popen(["notify-send", title, message])
            if speak:
                for tts_bin in ("spd-say", "espeak-ng", "espeak"):
                    if shutil.which(tts_bin):
                        subprocess.Popen([tts_bin, message])
                        break
        elif sys_plat == "Windows":
            ps = (
                "Add-Type -AssemblyName System.Windows.Forms; "
                "$n=New-Object System.Windows.Forms.NotifyIcon; "
                "$n.Icon=[System.Drawing.SystemIcons]::Information; $n.Visible=$true; "
                f"$n.ShowBalloonTip(5000,'{safe_t}','{safe_m}',[System.Windows.Forms.ToolTipIcon]::Info)"
            )
            subprocess.Popen(["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps])
    except Exception:
        pass


def _udp_discovery_responder(runtime: PreetCoreRuntime, port: int = 8767) -> None:
    """Responds to LAN/Hotspot UDP discovery probes from SONAM Android so zero-IP auto-discovery works."""
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("0.0.0.0", port))
        http_port = int(os.environ.get("PREET_PORT", "8765"))
        while True:
            try:
                data, addr = sock.recvfrom(1024)
                if b"PREET_DISCOVER" in data:
                    reply = json.dumps({
                        "product": "PREET",
                        "version": "2.0",
                        "node_role": runtime.node_role,
                        "host": socket.gethostname(),
                        "core_url": f"http://{runtime._get_local_lan_ip()}:{http_port}",
                    }).encode("utf-8")
                    sock.sendto(reply, addr)
            except Exception:
                pass
    except Exception:
        pass


def _proximity_watchdog(runtime: PreetCoreRuntime) -> None:
    import time as _time
    while True:
        try:
            runtime.check_proximity_and_links(max_stale_sec=30)
        except Exception:
            pass
        _time.sleep(3)


def _background_monitor(runtime: PreetCoreRuntime) -> None:
    import time as _time

    seen_unusual_pids = set()
    tick = 0
    seen_suspicious = set()
    while True:
        try:
            due = runtime.reminders.process_due_reminders()
            unlocked = not runtime.get_companion_state().get("session_locked")
            for rem in due:
                msg = f"Reminder, Sir: {rem['message']}"
                runtime.reminders.create_alert("reminder", "high", "PREET Reminder", msg, device_id=runtime.context.active_device_id)
                runtime.record_notification(source_node="local", category="system", title="Reminder Due", body=str(rem["message"]), source_app="reminders", device_id=runtime.context.active_device_id)
                _notify_macos("HJ · PREET Reminder", rem["message"], speak=unlocked)
                runtime.push_companion_event("timer_expired", {"label": rem["message"], "message": msg})
            if tick % 60 == 2:
                for f in runtime.gateway.scan_suspicious_user_files(limit=40):
                    if f["path"] not in seen_suspicious:
                        seen_suspicious.add(f["path"])
                        msg = f"Suspicious file detected: {f['name']} ({', '.join(f['reasons'])})"
                        runtime.reminders.create_alert("security", "high", "PREET Security Alert", msg, device_id=runtime.context.active_device_id)
                        runtime.record_notification(source_node="local", category="alert", title="Security Alert", body=msg, source_app="security", device_id=runtime.context.active_device_id)
                        _notify_macos("HJ · PREET Security Alert", msg, speak=False)

            if tick % 15 == 0:
                scan = runtime.processes.scan_running_processes(limit=80)
                for p in scan.get("unusual_processes", []):
                    key = (p["pid"], p["name"])
                    if key not in seen_unusual_pids:
                        seen_unusual_pids.add(key)
                        alert_msg = f"Suspected activity on {runtime.context.active_device_id}: {p['name']} (PID {p['pid']}) — {', '.join(p.get('reasons', []))}"
                        runtime.reminders.create_alert("security", "warning", "PREET Security Alert", alert_msg, device_id=runtime.context.active_device_id)
                        runtime.record_notification(source_node="local", category="alert", title="Process Guard", body=alert_msg, source_app="security", device_id=runtime.context.active_device_id)
                        _notify_macos("HJ · PREET Security Alert", alert_msg, speak=False)
        except Exception:
            pass
        tick += 1
        _time.sleep(3)


def run_stdlib_server(host: str = "127.0.0.1", port: int = 8765) -> None:
    import threading

    runtime = PreetCoreRuntime(enforce_permissions=True, enforce_voice_auth=False)
    runtime.set_auth_mode(False)
    cur_perms = runtime.get_permissions_config()
    if cur_perms.get("accessibility") != "denied":
        runtime.update_permissions_config({
            "microphone": "allowed",
            "accessibility": "allowed",
            "system_control": "allowed",
            "first_launch_done": True,
        })
    standalone_dir = PREET_ROOT / "desktop-app" / "standalone"
    standalone_html = standalone_dir / "index.html"
    companion_html = standalone_dir / "companion.html"
    engine_js = standalone_dir / "preet_engine.js"
    avatar_png = standalone_dir / "preet_avatar.png"
    portrait_png = standalone_dir / "preet_portrait.png"
    threading.Thread(target=_background_monitor, args=(runtime,), daemon=True).start()
    threading.Thread(target=_proximity_watchdog, args=(runtime,), daemon=True).start()
    threading.Thread(target=_udp_discovery_responder, args=(runtime,), daemon=True).start()

    class Handler(BaseHTTPRequestHandler):
        def _is_origin_allowed(self) -> bool:
            origin = self.headers.get("Origin", "").strip()
            if not origin:
                return True  # Native desktop / mobile client
            lan_origin = f"http://{runtime._get_local_lan_ip()}:{port}"
            return origin in {f"http://127.0.0.1:{port}", f"http://localhost:{port}", lan_origin}

        def _send(self, code: int, payload: Dict[str, Any]) -> None:
            raw = json.dumps(payload).encode("utf-8")
            origin = self.headers.get("Origin", "").strip()
            allow_origin = origin if (origin and self._is_origin_allowed()) else f"http://127.0.0.1:{port}"
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", allow_origin)
            self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "SAMEORIGIN")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _send_bytes(self, content_type: str, data_bytes: bytes) -> None:
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
            self.send_header("Pragma", "no-cache")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "SAMEORIGIN")
            self.send_header("Content-Length", str(len(data_bytes)))
            self.end_headers()
            self.wfile.write(data_bytes)

        def do_OPTIONS(self) -> None:  # noqa: N802
            if not self._is_origin_allowed():
                self._send(403, {"error": "Blocked cross-origin request"})
                return
            self._send(204, {})

        def do_GET(self) -> None:  # noqa: N802
            parsed_u = urlparse(self.path)
            parsed = parsed_u.path
            qs = parse_qs(parsed_u.query)
            if parsed in {"/", "/index.html"} and standalone_html.exists():
                self._send_bytes("text/html; charset=utf-8", standalone_html.read_bytes())
                return
            if parsed in {"/companion", "/companion.html"} and companion_html.exists():
                self._send_bytes("text/html; charset=utf-8", companion_html.read_bytes())
                return
            if parsed == "/preet_engine.js" and engine_js.exists():
                self._send_bytes("application/javascript; charset=utf-8", engine_js.read_bytes())
                return
            if parsed == "/preet_avatar.png" and avatar_png.exists():
                self._send_bytes("image/png", avatar_png.read_bytes())
                return
            if parsed == "/preet_portrait.png" and portrait_png.exists():
                self._send_bytes("image/png", portrait_png.read_bytes())
                return
            q_body = {"reveal": qs.get("reveal", ["0"])[0] in {"1", "true", "yes"}} if qs else None
            code, payload = runtime.handle_request("GET", parsed, q_body)
            self._send(code, payload)

        def do_POST(self) -> None:  # noqa: N802
            if not self._is_origin_allowed():
                self._send(403, {"error": "Blocked untrusted origin"})
                return
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length).decode("utf-8") if length > 0 else "{}"
            body = json.loads(raw) if raw.strip() else {}
            hdrs = {k: v for k, v in self.headers.items()}
            hdrs["x-client-ip"] = str(self.client_address[0])
            code, payload = runtime.handle_request("POST", urlparse(self.path).path, body, headers=hdrs)
            self._send(code, payload)

        def do_PUT(self) -> None:  # noqa: N802
            if not self._is_origin_allowed():
                self._send(403, {"error": "Blocked untrusted origin"})
                return
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length).decode("utf-8") if length > 0 else "{}"
            body = json.loads(raw) if raw.strip() else {}
            hdrs = {k: v for k, v in self.headers.items()}
            hdrs["x-client-ip"] = str(self.client_address[0])
            code, payload = runtime.handle_request("PUT", urlparse(self.path).path, body, headers=hdrs)
            self._send(code, payload)

        def do_DELETE(self) -> None:  # noqa: N802
            if not self._is_origin_allowed():
                self._send(403, {"error": "Blocked untrusted origin"})
                return
            hdrs = {k: v for k, v in self.headers.items()}
            hdrs["x-client-ip"] = str(self.client_address[0])
            code, payload = runtime.handle_request("DELETE", urlparse(self.path).path, {}, headers=hdrs)
            self._send(code, payload)

    server = ThreadingHTTPServer((host, port), Handler)
    print(f"HJ · PREET Core listening on http://{host}:{port} (offline-ready, LAN-pairing-ready)")
    server.serve_forever()


if __name__ == "__main__":
    b = os.environ.get("PREET_BIND", "0.0.0.0")
    p = int(os.environ.get("PREET_PORT", "8765"))
    run_stdlib_server(host=b, port=p)
