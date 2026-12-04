import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pandas as pd

from src.alarm_pipeline import clean_alarm_data, engineer_features, generate_synthetic_alarm_data

if __name__ == "__main__":
    root = Path(__file__).resolve().parent.parent
    raw_path = root / "data" / "raw_alarm_data.csv"
    if not raw_path.exists():
        generate_synthetic_alarm_data(raw_path)
    df = clean_alarm_data(pd.read_csv(raw_path))
    df = engineer_features(df)

    df["Priority_Level"] = pd.cut(
        df["Alarm_Intelligence_Score"],
        bins=[-1, 30, 60, 80, 100],
        labels=["Low Attention", "Moderate Attention", "High Attention", "Critical Attention"],
    )

    top_risks = df.sort_values("Alarm_Intelligence_Score", ascending=False).head(10)[["Alarm_ID", "Alarm_Type", "Location", "Device_ID", "Severity", "Alarm_Intelligence_Score", "Priority_Level"]]
    print(top_risks.to_string(index=False))
