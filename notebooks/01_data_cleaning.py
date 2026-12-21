import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pandas as pd

from src.alarm_pipeline import clean_alarm_data_with_report, generate_synthetic_alarm_data

if __name__ == "__main__":
    import json

    root = Path(__file__).resolve().parent.parent
    raw_path = root / "data" / "raw_alarm_data.csv"
    output_path = root / "data" / "cleaned_alarm_data.csv"
    report_path = root / "reports" / "data_cleaning_report.json"
    if not raw_path.exists():
        generate_synthetic_alarm_data(raw_path)
    df = pd.read_csv(raw_path)
    cleaned, report = clean_alarm_data_with_report(df)
    cleaned.to_csv(output_path, index=False)
    report["source_file"] = raw_path.name
    report["output_file"] = output_path.name
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Cleaned data saved to {output_path}")
    print("Cleaning report:", json.dumps(report, indent=2))
    print("Remaining nulls:", cleaned.isna().sum().to_dict())
