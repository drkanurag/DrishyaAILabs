"""Build the alarm-type and next-alarm artifacts from the supplied workbook."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import joblib

from src.alarm_type_pipeline import build_alarm_type_model, save_alarm_type_summary
from src.sequence_pipeline import load_markov_matrix, save_markov_matrix


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workbook", type=Path, default=ROOT / "data" / "IM009B-XLS-ENG.xlsx")
    arguments = parser.parse_args()
    if not arguments.workbook.exists():
        raise FileNotFoundError(f"Workbook not found: {arguments.workbook}")
    model_result = build_alarm_type_model(arguments.workbook)
    joblib.dump(model_result["model"], ROOT / "models" / "alarm_type_model.joblib")
    save_alarm_type_summary(model_result["summary"], ROOT / "reports" / "alarm_type_model_summary.json")
    matrix = load_markov_matrix(arguments.workbook)
    save_markov_matrix(matrix, ROOT / "models" / "next_alarm_markov.json")
    print("Supporting workbook artifacts built.")
    print(f"Alarm-type hold-out accuracy: {model_result['summary']['evaluation']['accuracy']:.3f}")
    print(f"Markov rows validated: {len(matrix['alarm_types'])}")


if __name__ == "__main__":
    main()
