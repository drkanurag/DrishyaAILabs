import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import matplotlib.pyplot as plt
import pandas as pd
import seaborn as sns

from src.alarm_pipeline import clean_alarm_data, generate_synthetic_alarm_data

if __name__ == "__main__":
    root = Path(__file__).resolve().parent.parent
    raw_path = root / "data" / "raw_alarm_data.csv"
    cleaned_path = root / "data" / "cleaned_alarm_data.csv"
    visuals_path = root / "reports"
    visuals_path.mkdir(parents=True, exist_ok=True)

    if not raw_path.exists():
        generate_synthetic_alarm_data(raw_path)
    if not cleaned_path.exists():
        df = pd.read_csv(raw_path)
        cleaned = clean_alarm_data(df)
        cleaned.to_csv(cleaned_path, index=False)
    else:
        cleaned = pd.read_csv(cleaned_path)

    cleaned["Timestamp"] = pd.to_datetime(cleaned["Timestamp"])
    severity_order = ["Low", "Medium", "High", "Critical"]
    severity_counts = cleaned["Severity"].value_counts().reindex(severity_order, fill_value=0)
    fig, ax = plt.subplots(figsize=(8, 5))
    sns.barplot(x=severity_counts.index, y=severity_counts.values, hue=severity_counts.index, palette="Set2", ax=ax, legend=False)
    ax.set_title("Alarm Severity Distribution")
    ax.set_xlabel("Severity")
    ax.set_ylabel("Count")
    fig.tight_layout()
    fig.savefig(visuals_path / "severity_distribution.png", dpi=150)

    hourly = cleaned.groupby(cleaned["Timestamp"].dt.hour)["Alarm_ID"].count()
    fig, ax = plt.subplots(figsize=(10, 5))
    hourly.plot(kind="bar", ax=ax, color="steelblue")
    ax.set_title("Alarm Frequency by Hour")
    ax.set_xlabel("Hour")
    ax.set_ylabel("Count")
    fig.tight_layout()
    fig.savefig(visuals_path / "alarm_frequency_by_hour.png", dpi=150)

    print("EDA visuals saved to", visuals_path)
