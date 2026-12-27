"""Policy & Approval Engine: binds approvals to exact target + capability + parameter hash."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import uuid
from typing import Any, Dict, Optional

from db.database import Database
from schemas.contracts import CAPABILITY_CATALOG, TypedAction


class PolicyEngine:
    """Enforces low/medium/high risk rules, approval expiry, and parameter integrity."""

    def __init__(self, db: Database) -> None:
        self.db = db

    @staticmethod
    def hash_parameters(parameters: Dict[str, Any]) -> str:
        canonical = json.dumps(parameters, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def requires_approval(self, action: TypedAction, auto_execute_low_risk: bool = True) -> bool:
        if action.capability not in CAPABILITY_CATALOG:
            return True
        if action.risk == "low":
            return not auto_execute_low_risk
        # Medium & High risk ALWAYS ask owner confirmation ("mujhse puch kr")
        return True

    def create_approval_request(self, action: TypedAction, ttl_seconds: int = 180) -> str:
        approval_id = str(uuid.uuid4())
        expires_at = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=ttl_seconds)).isoformat()
        params_hash = self.hash_parameters(action.parameters)
        with self.db.connect() as conn:
            conn.execute(
                """
                INSERT INTO approvals (approval_id, task_id, target_device_id, capability, parameters_hash, status, expires_at)
                VALUES (?, ?, ?, ?, ?, 'pending', ?);
                """,
                (approval_id, action.task_id, action.target_device_id, action.capability, params_hash, expires_at),
            )
            conn.commit()
        return approval_id

    def validate_and_consume_approval(
        self,
        approval_id: str,
        target_device_id: str,
        capability: str,
        parameters: Dict[str, Any],
        risk: str,
        second_factor_verified: bool = False,
    ) -> tuple[bool, str]:
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM approvals WHERE approval_id = ?;", (approval_id,)).fetchone()
            if not row:
                return False, "approval_not_found"
            if row["status"] != "pending":
                return False, f"approval_already_{row['status']}"
            expires = dt.datetime.fromisoformat(row["expires_at"])
            if dt.datetime.now(dt.timezone.utc) > expires:
                conn.execute("UPDATE approvals SET status = 'expired' WHERE approval_id = ?;", (approval_id,))
                conn.commit()
                return False, "approval_expired"
            if row["target_device_id"] != target_device_id or row["capability"] != capability:
                conn.execute("UPDATE approvals SET status = 'invalidated' WHERE approval_id = ?;", (approval_id,))
                conn.commit()
                return False, "approval_target_mismatch"
            if row["parameters_hash"] != self.hash_parameters(parameters):
                conn.execute("UPDATE approvals SET status = 'invalidated' WHERE approval_id = ?;", (approval_id,))
                conn.commit()
                return False, "approval_parameters_altered"
            if risk == "high" and not second_factor_verified:
                return False, "second_factor_required_for_high_risk"

            conn.execute(
                "UPDATE approvals SET status = 'approved', second_factor_verified = ? WHERE approval_id = ?;",
                (int(second_factor_verified), approval_id),
            )
            conn.commit()
        return True, "approved"

    def reject_approval(self, approval_id: str) -> None:
        with self.db.connect() as conn:
            conn.execute("UPDATE approvals SET status = 'rejected' WHERE approval_id = ?;", (approval_id,))
            conn.commit()
