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
    cleaned_path = root / "data" / "cleaned_alarm_data.csv"
    feature_path = root / "data" / "feature_engineered_alarm_data.csv"

    if not raw_path.exists():
        generate_synthetic_alarm_data(raw_path)
    if not cleaned_path.exists():
        cleaned = clean_alarm_data(pd.read_csv(raw_path))
        cleaned.to_csv(cleaned_path, index=False)
    cleaned = pd.read_csv(cleaned_path)
    engineered = engineer_features(clean_alarm_data(cleaned))
    engineered.to_csv(feature_path, index=False)
    print(f"Feature engineered data saved to {feature_path}")
    print(engineered[["Hour", "Day_Of_Week", "Weekend", "Repeated_Alarm_Flag", "Alarm_Intelligence_Score"]].head().to_dict())
