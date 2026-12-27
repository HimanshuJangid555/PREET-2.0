"""Persistent Cross-Version Owner Vault (~/.preet_vault/owner_vault.json).

Survives app deletion/reinstallation across any PREET version without touching OS system folders.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, Optional


def default_vault_path() -> Path:
    env = os.environ.get("PREET_VAULT_PATH")
    if env:
        return Path(env)
    return Path.home() / ".preet_vault" / "owner_vault.json"


class PersistentVaultService:
    """Saves and restores non-secret owner identity, preferences, contacts, and voice profile across versions."""

    def __init__(self, vault_path: Optional[Path] = None) -> None:
        self.vault_path = vault_path or default_vault_path()
        self.vault_path.parent.mkdir(parents=True, exist_ok=True)

    def load(self) -> Dict[str, Any]:
        if not self.vault_path.exists():
            return {}
        try:
            data = json.loads(self.vault_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                data.setdefault("feature_toggles", {})
                data.setdefault("paired_nodes", [])
                return data
            return {}
        except Exception:
            return {}

    def save_snapshot(self, snapshot: Dict[str, Any]) -> None:
        data = self.load()
        for k, v in snapshot.items():
            if k == "feature_toggles" and isinstance(v, dict):
                merged = dict(data.get("feature_toggles") or {})
                merged.update(v)
                data["feature_toggles"] = merged
            else:
                data[k] = v
        data["vault_version"] = "0.2"
        self.vault_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
