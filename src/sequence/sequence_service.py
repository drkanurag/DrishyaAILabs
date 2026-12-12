"""Shared versioned Markov sequence inference service for API and dashboards."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd

DEFAULT_ARTIFACT_PATH = Path(__file__).resolve().parents[2] / "models" / "registry" / "markov_sequence_v2.json"
LEGACY_ARTIFACT_PATH = Path(__file__).resolve().parents[2] / "models" / "next_alarm_markov.json"


class SequenceModelService:
    """Loads a single versioned Markov artifact for consistent API & UI predictions."""

    def __init__(self, artifact_path: Path | str | None = None) -> None:
        self.artifact_path = Path(artifact_path) if artifact_path else DEFAULT_ARTIFACT_PATH
        self.artifact: dict[str, Any] = self._load()

    def _load(self) -> dict[str, Any]:
        if self.artifact_path.exists():
            return json.loads(self.artifact_path.read_text(encoding="utf-8"))
        if LEGACY_ARTIFACT_PATH.exists():
            legacy = json.loads(LEGACY_ARTIFACT_PATH.read_text(encoding="utf-8"))
            probs = legacy.get("probability_matrix", {})
            return {
                "model_name": "drishya_markov_sequence",
                "model_version": "1.0.0-legacy-fallback",
                "states": list(probs.keys()),
                "plant_probability_matrix": probs,
                "asset_models": {},
                "plant_transitions": legacy.get("transitions", 0),
            }
        raise FileNotFoundError(f"No Markov artifact found at {self.artifact_path} or {LEGACY_ARTIFACT_PATH}")

    def predict_next(
        self,
        current_alarm_type: str,
        asset_id: str | None = None,
        top_k: int = 3,
    ) -> dict[str, Any]:
        asset_models = self.artifact.get("asset_models", {})
        used_scope = "plant_fallback"
        if asset_id and asset_id in asset_models:
            matrix_dict = asset_models[asset_id]["probability_matrix"]
            used_scope = f"asset:{asset_id}"
            sample_count = asset_models[asset_id].get("transitions", 0)
        else:
            matrix_dict = self.artifact.get("plant_probability_matrix", {})
            sample_count = self.artifact.get("plant_transitions", 0)

        mat = pd.DataFrame.from_dict(matrix_dict, orient="index")
        if current_alarm_type not in mat.index:
            raise ValueError(f"Unsupported alarm_type '{current_alarm_type}'. Valid: {list(mat.index)}")

        row = mat.loc[current_alarm_type].sort_values(ascending=False)
        non_self = row.drop(labels=[current_alarm_type], errors="ignore")
        top_predictions = [
            {"alarm_type": str(k), "probability": round(float(v), 4)}
            for k, v in row.head(top_k).items()
        ]
        switch_predictions = [
            {"alarm_type": str(k), "probability": round(float(v), 4)}
            for k, v in non_self.head(top_k).items()
        ]
        return {
            "current_alarm_type": current_alarm_type,
            "scope_used": used_scope,
            "training_transitions": int(sample_count),
            "model_version": self.artifact.get("model_version", "unknown"),
            "predicted_next_alarm_type": str(row.index[0]),
            "confidence": round(float(row.iloc[0]), 4),
            "top_k": top_predictions,
            "switch_candidates": switch_predictions,
            "limitations": "First-order Markov transitions reflect historical category sequence only; verify process context before acting.",
        }
