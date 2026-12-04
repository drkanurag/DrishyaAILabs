import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pandas as pd

from src.alarm_pipeline import clean_alarm_data, generate_synthetic_alarm_data

if __name__ == "__main__":
    root = Path(__file__).resolve().parent.parent
    raw_path = root / "data" / "raw_alarm_data.csv"
    output_path = root / "data" / "cleaned_alarm_data.csv"
    if not raw_path.exists():
        generate_synthetic_alarm_data(raw_path)
    df = pd.read_csv(raw_path)
    cleaned = clean_alarm_data(df)
    cleaned.to_csv(output_path, index=False)
    print(f"Cleaned data saved to {output_path}")
    print(cleaned.isna().sum().to_dict())
