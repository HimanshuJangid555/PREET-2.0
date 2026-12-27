"""Evaluation Engine: verifies intent accuracy, device routing, and actual execution outcomes."""

from __future__ import annotations

from typing import Any, Dict


class EvaluationEngine:
    """Checks whether PREET understood correctly, picked the right device, and verified the real outcome."""

    def evaluate_task(self, task: Dict[str, Any]) -> Dict[str, Any]:
        state = str(task.get("state", ""))
        verified = bool(task.get("verified", False))
        capability = str(task.get("capability", ""))
        device_id = str(task.get("target_device_id", ""))

        checks = {
            "intent_mapped": capability != "" and capability != "unknown",
            "target_device_resolved": bool(device_id) and not device_id.startswith("unpaired-"),
            "agent_verified": verified,
            "completed": state == "SUCCEEDED",
            "incomplete_or_blocked": state in {"WAITING_FOR_APPROVAL", "FAILED", "CANCELLED", "REJECTED", "UNSUPPORTED", "PERMISSION_DENIED", "EXPIRED"},
        }
        score = sum(1 for k in ("intent_mapped", "target_device_resolved", "agent_verified", "completed") if checks[k]) / 4.0
        return {
            "task_id": task.get("task_id"),
            "state": state,
            "quality_score": score,
            "checks": checks,
        }
