"""Self-Diagnostics, Recovery & Proactive Monitoring Engine."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any, Dict, List

from db.database import Database
from services.device_service.engine import DeviceService
from services.resource_service.engine import ResourceService


class ProactiveAndDiagnosticsService:
    """Monitors Core, DB, Agent binary, Disk, RAM, Battery, Devices and manages workflows."""

    def __init__(self, db: Database, devices: DeviceService, resources: ResourceService, macos_agent_bin: Path) -> None:
        self.db = db
        self.devices = devices
        self.resources = resources
        self.macos_agent_bin = macos_agent_bin

    def run_self_diagnostics(self, storage_root: Path) -> Dict[str, Any]:
        checks: List[Dict[str, Any]] = []
        recommendations: List[str] = []

        # 1. Database integrity check
        try:
            with self.db.connect() as conn:
                res = conn.execute("PRAGMA quick_check;").fetchone()
                db_ok = bool(res and res[0] == "ok")
        except Exception as exc:
            db_ok = False
            recommendations.append(f"SQLite error: {exc}")
        checks.append({"module": "sqlite_database", "healthy": db_ok, "status": "ok" if db_ok else "error"})

        # 2. Local macOS Agent check
        agent_ok = self.macos_agent_bin.exists()
        checks.append({"module": "macos_native_agent", "healthy": agent_ok, "status": "compiled" if agent_ok else "not_built"})
        if not agent_ok:
            recommendations.append("Run scripts/build/build_macos_agent.sh to compile PreetMacAgent.")

        # 3. Resource & Disk check
        snap = self.resources.snapshot(storage_root=storage_root, macos_agent_exists=agent_ok)
        free_gb = snap["storage"]["free_gb"]
        disk_ok = isinstance(free_gb, (int, float)) and free_gb >= 5.0
        checks.append({"module": "disk_storage", "healthy": disk_ok, "free_gb": free_gb})
        if not disk_ok:
            recommendations.append("Low disk space (< 5 GB free). Clean logs or large temporary files.")

        # 4. Paired devices health
        devices = self.devices.list_devices()
        paired = [d for d in devices if d["trust_state"] == "active"]
        online = [d for d in paired if d["is_online"]]
        checks.append({"module": "device_fleet", "healthy": len(online) > 0, "online": len(online), "paired": len(paired)})

        overall_healthy = all(c["healthy"] for c in checks)
        return {
            "overall_healthy": overall_healthy,
            "checks": checks,
            "recommendations": recommendations,
            "system_snapshot": snap,
        }

    def list_workflows(self) -> List[Dict[str, Any]]:
        with self.db.connect() as conn:
            rows = conn.execute("SELECT * FROM workflows ORDER BY created_at DESC;").fetchall()
        return [dict(r) for r in rows]

    def create_workflow(self, name: str, trigger_type: str, capability: str, target_device_id: str) -> Dict[str, Any]:
        wf_id = str(uuid.uuid4())
        with self.db.connect() as conn:
            conn.execute(
                """
                INSERT INTO workflows (workflow_id, name, trigger_type, capability, target_device_id, enabled)
                VALUES (?, ?, ?, ?, ?, 1);
                """,
                (wf_id, name, trigger_type, capability, target_device_id),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM workflows WHERE workflow_id = ?;", (wf_id,)).fetchone()
        return dict(row) if row else {}

    def toggle_all_workflows(self, enabled: bool) -> int:
        with self.db.connect() as conn:
            cur = conn.execute("UPDATE workflows SET enabled = ?;", (int(enabled),))
            conn.commit()
            return cur.rowcount
