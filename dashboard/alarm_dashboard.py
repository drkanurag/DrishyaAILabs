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
    if not raw_path.exists():
        generate_synthetic_alarm_data(raw_path)

    df = clean_alarm_data(pd.read_csv(raw_path))
    fig, axes = plt.subplots(2, 2, figsize=(12, 9))
    sns.countplot(data=df, x="Severity", order=["Low", "Medium", "High", "Critical"], ax=axes[0, 0])
    axes[0, 0].set_title("Severity Distribution")

    df["Timestamp"] = pd.to_datetime(df["Timestamp"])
    hourly = df.groupby(df["Timestamp"].dt.hour)["Alarm_ID"].count()
    hourly.plot(kind="bar", ax=axes[0, 1], color="steelblue")
    axes[0, 1].set_title("Alarms by Hour")

    sns.boxplot(data=df, x="Severity", y="Duration_Minutes", order=["Low", "Medium", "High", "Critical"], ax=axes[1, 0])
    axes[1, 0].set_title("Duration by Severity")

    sns.boxplot(data=df, x="Severity", y="Response_Time_Minutes", order=["Low", "Medium", "High", "Critical"], ax=axes[1, 1])
    axes[1, 1].set_title("Response Time by Severity")

    fig.tight_layout()
    output_path = root / "dashboard" / "alarm_dashboard_summary.png"
    fig.savefig(output_path, dpi=200)
    print(f"Dashboard summary saved to {output_path}")
