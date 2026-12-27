"""Optional local LLM planner interface (llama.cpp GGUF). Never bundled or auto-downloaded."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Optional

from schemas.contracts import CAPABILITY_CATALOG, IntentResult


class OptionalLlamaPlanner:
    """Strictly validates optional GGUF model JSON proposals; never grants shell access."""

    def __init__(self, model_path: Optional[Path] = None) -> None:
        self.model_path = model_path
        self.loaded = False

    def is_available(self) -> bool:
        return bool(self.model_path and self.model_path.exists())

    def parse_strict_json_proposal(self, raw_model_output: str, raw_input: str) -> Optional[IntentResult]:
        """Accepts ONLY strict JSON matching an allowlisted capability; rejects everything else."""
        try:
            data: Dict[str, Any] = json.loads(raw_model_output)
        except json.JSONDecodeError:
            return None

        allowed_top_keys = {"capability", "parameters", "target_device_hint", "explanation"}
        if not set(data.keys()).issubset(allowed_top_keys):
            return None

        cap = str(data.get("capability", ""))
        if cap not in CAPABILITY_CATALOG:
            return None

        params = data.get("parameters") or {}
        if not isinstance(params, dict):
            return None

        return IntentResult(
            intent=cap,
            capability=cap,
            parameters=params,
            target_device_hint=data.get("target_device_hint"),
            confidence=0.78,
            raw_input=raw_input,
            normalized_input=raw_input.lower().strip(),
            explanation=str(data.get("explanation", "Proposed by optional local GGUF planner.")),
        )
