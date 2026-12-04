import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.alarm_pipeline import build_and_evaluate_model, resolve_project_paths, save_model, save_summary

if __name__ == "__main__":
    paths = resolve_project_paths()
    raw_path = paths["data"]
    model_path = paths["model"]
    report_path = paths["report"]

    if not raw_path.exists():
        from src.alarm_pipeline import generate_synthetic_alarm_data
        generate_synthetic_alarm_data(raw_path, n_rows=5000)

    result = build_and_evaluate_model(raw_path)
    save_model(result["model"], model_path)
    save_summary(result["summary"], report_path)

    print("Model training complete.")
    print(f"Saved model to {model_path}")
    print(f"Saved summary to {report_path}")
    print(result["summary"]["classification_report"])
