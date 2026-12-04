"""End-to-end SAGD Alarm Intelligence pipeline: Descriptive, CHB Classification, and Markov Chain."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.sagd_chattering import run_chattering_classification
from src.sagd_data import load_sagd_workbook
from src.sagd_descriptive import run_descriptive_analytics
from src.sagd_markov import run_markov_analysis


def _json_safe(obj: Any) -> Any:
    """Recursively strip non-JSON-serializable DataFrame tables when dumping summary JSON."""
    if isinstance(obj, dict):
        return {k: _json_safe(v) for k, v in obj.items() if k != "tables"}
    if isinstance(obj, list):
        return [_json_safe(v) for v in obj]
    return obj


def run_full_pipeline(workbook_path: Path | None = None) -> dict[str, Any]:
    """Execute Tasks 1, 2, and 3 on the IM009B workbook and export artifacts."""
    reports_dir = ROOT / "reports"
    tables_dir = reports_dir / "sagd_tables"
    charts_dir = reports_dir / "sagd_charts"
    models_dir = ROOT / "models"
    tables_dir.mkdir(parents=True, exist_ok=True)
    charts_dir.mkdir(parents=True, exist_ok=True)
    models_dir.mkdir(parents=True, exist_ok=True)

    print("[1/4] Loading IM009B workbook...", flush=True)
    bundle = load_sagd_workbook(workbook_path)
    print("[2/4] Running Task 1: Descriptive analytics & ISA 18.2 floods...", flush=True)
    task1 = run_descriptive_analytics(bundle.viz_df, bundle.train_df, charts_dir)
    print("[3/4] Running Task 2: Chattering classification, CV tuning & audits...", flush=True)
    task2 = run_chattering_classification(
        bundle.train_df, bundle.test_df, bundle.legacy_lr_df, models_dir, charts_dir
    )
    print("[4/4] Running Task 3: Next-alarm Markov chain analysis...", flush=True)
    task3 = run_markov_analysis(
        bundle.viz_df, bundle.markov_counts, bundle.markov_probabilities, charts_dir
    )

    # Export key analytical tables as CSV for easy inspection and reporting
    for name, df in task1["tables"].items():
        df.to_csv(tables_dir / f"task1_{name}.csv", index=False)
    for name, df in task2["tables"].items():
        df.to_csv(tables_dir / f"task2_{name}.csv", index=False)
    for name, df in task3["tables"].items():
        df.to_csv(tables_dir / f"task3_{name}.csv", index=True)

    summary = {
        "audit": bundle.audit,
        "task1_descriptive": _json_safe(task1),
        "task2_chattering": _json_safe(task2),
        "task3_markov": _json_safe(task3),
    }
    summary_path = reports_dir / "sagd_alarm_intelligence_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workbook", type=Path, default=None, help="Optional path to IM009B workbook.")
    args = parser.parse_args()
    summary = run_full_pipeline(args.workbook)

    print("SAGD Alarm Intelligence Pipeline Complete.")
    print("Audit:", json.dumps(summary["audit"], indent=2))
    print("\n--- Task 2 Test Comparison (Selected Thresholds) ---")
    for row in summary["task2_chattering"]["test_comparison"]:
        if row["setting"] in {"cv_tuned", "default_0.50", "fixed_0.50"}:
            print(
                f"{row['model']:24s} | {row['setting']:12s} | thr={row['threshold']:.2f} | "
                f"acc={row['accuracy']:.3f} | prec={row['precision']:.3f} | "
                f"rec={row['recall']:.3f} | f1={row['f1']:.3f} | auc={row['roc_auc']:.3f}"
            )
    print("\n--- Task 3 Markov Summary ---")
    print("Chronological Eval:", summary["task3_markov"]["chronological_full_plant"]["evaluation"])
    print("Evaporator Eval:", summary["task3_markov"]["chronological_evaporator_only"]["evaluation"])


if __name__ == "__main__":
    main()
