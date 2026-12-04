import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns

from src.alarm_pipeline import (
    build_and_evaluate_model,
    get_feature_importance,
    load_model,
    resolve_project_paths,
    SEVERITY_ORDER,
)

if __name__ == "__main__":
    paths = resolve_project_paths()
    raw_path = paths["data"]
    model_path = paths["model"]
    report_path = paths["report"]
    report_dir = paths["root"] / "reports"
    report_dir.mkdir(parents=True, exist_ok=True)

    # If the model and report already exist, load them instead of retraining
    if model_path.exists() and report_path.exists():
        print("Loading saved model and report...")
        model = load_model(model_path)
        with open(report_path, "r", encoding="utf-8") as f:
            summary = json.load(f)
        labels = summary["classes"]
        matrix = summary["confusion_matrix"]

        # Feature importance
        print("\nFeature importance:")
        importance_df = get_feature_importance(model)
        importance_df["Percentage"] = (importance_df["Importance"] / importance_df["Importance"].sum() * 100).round(1)
        print(importance_df.to_string(index=False))
    else:
        print("No saved model found. Retraining...")
        result = build_and_evaluate_model(raw_path)
        summary = result["summary"]
        labels = summary["classes"]
        matrix = summary["confusion_matrix"]

    # Confusion matrix plot
    fig, ax = plt.subplots(figsize=(7, 6))
    sns.heatmap(
        np.array(matrix) if isinstance(matrix, list) else matrix,
        annot=True,
        fmt="d",
        cmap="Blues",
        xticklabels=labels,
        yticklabels=labels,
        ax=ax,
    )
    ax.set_title("Confusion Matrix")
    ax.set_xlabel("Predicted Severity")
    ax.set_ylabel("Actual Severity")
    fig.tight_layout()
    fig.savefig(report_dir / "confusion_matrix.png", dpi=150)

    print("\nClassification report:")
    report = summary.get("classification_report", summary)
    for cls in labels:
        if cls in report:
            metrics = report[cls]
            print(f"  {cls:>8s}: precision={metrics['precision']:.3f}  recall={metrics['recall']:.3f}  f1={metrics['f1-score']:.3f}  support={int(metrics['support'])}")
    if "accuracy" in report:
        print(f"\n  Accuracy: {report['accuracy']:.3f}")
    print(f"\nSaved confusion matrix to {report_dir / 'confusion_matrix.png'}")
