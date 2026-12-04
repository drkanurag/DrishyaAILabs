import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.alarm_pipeline import generate_synthetic_alarm_data

if __name__ == "__main__":
    root = Path(__file__).resolve().parent.parent
    data_path = root / "data" / "raw_alarm_data.csv"
    generate_synthetic_alarm_data(output_path=data_path, n_rows=5000)
    print(f"Synthetic alarm data saved to {data_path}")
