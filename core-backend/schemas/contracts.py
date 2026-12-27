"""Typed contracts and capability registry for PREET Core (Part 5 & Part 6)."""

from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, Dict, List, Optional


TASK_TERMINAL_STATES = {
    "SUCCEEDED",
    "FAILED",
    "CANCELLED",
    "REJECTED",
    "UNSUPPORTED",
    "PERMISSION_DENIED",
    "EXPIRED",
}

ACTIVE_TASK_STATES = {
    "CREATED",
    "VALIDATING",
    "WAITING_FOR_APPROVAL",
    "QUEUED",
    "RUNNING",
    "VERIFYING",
}


def load_capability_catalog() -> Dict[str, Dict[str, Any]]:
    schema_path = Path(__file__).resolve().parents[2] / "shared" / "schemas" / "capabilities.json"
    with open(schema_path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    return data["capabilities"]


CAPABILITY_CATALOG: Dict[str, Dict[str, Any]] = load_capability_catalog()


@dataclass
class IntentResult:
    intent: str
    capability: str
    parameters: Dict[str, Any] = field(default_factory=dict)
    target_device_hint: Optional[str] = None
    confidence: float = 0.0
    needs_clarification: bool = False
    clarification_prompt: Optional[str] = None
    raw_input: str = ""
    normalized_input: str = ""
    corrected_from: Optional[str] = None
    explanation: str = ""
    wake_speaker: Optional[str] = None
    explicit_target: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class TypedAction:
    action_id: str
    task_id: str
    target_device_id: str
    capability: str
    parameters: Dict[str, Any]
    risk: str
    required_permission: str
    approval_id: Optional[str]
    expires_at: str
    idempotency_key: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class AgentResponse:
    task_id: str
    status: str  # succeeded | failed | unsupported | permission_denied
    verified: bool
    message: str
    data: Dict[str, Any] = field(default_factory=dict)
    error_code: Optional[str] = None

    @classmethod
    def from_dict(cls, payload: Dict[str, Any]) -> "AgentResponse":
        allowed = {"succeeded", "failed", "unsupported", "permission_denied"}
        status = str(payload.get("status", "failed"))
        if status not in allowed:
            raise ValueError(f"Invalid agent status: {status}")
        return cls(
            task_id=str(payload["task_id"]),
            status=status,
            verified=bool(payload.get("verified", False)),
            message=str(payload.get("message", "")),
            data=dict(payload.get("data") or {}),
            error_code=payload.get("error_code"),
        )
