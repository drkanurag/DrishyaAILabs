"""Streamlit dashboard for the model trained on the supplied IM009B workbook."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pandas as pd
import plotly.express as px
import streamlit as st

from src.external_alarm_pipeline import predict_external_severity
from src.model_loader import load_verified_joblib

EVENTS_PATH = ROOT / "data" / "external_alarm_events.csv"
MODEL_PATH = ROOT / "models" / "registry" / "external_severity_model.joblib"
SUMMARY_PATH = ROOT / "reports" / "external_model_summary.json"

st.set_page_config(page_title="Alarm Intelligence | IM009B", page_icon="🚨", layout="wide")
st.title("Alarm Intelligence — supplied-workbook model")
st.caption("Severity labels are kept exactly as Level_1 through Level_4 because the workbook does not document their urgency ordering.")

if not all(path.exists() for path in [EVENTS_PATH, MODEL_PATH, SUMMARY_PATH]):
    st.error("External model artifacts are missing. Run `python notebooks/07_external_dataset_training.py` first.")
    st.stop()


@st.cache_data(show_spinner=False)
def load_events(path: str, modified: float) -> pd.DataFrame:
    del modified
    events = pd.read_csv(path, parse_dates=["Timestamp"])
    return events.dropna(subset=["Timestamp"])


@st.cache_resource(show_spinner=False)
def load_model(path: str, modified: float):
    del modified
    return load_verified_joblib(path)


@st.cache_data(show_spinner=False)
def load_summary(path: str, modified: float) -> dict:
    del modified
    with open(path, encoding="utf-8") as file:
        return json.load(file)


events = load_events(str(EVENTS_PATH), EVENTS_PATH.stat().st_mtime)
model = load_model(str(MODEL_PATH), MODEL_PATH.stat().st_mtime)
summary = load_summary(str(SUMMARY_PATH), SUMMARY_PATH.stat().st_mtime)
labels = summary["target"]["labels"]

with st.sidebar:
    st.header("Filters")
    min_date, max_date = events["Timestamp"].dt.date.min(), events["Timestamp"].dt.date.max()
    date_range = st.date_input("Event date", value=(min_date, max_date), min_value=min_date, max_value=max_date)
    selected_groups = st.multiselect("Alarm group", sorted(events["Alarm_Group"].unique()), default=sorted(events["Alarm_Group"].unique()))
    selected_types = st.multiselect("Alarm type", sorted(events["Alarm_Type"].unique()), default=sorted(events["Alarm_Type"].unique()))

filtered = events.copy()
if len(date_range) == 2:
    start, end = pd.Timestamp(date_range[0]), pd.Timestamp(date_range[1]) + pd.Timedelta(days=1)
    filtered = filtered[(filtered["Timestamp"] >= start) & (filtered["Timestamp"] < end)]
filtered = filtered[filtered["Alarm_Group"].isin(selected_groups) & filtered["Alarm_Type"].isin(selected_types)]

metrics = summary["evaluation"]
columns = st.columns(4)
columns[0].metric("Filtered events", f"{len(filtered):,}")
columns[1].metric("Chronological accuracy", f"{metrics['accuracy']:.1%}")
columns[2].metric("Balanced accuracy", f"{metrics['balanced_accuracy']:.1%}")
columns[3].metric("Macro F1", f"{metrics['macro_f1']:.1%}")

left, right = st.columns(2)
with left:
    counts = filtered["Severity_Level"].value_counts().reindex(labels, fill_value=0).reset_index()
    counts.columns = ["Severity level", "Events"]
    st.plotly_chart(px.bar(counts, x="Severity level", y="Events", color="Severity level", title="Observed severity levels"), use_container_width=True)
with right:
    trend = filtered.set_index("Timestamp").resample("W").size().rename("Events").reset_index()
    st.plotly_chart(px.line(trend, x="Timestamp", y="Events", title="Weekly alarm volume"), use_container_width=True)

st.subheader("Predict severity level")
st.caption("Predictions use event-time fields only: tag, alarm group, alarm type and timestamp.")
with st.form("external_prediction"):
    input_columns = st.columns(2)
    with input_columns[0]:
        tag = st.selectbox("Tag name", sorted(events["TagName"].unique()))
        group = st.selectbox("Alarm group", sorted(events["Alarm_Group"].unique()))
    with input_columns[1]:
        alarm_type = st.selectbox("Alarm type", sorted(events["Alarm_Type"].unique()))
        date = st.date_input("Alarm date", value=max_date)
        hour = st.selectbox("Hour", list(range(24)), index=12)
    submitted = st.form_submit_button("Predict")

if submitted:
    result = predict_external_severity(model, {"Timestamp": pd.Timestamp(date).replace(hour=hour), "TagName": tag, "Alarm_Group": group, "Alarm_Type": alarm_type})
    st.success(f"Predicted source label: {result['prediction']}")
    probabilities = pd.DataFrame({"Severity level": list(result["probabilities"]), "Probability (%)": list(result["probabilities"].values())})
    st.plotly_chart(px.bar(probabilities, x="Severity level", y="Probability (%)", text="Probability (%)", title="Prediction probabilities"), use_container_width=True)

st.subheader("Evaluation caveat")
level_4 = metrics["classification_report"].get("Level_4", {})
st.info(
    f"Level_4 has only {int(level_4.get('support', 0))} examples in the chronological hold-out. "
    "Do not use this model as a sole operational escalation mechanism until more labelled examples and the severity-code definitions are available."
)
