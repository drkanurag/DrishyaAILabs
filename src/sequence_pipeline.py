"""Validated reader for the workbook's published next-alarm Markov matrix."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd

MARKOV_SHEET = "Markov Matrix for next alarm "


def load_markov_matrix(workbook_path: str | Path) -> dict[str, Any]:
    raw = pd.read_excel(Path(workbook_path), sheet_name=MARKOV_SHEET, header=None)
    alarm_types = raw.iloc[12, 2:7].astype(str).tolist()
    count_rows = raw.iloc[13:18, 1:7].copy()
    probability_rows = raw.iloc[25:30, 1:7].copy()
    count_rows.columns = ["Current"] + alarm_types
    probability_rows.columns = ["Current"] + alarm_types
    counts = count_rows.set_index("Current").apply(pd.to_numeric, errors="raise")
    counts.index = counts.index.astype(str).str.strip()
    probabilities = probability_rows.set_index("Current").apply(pd.to_numeric, errors="raise")
    probabilities.index = probabilities.index.astype(str).str.strip()
    alarm_types = [s.strip() for s in alarm_types]
    counts.columns = alarm_types
    probabilities.columns = alarm_types
    from src.sagd_data import validate_markov_matrices

    counts, probabilities = validate_markov_matrices(counts, probabilities, alarm_types)
    return {
        "source": {"workbook": Path(workbook_path).name, "sheet": MARKOV_SHEET},
        "alarm_types": alarm_types,
        "transition_counts": {row: {column: int(value) for column, value in values.items()} for row, values in counts.iterrows()},
        "transition_probabilities": {row: {column: round(float(value), 8) for column, value in values.items()} for row, values in probabilities.iterrows()},
        "validation": {"row_stochastic": True, "total_observed_transitions": int(counts.to_numpy().sum())},
    }


def predict_next_alarm_type(matrix: dict[str, Any], current_alarm_type: str, top_k: int = 3) -> list[dict[str, float | str]]:
    if current_alarm_type not in matrix["transition_probabilities"]:
        raise ValueError(f"Unknown alarm type: {current_alarm_type}")
    scores = matrix["transition_probabilities"][current_alarm_type]
    return [{"alarm_type": name, "probability": probability} for name, probability in sorted(scores.items(), key=lambda item: item[1], reverse=True)[:top_k]]


def save_markov_matrix(matrix: dict[str, Any], output_path: str | Path) -> None:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(matrix, indent=2), encoding="utf-8")
