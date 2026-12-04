"""Train a severity-level model on the supplied IM009B workbook."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import joblib
import matplotlib.pyplot as plt
import numpy as np
import seaborn as sns

from src.external_alarm_pipeline import build_external_severity_model, save_external_summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workbook", type=Path, default=ROOT / "data" / "IM009B-XLS-ENG.xlsx", help="Path to the supplied IM009B workbook.")
    arguments = parser.parse_args()
    if not arguments.workbook.exists():
        raise FileNotFoundError(f"Workbook not found: {arguments.workbook}")
    result = build_external_severity_model(arguments.workbook)
    models_dir, reports_dir = ROOT / "models", ROOT / "reports"
    models_dir.mkdir(exist_ok=True)
    reports_dir.mkdir(exist_ok=True)
    joblib.dump(result["model"], models_dir / "external_severity_model.joblib")
    result["events"].to_csv(ROOT / "data" / "external_alarm_events.csv", index=False)
    save_external_summary(result["summary"], reports_dir / "external_model_summary.json")
    matrix = np.array(result["summary"]["evaluation"]["confusion_matrix"])
    figure, axis = plt.subplots(figsize=(7, 6))
    sns.heatmap(matrix, annot=True, fmt="d", cmap="Blues", xticklabels=result["labels"], yticklabels=result["labels"], ax=axis)
    axis.set_title("External workbook severity-level model\nChronological hold-out")
    axis.set_xlabel("Predicted severity level")
    axis.set_ylabel("Observed severity level")
    figure.tight_layout()
    figure.savefig(reports_dir / "external_confusion_matrix.png", dpi=150)
    plt.close(figure)
    metrics = result["summary"]["evaluation"]
    print("External workbook training complete.")
    print(f"Rows: {result['summary']['source']['rows']:,}")
    print(f"Chronological test rows: {metrics['test_rows']:,}")
    print(f"Accuracy: {metrics['accuracy']:.3f}")
    print(f"Balanced accuracy: {metrics['balanced_accuracy']:.3f}")
    print(f"Macro F1: {metrics['macro_f1']:.3f}")
    print(f"Unseen tag rate in test: {metrics['test_unseen_tag_rate']:.1%}")


if __name__ == "__main__":
    main()
