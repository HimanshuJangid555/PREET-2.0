"""Planner Engine: validates IntentResult into strict allowlisted TypedAction objects."""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Optional

from schemas.contracts import CAPABILITY_CATALOG, IntentResult, TypedAction


class PlannerError(ValueError):
    """Raised when an intent cannot be safely mapped to an allowlisted capability."""


class PlannerEngine:
    """Converts IntentResult into TypedAction; rejects unknown capabilities and shell strings."""

    def build_action(
        self,
        intent: IntentResult,
        target_device_id: str,
        ttl_seconds: int = 300,
    ) -> TypedAction:
        cap = intent.capability
        if cap not in CAPABILITY_CATALOG:
            raise PlannerError(f"Rejected unknown or unallowlisted capability: {cap}")

        # Reject any unexpected shell-injection keys
        forbidden_keys = {"shell", "cmd", "command", "bash", "powershell", "eval", "exec"}
        if any(k.lower() in forbidden_keys for k in intent.parameters.keys()):
            raise PlannerError("Arbitrary shell parameters are strictly forbidden.")

        meta = CAPABILITY_CATALOG[cap]
        now = dt.datetime.now(dt.timezone.utc)
        expires = (now + dt.timedelta(seconds=ttl_seconds)).isoformat()

        return TypedAction(
            action_id=str(uuid.uuid4()),
            task_id=str(uuid.uuid4()),
            target_device_id=target_device_id,
            capability=cap,
            parameters=dict(intent.parameters),
            risk=str(meta["risk"]),
            required_permission=str(meta["permission"]),
            approval_id=None,
            expires_at=expires,
            idempotency_key=str(uuid.uuid4()),
        )
