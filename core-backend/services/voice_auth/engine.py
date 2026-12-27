"""Local Speaker Identity Enrollment & Verification Service.

Stores acoustic feature vectors (no raw audio recordings retained) and compares
incoming speech features against the enrolled owner template.
"""

from __future__ import annotations

import json
import math
from typing import Any, Dict, List, Tuple

from db.database import Database


class VoiceAuthService:
    """Enrolls owner voice samples and verifies speaker similarity."""

    def __init__(self, db: Database) -> None:
        self.db = db

    @staticmethod
    def cosine_similarity(a: List[float], b: List[float]) -> float:
        if not a or not b or len(a) != len(b):
            return 0.0
        dot = sum(x * y for x, y in zip(a, b))
        na = math.sqrt(sum(x * x for x in a))
        nb = math.sqrt(sum(y * y for y in b))
        if na == 0.0 or nb == 0.0:
            return 0.0
        return dot / (na * nb)

    def is_enrolled(self) -> bool:
        with self.db.connect() as conn:
            row = conn.execute("SELECT sample_count FROM voice_templates WHERE owner_id = 1;").fetchone()
        return bool(row and int(row["sample_count"]) > 0)

    def enroll(self, samples: List[List[float]]) -> Dict[str, Any]:
        valid = [s for s in samples if isinstance(s, list) and len(s) >= 4]
        if not valid:
            raise ValueError("Provide at least one valid acoustic feature sample.")
        dim = len(valid[0])
        centroid = [round(sum(s[i] for s in valid if len(s) == dim) / len(valid), 6) for i in range(dim)]
        with self.db.connect() as conn:
            conn.execute(
                """
                INSERT INTO voice_templates (template_id, owner_id, features_json, sample_count, updated_at)
                VALUES ('owner-1', 1, ?, ?, datetime('now'))
                ON CONFLICT(template_id) DO UPDATE SET
                    features_json = excluded.features_json,
                    sample_count = excluded.sample_count,
                    updated_at = datetime('now');
                """,
                (json.dumps(centroid), len(valid)),
            )
            conn.execute("UPDATE owner_profile SET voice_enrolled = 1, updated_at = datetime('now') WHERE id = 1;")
            conn.commit()
        return {"enrolled": True, "sample_count": len(valid), "dimensions": dim}

    def delete_template(self) -> None:
        with self.db.connect() as conn:
            conn.execute("DELETE FROM voice_templates WHERE owner_id = 1;")
            conn.execute("UPDATE owner_profile SET voice_enrolled = 0, updated_at = datetime('now') WHERE id = 1;")
            conn.commit()

    def verify(self, probe: List[float], threshold: float = 0.90) -> Tuple[bool, float]:
        with self.db.connect() as conn:
            row = conn.execute("SELECT features_json FROM voice_templates WHERE owner_id = 1;").fetchone()
        if not row:
            return False, 0.0
        if not probe or not isinstance(probe, list):
            return False, 0.0
        template = json.loads(row["features_json"])
        if len(template) != len(probe):
            return False, 0.0
        cos = self.cosine_similarity(template, probe)
        # Combine cosine angle with normalized L2 proximity so louder/softer friends don't spoof easily
        sq_dist = sum((a - b) ** 2 for a, b in zip(template, probe)) / max(1, len(template))
        l2_prox = max(0.0, 1.0 - math.sqrt(sq_dist))
        score = 0.65 * cos + 0.35 * l2_prox
        return score >= threshold, round(score, 4)
