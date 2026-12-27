"""Task Execution Engine: strict state machine, idempotency, cancellation, and verification."""

from __future__ import annotations

import datetime as dt
import json
from typing import Any, Dict, List, Optional

from db.database import Database
from schemas.contracts import CAPABILITY_CATALOG, IntentResult, TypedAction
from services.agent_gateway.engine import AgentGateway
from services.audit_service.engine import AuditAndMemoryService
from services.auth_service.engine import AuthAndProfileService
from services.context_service.engine import ContextEngine
from services.device_service.engine import DeviceService
from services.intent_service.engine import IntentEngine
from services.planner_service.engine import PlannerEngine, PlannerError
from services.policy_service.engine import PolicyEngine


class TaskService:
    """Coordinates command lifecycle: Parse -> Plan -> Policy -> Approval -> Execute -> Verify."""

    def __init__(
        self,
        db: Database,
        auth: AuthAndProfileService,
        context: ContextEngine,
        intent_engine: IntentEngine,
        planner: PlannerEngine,
        policy: PolicyEngine,
        devices: DeviceService,
        gateway: AgentGateway,
        audit: AuditAndMemoryService,
        permissions_provider: Optional[Any] = None,
        enforce_permissions: bool = False,
        enforce_voice_auth: bool = False,
    ) -> None:
        self.db = db
        self.auth = auth
        self.context = context
        self.intent_engine = intent_engine
        self.planner = planner
        self.policy = policy
        self.devices = devices
        self.gateway = gateway
        self.audit = audit
        self.permissions_provider = permissions_provider
        self.enforce_permissions = enforce_permissions
        self.enforce_voice_auth = enforce_voice_auth
        self._last_gesture_at: float = -100.0

    GUEST_SAFE_CAPABILITIES = {
        "assistant.chat",
        "system.info",
        "device.status",
        "device.list",
        "companion.control",
        "system.assistant_shutdown",
    }

    ACCESSIBILITY_CAPABILITIES = {
        "ui.click_button",
        "ui.scroll",
        "ui.swipe",
        "ui.type_text",
        "ui.key_press",
        "ui.shortcut",
        "message.send",
        "browser.back",
        "browser.forward",
        "browser.refresh",
        "browser.paginate",
        "browser.action",
        "ui.in_app_command",
    }

    SCREEN_CAPABILITIES: set = set()

    SYSTEM_CONTROL_CAPABILITIES = {
        "app.open",
        "app.close",
        "app.switch",
        "media.play_pause",
        "media.next",
        "media.previous",
        "media.seek_forward",
        "media.seek_backward",
        "audio.get_volume",
        "audio.set_volume",
        "audio.volume_up",
        "audio.volume_down",
        "audio.mute",
        "wifi.toggle",
        "bluetooth.toggle",
        "bluetooth.connect",
        "display.brightness",
        "hotspot.open",
        "system.lock",
        "system.sleep",
        "system.restart",
        "process.stop",
    }

    def submit_command(
        self,
        raw_input: str,
        target_device_id: Optional[str] = None,
        idempotency_key: Optional[str] = None,
        voice_verified: bool = True,
        guest_mode: bool = False,
        input_source: str = "api",
    ) -> Dict[str, Any]:
        profile = self.auth.get_profile()
        if profile.get("force_halted"):
            return {
                "status": "halted",
                "state": "REJECTED",
                "result_message": "Sir, PREET is Force Halted. Resume from the bottom-right control to reactivate.",
            }
        if profile.get("is_locked"):
            raise PermissionError("PREET is locked. Unlock with owner PIN first.")
        if not voice_verified and not guest_mode:
            self.audit.log_event("security", "Rejected command due to unverified speaker voice.", severity="warning")
            return {
                "status": "rejected",
                "state": "PERMISSION_DENIED",
                "error_code": "VOICE_AUTH_FAILED",
                "result_message": "Voice did not match the Owner template. Access denied — enroll your voice or switch to Guest Mode.",
                "animation": {"expression": "concerned", "gesture": "none"},
            }

        # Idempotency check
        if idempotency_key:
            existing = self.get_task_by_idempotency(idempotency_key)
            if existing:
                return existing

        intent_res: IntentResult = self.intent_engine.parse(raw_input)

        # Cancel active tasks immediately
        if intent_res.capability == "task.cancel":
            cancelled = self.cancel_latest_active_task()
            return {
                "status": "cancelled",
                "intent": intent_res.to_dict(),
                "cancelled_task": cancelled,
                "message": "Active task cancelled." if cancelled else "No active task to cancel.",
            }

        if intent_res.needs_clarification or intent_res.capability not in CAPABILITY_CATALOG:
            return {
                "status": "clarification_needed",
                "intent": intent_res.to_dict(),
                "message": intent_res.clarification_prompt or "Clarification required.",
            }

        # Guest Mode restriction (unknown speakers / guests get read-only safe info only)
        if guest_mode and intent_res.capability not in self.GUEST_SAFE_CAPABILITIES:
            self.audit.log_event("security", f"Guest mode blocked restricted capability: {intent_res.capability}", severity="warning")
            return {
                "status": "rejected",
                "state": "PERMISSION_DENIED",
                "capability": intent_res.capability,
                "error_code": "GUEST_MODE_RESTRICTED",
                "result_message": "Guest Mode is active. Personal commands and device controls require Owner Voice authentication.",
                "animation": {"expression": "concerned", "gesture": "none"},
            }

        # Mandatory Owner Voice Auth enforcement for spoken voice commands in Owner Mode
        if self.enforce_voice_auth and not guest_mode and intent_res.capability not in self.GUEST_SAFE_CAPABILITIES:
            if input_source == "voice" and not profile.get("voice_enrolled"):
                return {
                    "status": "rejected",
                    "state": "PERMISSION_DENIED",
                    "capability": intent_res.capability,
                    "error_code": "OWNER_VOICE_REQUIRED",
                    "result_message": "Owner Voice ID is required before running personal or device commands by voice. Record your Owner Voice in Settings -> Voice & Auth or switch to Guest Mode.",
                    "animation": {"expression": "concerned", "gesture": "none"},
                }
            if input_source == "voice" and not voice_verified:
                return {
                    "status": "rejected",
                    "state": "PERMISSION_DENIED",
                    "capability": intent_res.capability,
                    "error_code": "VOICE_AUTH_FAILED",
                    "result_message": "Voice authentication failed. Only Owner voice is authorized.",
                    "animation": {"expression": "concerned", "gesture": "none"},
                }

        # App-level explicit Allow / Not Now permission gate
        if self.enforce_permissions and self.permissions_provider is not None:
            perms = self.permissions_provider()
            req_key = None
            if intent_res.capability in self.ACCESSIBILITY_CAPABILITIES:
                req_key = "accessibility"
            elif intent_res.capability in self.SYSTEM_CONTROL_CAPABILITIES:
                req_key = "system_control"
            if req_key and perms.get(req_key) != "allowed":
                return {
                    "status": "rejected",
                    "state": "PERMISSION_DENIED",
                    "capability": intent_res.capability,
                    "error_code": f"APP_PERMISSION_{req_key.upper()}_REQUIRED",
                    "result_message": f"Permission required: '{req_key}' is currently set to Not Now. Enable it in Settings -> Permissions to use this feature.",
                    "animation": {"expression": "concerned", "gesture": "none"},
                }

        resolved_device = target_device_id or self.devices.resolve_target_device(
            intent_res.target_device_hint,
            self.context.active_device_id,
        )

        try:
            action: TypedAction = self.planner.build_action(intent_res, resolved_device)
        except PlannerError as exc:
            self.audit.log_event("security", f"Blocked invalid plan: {exc}", severity="warning")
            return {"status": "rejected", "message": str(exc)}

        if idempotency_key:
            action.idempotency_key = idempotency_key

        # Persist CREATED -> VALIDATING
        self._insert_task(action, intent_res, state="VALIDATING")

        # Validate device trust (skip for Core-level info/list/goal/knowledge/diagnostics/process scan/calls)
        core_handled = {
            "assistant.chat", "assistant.save_greeting", "companion.control", "reminder.create", "reminder.list", "reminder.complete",
            "alarm.create", "alarm.list", "note.create", "note.list", "note.complete",
            "clipboard.read", "clipboard.write", "clipboard.clear",
            "dictionary.define", "workspace.matrix", "protocol.run", "network.scan",
            "timer.create", "cerebro.link", "cerebro.recall", "file.organize", "file.undo_organize",
            "system.info", "system.diagnostics", "system.cleanup_self", "system.force_halt", "system.assistant_shutdown",
            "reader.stop", "reader.continue", "reader.restart",
            "process.scan", "process.stop", "security.scan_files", "device.list", "device.disconnect",
            "knowledge.query", "goal.plan", "call.lookup", "call.dial", "call.busy_mode", "call.free_summary",
        }
        if action.capability not in core_handled and not self.devices.is_trusted_active(resolved_device):
            self._update_task_state(
                action.task_id,
                state="PERMISSION_DENIED",
                verified=False,
                message=f"Target device '{resolved_device}' is not paired/trusted.",
                error_code="DEVICE_UNTRUSTED",
            )
            self.audit.log_event("security", f"Blocked action on untrusted device {resolved_device}", severity="warning", device_id=resolved_device, task_id=action.task_id)
            return self.get_task(action.task_id) or {}

        # Policy / Approval check ("mujhse puch kr" — voice-verified owners bypass medium prompts on non-sensitive actions; high risk ALWAYS asks)
        auto_low = bool(profile.get("auto_execute_low_risk", 1))
        if action.risk == "medium" and voice_verified and profile.get("voice_enrolled"):
            pass
        elif self.policy.requires_approval(action, auto_execute_low_risk=auto_low):
            approval_id = self.policy.create_approval_request(action)
            self._update_task_state(
                action.task_id,
                state="WAITING_FOR_APPROVAL",
                approval_id=approval_id,
                message=f"Waiting for owner approval ({action.risk} risk): {action.capability} on {resolved_device}.",
            )
            return self.get_task(action.task_id) or {}

        res = self._dispatch_and_verify(action)
        return self._attach_animation_cue(res, intent_res)

    def approve_task(self, task_id: str, pin: Optional[str] = None) -> Dict[str, Any]:
        task = self.get_task(task_id)
        if not task:
            raise ValueError("Task not found.")
        if task["state"] != "WAITING_FOR_APPROVAL" or not task["approval_id"]:
            raise ValueError(f"Task is in state '{task['state']}', not awaiting approval.")

        second_factor = False
        if task["risk"] == "high":
            profile = self.auth.get_profile()
            if profile.get("has_pin"):
                second_factor = bool(pin and self.auth.verify_pin(pin))
            else:
                # Owner confirmed explicitly when no PIN configured yet
                second_factor = True

        ok, reason = self.policy.validate_and_consume_approval(
            approval_id=task["approval_id"],
            target_device_id=task["target_device_id"],
            capability=task["capability"],
            parameters=task["parameters"],
            risk=task["risk"],
            second_factor_verified=second_factor,
        )
        if not ok:
            new_state = "EXPIRED" if "expired" in reason else "REJECTED"
            self._update_task_state(task_id, state=new_state, message=f"Approval failed: {reason}", error_code=reason.upper())
            self.audit.log_event("security", f"Approval failed for {task_id}: {reason}", severity="warning", task_id=task_id)
            return self.get_task(task_id) or {}

        action = TypedAction(
            action_id=task["action_id"],
            task_id=task["task_id"],
            target_device_id=task["target_device_id"],
            capability=task["capability"],
            parameters=task["parameters"],
            risk=task["risk"],
            required_permission=task["required_permission"],
            approval_id=task["approval_id"],
            expires_at=task["expires_at"],
            idempotency_key=task["idempotency_key"],
        )
        res = self._dispatch_and_verify(action)
        pseudo_intent = IntentResult(intent=task["capability"], capability=task["capability"], parameters=task["parameters"], raw_input=task.get("raw_input", ""))
        return self._attach_animation_cue(res, pseudo_intent)

    def _attach_animation_cue(self, task_res: Dict[str, Any], intent_res: IntentResult) -> Dict[str, Any]:
        import time as _t

        if not isinstance(task_res, dict):
            return task_res
        state = str(task_res.get("state", ""))
        cap = str(task_res.get("capability", ""))
        now = _t.monotonic()
        allow_gesture = (now - self._last_gesture_at) > 12.0

        expression = "idle"
        gesture = "none"
        emotion = "calm"
        low_in = intent_res.raw_input.lower()
        if state in {"FAILED", "PERMISSION_DENIED", "REJECTED", "UNSUPPORTED"}:
            expression = "concerned"
            emotion = "concerned"
        elif state == "WAITING_FOR_APPROVAL":
            expression = "thinking"
            emotion = "attentive"
        elif state == "SUCCEEDED":
            if intent_res.parameters.get("unmatched"):
                expression = "concerned"
                emotion = "concerned"
            elif cap == "security.scan_files" and (task_res.get("result_data") or {}).get("suspicious_count", 0) > 0:
                expression = "concerned"
                emotion = "alert"
            elif cap == "assistant.chat" and any(g in low_in for g in ("namaste", "namaskar", "hello", "hi", "hey", "good morning", "morning", "good afternoon", "good evening")):
                expression = "happy"
                emotion = "warm"
                gesture = "pulse" if allow_gesture else "nod"
            elif cap == "assistant.chat" and any(g in low_in for g in ("tired", "sad", "sorry", "miss", "love")):
                expression = "happy"
                emotion = "caring"
                gesture = "nod" if allow_gesture else "none"
            elif cap in {"system.info", "knowledge.query", "goal.plan", "context.analyze"}:
                expression = "speaking"
                emotion = "focused"
                gesture = "explain" if allow_gesture else "none"
            else:
                expression = "happy"
                emotion = "happy"
                gesture = "nod" if allow_gesture else "none"

        if gesture != "none":
            self._last_gesture_at = now
        task_res["animation"] = {"expression": expression, "gesture": gesture, "emotion": emotion}
        return task_res

    def reject_task(self, task_id: str) -> Dict[str, Any]:
        task = self.get_task(task_id)
        if not task:
            raise ValueError("Task not found.")
        if task["approval_id"]:
            self.policy.reject_approval(task["approval_id"])
        self._update_task_state(task_id, state="REJECTED", message="Owner rejected the action.")
        self.audit.log_event("task", f"Owner rejected task {task_id}", task_id=task_id)
        return self.get_task(task_id) or {}

    def cancel_task(self, task_id: str) -> Dict[str, Any]:
        task = self.get_task(task_id)
        if not task:
            raise ValueError("Task not found.")
        self._update_task_state(task_id, state="CANCELLED", message="Task cancelled by owner.")
        self.audit.log_event("task", f"Task {task_id} cancelled", task_id=task_id)
        return self.get_task(task_id) or {}

    def cancel_latest_active_task(self) -> Optional[Dict[str, Any]]:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT task_id FROM tasks WHERE state IN ('CREATED','VALIDATING','WAITING_FOR_APPROVAL','QUEUED','RUNNING') ORDER BY created_at DESC LIMIT 1;"
            ).fetchone()
        if not row:
            return None
        return self.cancel_task(str(row["task_id"]))

    def _dispatch_and_verify(self, action: TypedAction) -> Dict[str, Any]:
        # Check expiry before running
        if dt.datetime.now(dt.timezone.utc) > dt.datetime.fromisoformat(action.expires_at):
            self._update_task_state(action.task_id, state="EXPIRED", message="Action expired before execution.", error_code="EXPIRED")
            return self.get_task(action.task_id) or {}

        self._update_task_state(action.task_id, state="RUNNING", message="Executing via verified agent...")
        resp = self.gateway.execute_action(action)
        self._update_task_state(action.task_id, state="VERIFYING", message="Verifying agent outcome...")

        status_map = {
            "succeeded": "SUCCEEDED",
            "failed": "FAILED",
            "unsupported": "UNSUPPORTED",
            "permission_denied": "PERMISSION_DENIED",
        }
        final_state = status_map.get(resp.status, "FAILED")
        if final_state == "SUCCEEDED" and not resp.verified:
            final_state = "FAILED"

        self._update_task_state(
            action.task_id,
            state=final_state,
            verified=resp.verified,
            message=resp.message,
            result_data=resp.data,
            error_code=resp.error_code,
        )

        # Update active context on success
        if final_state == "SUCCEEDED":
            results_paths = []
            if "results" in resp.data and isinstance(resp.data["results"], list):
                results_paths = [r.get("path", "") for r in resp.data["results"] if isinstance(r, dict) and r.get("path")]
            self.context.update(
                device_id=action.target_device_id,
                app_name=action.parameters.get("app_name"),
                selected_item=action.parameters.get("path") or (results_paths[0] if results_paths else None),
                results=results_paths or None,
                query=action.parameters.get("query"),
                task_id=action.task_id,
            )

        self.audit.log_event("task", f"{action.capability} -> {final_state}", device_id=action.target_device_id, task_id=action.task_id)
        return self.get_task(action.task_id) or {}

    def _insert_task(self, action: TypedAction, intent_res: IntentResult, state: str) -> None:
        with self.db.connect() as conn:
            conn.execute(
                """
                INSERT INTO tasks (
                    task_id, action_id, raw_input, normalized_input, corrected_from,
                    intent, capability, target_device_id, parameters_json, risk,
                    required_permission, state, idempotency_key, expires_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    action.task_id,
                    action.action_id,
                    intent_res.raw_input,
                    intent_res.normalized_input,
                    intent_res.corrected_from,
                    intent_res.intent,
                    action.capability,
                    action.target_device_id,
                    json.dumps(action.parameters),
                    action.risk,
                    action.required_permission,
                    state,
                    action.idempotency_key,
                    action.expires_at,
                ),
            )
            conn.commit()

    def _update_task_state(
        self,
        task_id: str,
        state: str,
        verified: Optional[bool] = None,
        approval_id: Optional[str] = None,
        message: Optional[str] = None,
        result_data: Optional[Dict[str, Any]] = None,
        error_code: Optional[str] = None,
    ) -> None:
        with self.db.connect() as conn:
            conn.execute(
                """
                UPDATE tasks
                SET state = ?,
                    verified = COALESCE(?, verified),
                    approval_id = COALESCE(?, approval_id),
                    result_message = COALESCE(?, result_message),
                    result_data_json = COALESCE(?, result_data_json),
                    error_code = COALESCE(?, error_code),
                    updated_at = datetime('now')
                WHERE task_id = ?;
                """,
                (
                    state,
                    None if verified is None else int(verified),
                    approval_id,
                    message,
                    None if result_data is None else json.dumps(result_data),
                    error_code,
                    task_id,
                ),
            )
            conn.commit()

    def _row_to_dict(self, row: Any) -> Dict[str, Any]:
        d = dict(row)
        d["parameters"] = json.loads(d.pop("parameters_json", "{}"))
        d["result_data"] = json.loads(d.pop("result_data_json", "{}"))
        d["verified"] = bool(d.get("verified", 0))
        return d

    def get_task(self, task_id: str) -> Optional[Dict[str, Any]]:
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM tasks WHERE task_id = ?;", (task_id,)).fetchone()
        return self._row_to_dict(row) if row else None

    def get_task_by_idempotency(self, key: str) -> Optional[Dict[str, Any]]:
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM tasks WHERE idempotency_key = ?;", (key,)).fetchone()
        return self._row_to_dict(row) if row else None

    def list_tasks(self, limit: int = 50) -> List[Dict[str, Any]]:
        with self.db.connect() as conn:
            rows = conn.execute("SELECT * FROM tasks ORDER BY created_at DESC LIMIT ?;", (limit,)).fetchall()
        return [self._row_to_dict(r) for r in rows]
