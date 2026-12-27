"""Goal Mode & Multi-Agent Orchestrator (Master Agent + Specialized Agents)."""

from __future__ import annotations

import json
import shutil
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from db.database import Database
from services.knowledge_service.engine import KnowledgeBrainService
from services.proactive_service.engine import ProactiveAndDiagnosticsService
from services.resource_service.engine import ResourceService

SPECIALIZED_AGENTS = [
    "SystemAgent",
    "DeviceAgent",
    "FileAgent",
    "CodingAgent",
    "CybersecurityAgent",
    "ResearchAgent",
    "ProductivityAgent",
]


class GoalAndMultiAgentOrchestrator:
    """Decomposes high-level user goals into safe, inspectable multi-agent workflows."""

    def __init__(
        self,
        db: Database,
        resources: ResourceService,
        diagnostics: ProactiveAndDiagnosticsService,
        knowledge: KnowledgeBrainService,
        storage_root: Path,
    ) -> None:
        self.db = db
        self.resources = resources
        self.diagnostics = diagnostics
        self.knowledge = knowledge
        self.storage_root = storage_root

    def _audit_dev_tools(self) -> Dict[str, Any]:
        tools = ["python3", "git", "swift", "swiftc", "node", "npm", "cargo", "rustc", "nmap", "code"]
        installed = {t: shutil.which(t) is not None for t in tools}
        missing = [t for t, ok in installed.items() if not ok]
        return {"installed": installed, "missing": missing}

    def create_goal_plan(self, raw_request: str) -> Dict[str, Any]:
        low = raw_request.lower()
        goal_id = str(uuid.uuid4())
        steps: List[Dict[str, Any]] = []
        assigned: List[str] = []
        title = raw_request.strip()[:80]

        if any(k in low for k in ("development", "dev", "cybersecurity", "internship", "ready", "setup", "prepare")):
            assigned = ["SystemAgent", "CodingAgent", "CybersecurityAgent", "FileAgent"]
            snap = self.resources.snapshot(self.storage_root)
            tools = self._audit_dev_tools()
            steps = [
                {
                    "step": 1,
                    "agent": "SystemAgent",
                    "action": "Audit hardware, RAM, CPU, and free disk space",
                    "status": "completed",
                    "requires_approval": False,
                    "result": {
                        "ram_available_gb": snap["memory"].get("available_gb"),
                        "disk_free_gb": snap["storage"].get("free_gb"),
                        "cpu_cores": snap["processor"].get("cores_logical"),
                    },
                },
                {
                    "step": 2,
                    "agent": "CodingAgent",
                    "action": "Scan installed vs missing development & security tools",
                    "status": "completed",
                    "requires_approval": False,
                    "result": tools,
                },
                {
                    "step": 3,
                    "agent": "CybersecurityAgent",
                    "action": "Prepare safe lab / workspace checklist (authorized environments only)",
                    "status": "waiting_approval",
                    "requires_approval": True,
                    "result": {"missing_tools": tools["missing"]},
                },
            ]
            title = "Development & Learning Environment Readiness Plan"
        elif any(k in low for k in ("slow", "health", "troubleshoot", "diag", "check")):
            assigned = ["SystemAgent", "DeviceAgent"]
            diag = self.diagnostics.run_self_diagnostics(self.storage_root)
            steps = [
                {
                    "step": 1,
                    "agent": "SystemAgent",
                    "action": "Run full system health & self-diagnostics",
                    "status": "completed",
                    "requires_approval": False,
                    "result": diag,
                }
            ]
            title = "System Health & Troubleshooting Report"
        else:
            assigned = ["ResearchAgent", "FileAgent", "ProductivityAgent"]
            kb = self.knowledge.query(raw_request)
            steps = [
                {
                    "step": 1,
                    "agent": "FileAgent",
                    "action": "Search approved personal knowledge base for context",
                    "status": "completed",
                    "requires_approval": False,
                    "result": kb,
                },
                {
                    "step": 2,
                    "agent": "ProductivityAgent",
                    "action": "Review plan and wait for owner instruction or approval",
                    "status": "waiting_approval",
                    "requires_approval": True,
                    "result": {"note": "Ready for next step or mid-goal redirect."},
                },
            ]

        status = "WAITING_APPROVAL" if any(s["status"] == "waiting_approval" for s in steps) else "COMPLETED"
        evaluation = {
            "master_agent": "PREET Master Agent",
            "assigned_agents": assigned,
            "completed_steps": sum(1 for s in steps if s["status"] == "completed"),
            "total_steps": len(steps),
        }

        with self.db.connect() as conn:
            conn.execute(
                """
                INSERT INTO goals (goal_id, title, raw_request, status, steps_json, assigned_agents_json, evaluation_json)
                VALUES (?, ?, ?, ?, ?, ?, ?);
                """,
                (goal_id, title, raw_request, status, json.dumps(steps), json.dumps(assigned), json.dumps(evaluation)),
            )
            conn.commit()
        return self.get_goal(goal_id) or {}

    def interrupt_and_redirect(self, goal_id: str, instruction: str) -> Dict[str, Any]:
        """Supports mid-goal interruption (e.g. 'abhi rok do aur pehle storage check karo')."""
        goal = self.get_goal(goal_id)
        if not goal:
            raise ValueError("Goal not found.")
        steps = list(goal["steps"])
        for s in steps:
            if s["status"] == "waiting_approval":
                s["status"] = "paused"

        snap = self.resources.snapshot(self.storage_root)
        steps.append(
            {
                "step": len(steps) + 1,
                "agent": "SystemAgent",
                "action": f"Mid-goal redirect: {instruction}",
                "status": "completed",
                "requires_approval": False,
                "result": {
                    "storage": snap["storage"],
                    "memory": snap["memory"],
                },
            }
        )
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE goals SET status = 'PAUSED_WITH_REDIRECT', steps_json = ?, updated_at = datetime('now') WHERE goal_id = ?;",
                (json.dumps(steps), goal_id),
            )
            conn.commit()
        return self.get_goal(goal_id) or {}

    def get_goal(self, goal_id: str) -> Optional[Dict[str, Any]]:
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM goals WHERE goal_id = ?;", (goal_id,)).fetchone()
        if not row:
            return None
        d = dict(row)
        d["steps"] = json.loads(d.pop("steps_json", "[]"))
        d["assigned_agents"] = json.loads(d.pop("assigned_agents_json", "[]"))
        d["evaluation"] = json.loads(d.pop("evaluation_json", "{}"))
        return d

    def list_goals(self) -> List[Dict[str, Any]]:
        with self.db.connect() as conn:
            rows = conn.execute("SELECT * FROM goals ORDER BY created_at DESC LIMIT 30;").fetchall()
        out = []
        for row in rows:
            d = dict(row)
            d["steps"] = json.loads(d.pop("steps_json", "[]"))
            d["assigned_agents"] = json.loads(d.pop("assigned_agents_json", "[]"))
            d["evaluation"] = json.loads(d.pop("evaluation_json", "{}"))
            out.append(d)
        return out
