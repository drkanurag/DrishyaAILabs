"""Interactive Streamlit dashboard for the SAGD Alarm Intelligence project (Tasks 1, 2, and 3)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import joblib
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from src.sagd_chattering import FEATURE_COLUMNS
from src.sagd_data import ALARM_TYPES, HOUR_BANDS, WEEK_BANDS

SUMMARY_PATH = ROOT / "reports" / "sagd_alarm_intelligence_summary.json"
TABLES_DIR = ROOT / "reports" / "sagd_tables"
CHARTS_DIR = ROOT / "reports" / "sagd_charts"
MODELS_DIR = ROOT / "models"

MODEL_FILES = {
    "Random Forest (Best AUC=0.891)": ("chattering_random_forest.joblib", 0.40),
    "XGBoost (AUC=0.873)": ("chattering_xgboost.joblib", 0.38),
    "Decision Tree (AUC=0.846)": ("chattering_decision_tree.joblib", 0.34),
    "Logistic Regression (AUC=0.763)": ("chattering_logistic_regression.joblib", 0.29),
}

st.set_page_config(
    page_title="SAGD Alarm Intelligence | Drishya AI Labs",
    page_icon="🚨",
    layout="wide",
)

if not SUMMARY_PATH.exists():
    st.error("Pipeline artifacts missing. Run `python notebooks/09_sagd_alarm_intelligence_pipeline.py` first.")
    st.stop()


@st.cache_data(show_spinner=False)
def load_summary(mtime: float) -> dict:
    del mtime
    return json.loads(SUMMARY_PATH.read_text(encoding="utf-8"))


@st.cache_data(show_spinner=False)
def load_csv(name: str, mtime: float) -> pd.DataFrame:
    del mtime
    return pd.read_csv(TABLES_DIR / name)


@st.cache_resource(show_spinner=False)
def load_chattering_model(filename: str):
    return joblib.load(MODELS_DIR / filename)


summary = load_summary(SUMMARY_PATH.stat().st_mtime)
audit = summary["audit"]
t1 = summary["task1_descriptive"]
t2 = summary["task2_chattering"]
t3 = summary["task3_markov"]

st.title("🚨 Drishya AI Labs / Osum SAGD Plant — Alarm Intelligence")
st.caption(
    f"Workbook: `{audit['workbook']}` | {audit['viz_rows']:,} raw alarm events ({audit['viz_unique_tags']} tags, "
    f"2018-01-12 to 2020-12-11) | {audit['train_rows']:,} training & {audit['test_rows']:,} test records | "
    "ANSI/ISA 18.2 (2016) standards"
)

# Top KPI strip
k1, k2, k3, k4, k5 = st.columns(5)
k1.metric("Total Events (3K Series)", f"{t1['kpis']['total_alarms']:,}", f"{t1['kpis']['unique_tags']} tags")
k2.metric(
    "Evaporator Share",
    f"{t1['plant_area_comparison']['Evaporator']['share_pct']:.1f}%",
    f"{t1['plant_area_comparison']['Evaporator']['total_alarms']:,} alarms",
)
k3.metric(
    "3-Yr Flood Time (>10/10m)",
    f"{t1['alarm_floods']['overall_fixed_10m']['pct_total_time_in_flood']:.2f}%",
    f"2020: {t1['alarm_floods']['yearly_flood'][-1]['Flood_Pct']:.2f}% (target <1%)",
    delta_color="inverse",
)
k4.metric("11 Dec 2020 Peak Day", f"{t1['dec11_2020']['total_alarms']} alarms", f"Shift 1: {t1['dec11_2020']['shift1_alarms']} ({t1['dec11_2020']['shift1_unique_tags']} tags)")
k5.metric("Best CHB Model (RF)", "AUC 0.891", "F1 0.710 | Recall 89.5%")

tabs = st.tabs(
    [
        "📊 Descriptive & Evaporator Scope",
        "🌊 ISA 18.2 Floods & Bad Actors",
        "🎯 Chattering (CHB) Models",
        "🔗 Next-Alarm Markov Chain",
        "⚡ Live Operator Console",
    ]
)

with tabs[0]:
    st.subheader("Plant Area Breakdown: Evaporator vs Miscellaneous")
    area_rows = []
    for area, info in t1["plant_area_comparison"].items():
        area_rows.append(
            {
                "Plant Area": area,
                "Total Alarms": info["total_alarms"],
                "Share (%)": round(info["share_pct"], 2),
                "Unique Tags": info["unique_tags"],
                "Alarms / Day": round(info["alarms_per_day"], 2),
                "Alarms / Hour": round(info["alarms_per_hour"], 2),
                "Top Alarm Type": max(info["type_distribution_pct"], key=info["type_distribution_pct"].get),
            }
        )
    st.dataframe(pd.DataFrame(area_rows), use_container_width=True, hide_index=True)

    c1, c2 = st.columns(2)
    with c1:
        grp_df = pd.DataFrame(list(t1["grouping_counts"].items()), columns=["Grouping", "Alarms"]).sort_values("Alarms", ascending=True)
        grp_df["Area"] = np.where(grp_df["Grouping"] == "Miscellaneous", "Miscellaneous", "Evaporator")
        st.plotly_chart(
            px.bar(grp_df, x="Alarms", y="Grouping", color="Area", orientation="h", title="Alarms by Plant Grouping", color_discrete_map={"Evaporator": "#0F766E", "Miscellaneous": "#475569"}),
            use_container_width=True,
        )
    with c2:
        ex1 = pd.DataFrame(list(t1["dec11_2020"]["exhibit1_hourly_06_to_14"].items()), columns=["Hour Window", "Alarms"])
        st.plotly_chart(
            px.bar(ex1, x="Hour Window", y="Alarms", text="Alarms", title="11 Dec 2020 Shift 1 Escalation (Exhibit 1 Reproduction)", color_discrete_sequence=["#DC2626"]),
            use_container_width=True,
        )

    st.image(str(CHARTS_DIR / "01_monthly_volume_evap_vs_misc.png"), use_container_width=True)
    st.image(str(CHARTS_DIR / "02_hourly_shift_and_dow_heatmap.png"), use_container_width=True)

with tabs[1]:
    st.subheader("ANSI/ISA 18.2 Alarm Floods (>10 alarms per 10 minutes; Target <1.0%)")
    monthly_flood = load_csv("task1_monthly_flood.csv", (TABLES_DIR / "task1_monthly_flood.csv").stat().st_mtime)
    monthly_flood["Status"] = np.where(monthly_flood["Flood_Pct"] >= 1.0, "Breached (>=1%)", "Within Target (<1%)")
    fig_fl = px.bar(
        monthly_flood,
        x="YearMonth",
        y="Flood_Pct",
        color="Status",
        color_discrete_map={"Breached (>=1%)": "#DC2626", "Within Target (<1%)": "#2563EB"},
        title="Monthly % of Time in Alarm Flood (>10 Alarms / 10 Min)",
    )
    fig_fl.add_hline(y=1.0, line_dash="dash", line_color="black", annotation_text="ISA 18.2 Target (1.0%)")
    st.plotly_chart(fig_fl, use_container_width=True)

    col_a, col_b = st.columns(2)
    with col_a:
        st.markdown("**Top 20 Bad-Actor Tags (Overall)**")
        st.dataframe(load_csv("task1_pareto_all.csv", (TABLES_DIR / "task1_pareto_all.csv").stat().st_mtime).round(2), use_container_width=True, hide_index=True)
    with col_b:
        st.markdown("**Top 15 Evaporator Bad-Actor Tags**")
        st.dataframe(load_csv("task1_pareto_evap.csv", (TABLES_DIR / "task1_pareto_evap.csv").stat().st_mtime).round(2), use_container_width=True, hide_index=True)

    st.image(str(CHARTS_DIR / "07_chattering_profile.png"), use_container_width=True)

with tabs[2]:
    st.subheader("Chattering (`CHB`) Classification — Test Set Performance (`N = 2,000`, Do-Nothing Baseline = 75.75%)")
    comp_df = load_csv("task2_comparison_df.csv", (TABLES_DIR / "task2_comparison_df.csv").stat().st_mtime)
    view_mode = st.radio("Filter Threshold Setting", ["Key Operating Points (0.50 & CV-Tuned)", "All Swept Thresholds"], horizontal=True)
    if view_mode.startswith("Key"):
        comp_show = comp_df[comp_df["setting"].isin(["fixed_0.50", "default_0.50", "cv_tuned"])].copy()
    else:
        comp_show = comp_df.copy()
    for c in ["accuracy", "balanced_accuracy", "precision", "recall", "f1", "roc_auc", "pr_auc"]:
        comp_show[c] = comp_show[c].round(4)
    st.dataframe(comp_show[["model", "setting", "threshold", "accuracy", "precision", "recall", "f1", "roc_auc", "pr_auc"]], use_container_width=True, hide_index=True)

    c1, c2 = st.columns(2)
    with c1:
        st.image(str(CHARTS_DIR / "08_chattering_roc_pr_curves.png"), use_container_width=True)
    with c2:
        st.image(str(CHARTS_DIR / "09_chattering_threshold_tuning.png"), use_container_width=True)

    c3, c4 = st.columns(2)
    with c3:
        st.image(str(CHARTS_DIR / "10_chattering_interpretability.png"), use_container_width=True)
    with c4:
        st.image(str(CHARTS_DIR / "11_decision_tree_rules.png"), use_container_width=True)

    with st.expander("Decision Tree Rules (Plain English, Top 4 Levels) & Leakage/Subgroup Audits"):
        st.code(t2["decision_tree_rules_top4"], language="text")
        aud = t2["sensitivity_and_subgroup_audits"]
        st.markdown("**5-Fold GroupKFold by Tag (`SO`) — Generalization to Unseen Sensors**")
        st.dataframe(pd.DataFrame(aud["tag_grouped_cv_by_SO"]).T.round(4), use_container_width=True)

with tabs[3]:
    st.subheader("Next-Alarm-Type Markov Chain")
    st.info(t3["reconciliation"]["note"])
    seq_choice = st.selectbox(
        "Select Transition Matrix View",
        ["Chronological Full Plant (85,396 transitions)", "Chronological Evaporator-Only (27,328 transitions)", "Published Workbook Matrix (Sheet Order)"],
    )
    if seq_choice.startswith("Chronological Full"):
        probs_mat = pd.DataFrame.from_dict(t3["chronological_full_plant"]["probabilities"], orient="index").loc[ALARM_TYPES, ALARM_TYPES] * 100.0
        eval_dict = t3["chronological_full_plant"]["evaluation"]
    elif seq_choice.startswith("Chronological Evaporator"):
        probs_mat = pd.DataFrame.from_dict(t3["chronological_evaporator_only"]["probabilities"], orient="index").loc[ALARM_TYPES, ALARM_TYPES] * 100.0
        eval_dict = t3["chronological_evaporator_only"]["evaluation"]
    else:
        probs_mat = pd.DataFrame.from_dict(t3["published_workbook_matrix"]["probabilities"], orient="index").loc[ALARM_TYPES, ALARM_TYPES] * 100.0
        eval_dict = t3["published_workbook_matrix"]["evaluation"]

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Persistence Rate", f"{eval_dict['persistence_rate']:.1%}")
    m2.metric("Overall Top-1 Accuracy", f"{eval_dict['overall_top1_accuracy']:.1%}")
    m3.metric("Overall Top-2 Accuracy", f"{eval_dict['overall_top2_accuracy']:.1%}")
    m4.metric("Switch-Only Top-1 (vs 25%)", f"{eval_dict['switch_only_top1_accuracy']:.1%}")

    st.dataframe(probs_mat.round(2), use_container_width=True)
    st.image(str(CHARTS_DIR / "12_markov_transitions_and_network.png"), use_container_width=True)
    st.image(str(CHARTS_DIR / "13_markov_multistep_and_steady_state.png"), use_container_width=True)

with tabs[4]:
    st.subheader("Live Operator Early-Warning & Next-Alarm Console")
    left_col, right_col = st.columns(2)

    with left_col:
        st.markdown("### 1. Predict Chattering Risk (`CHB`)")
        model_label = st.selectbox("Model", list(MODEL_FILES.keys()))
        model_file, default_thr = MODEL_FILES[model_label]
        thr = st.slider("Alert Threshold", min_value=0.15, max_value=0.75, value=float(default_thr), step=0.01)

        with st.form("chb_form"):
            atd = st.number_input("Active Time Duration (ATD, seconds)", min_value=0, max_value=3000, value=3, step=1)
            alarm_type = st.selectbox("Alarm Tag Type", ALARM_TYPES, index=ALARM_TYPES.index("Pressure"))
            month = st.selectbox("Month (M)", list(range(1, 13)), index=10)
            hour_band = st.selectbox("Hour Band (H)", HOUR_BANDS, index=2)
            week_band = st.selectbox("Week of Month", WEEK_BANDS, index=2)
            st.form_submit_button("Score Chattering Risk")

        clf = load_chattering_model(model_file)
        row = pd.DataFrame(
            [{"ATD": atd, "Alarm Tag Type": alarm_type, "M": month, "H": hour_band, "Week": week_band}]
        )[FEATURE_COLUMNS]
        prob = float(clf.predict_proba(row)[0, 1])
        is_chatter = prob >= thr
        if is_chatter:
            st.error(f"HIGH CHATTERING RISK — Probability: **{prob:.1%}** (Threshold: {thr:.2f})")
        else:
            st.success(f"LOW CHATTERING RISK — Probability: **{prob:.1%}** (Threshold: {thr:.2f})")
        gauge_df = pd.DataFrame({"Class": ["Non-Chattering (0)", "Chattering (1)"], "Probability (%)": [(1 - prob) * 100, prob * 100]})
        st.plotly_chart(px.bar(gauge_df, x="Class", y="Probability (%)", color="Class", color_discrete_map={"Non-Chattering (0)": "#0F766E", "Chattering (1)": "#DC2626"}), use_container_width=True)

    with right_col:
        st.markdown("### 2. Predict Next Alarm Type (Markov Chain)")
        scope_markov = st.radio("Sequence Scope", ["Full Plant (Chronological)", "Evaporator Only (Chronological)"], horizontal=True)
        curr_type = st.selectbox("Current Active Alarm Type", ALARM_TYPES, index=ALARM_TYPES.index("Pressure"))

        if scope_markov.startswith("Full"):
            p1_row = pd.Series(t3["chronological_full_plant"]["probabilities"][curr_type])
            p2_row = pd.Series(t3["chronological_full_plant"]["p2"][curr_type])
            p3_row = pd.Series(t3["chronological_full_plant"]["p3"][curr_type])
        else:
            p1_row = pd.Series(t3["chronological_evaporator_only"]["probabilities"][curr_type])
            mat1 = pd.DataFrame.from_dict(t3["chronological_evaporator_only"]["probabilities"], orient="index").loc[ALARM_TYPES, ALARM_TYPES]
            p2_row = pd.Series(np.linalg.matrix_power(mat1.to_numpy(), 2)[ALARM_TYPES.index(curr_type)], index=ALARM_TYPES)
            p3_row = pd.Series(np.linalg.matrix_power(mat1.to_numpy(), 3)[ALARM_TYPES.index(curr_type)], index=ALARM_TYPES)

        non_self = p1_row.drop(index=curr_type).sort_values(ascending=False)
        st.info(
            f"Given **{curr_type}**: same-type repeat probability is **{p1_row[curr_type]:.1%}**. "
            f"If the alarm type switches, the most likely next type is **{non_self.index[0]}** (**{non_self.iloc[0]:.1%}**)."
        )
        forecast_df = pd.DataFrame(
            {
                "Next Alarm Type": ALARM_TYPES,
                "1 Step Ahead (%)": [round(p1_row[s] * 100, 2) for s in ALARM_TYPES],
                "2 Steps Ahead (%)": [round(p2_row[s] * 100, 2) for s in ALARM_TYPES],
                "3 Steps Ahead (%)": [round(p3_row[s] * 100, 2) for s in ALARM_TYPES],
            }
        )
        st.dataframe(forecast_df, use_container_width=True, hide_index=True)
        fig_mk = px.bar(
            forecast_df.melt(id_vars="Next Alarm Type", var_name="Horizon", value_name="Probability (%)"),
            x="Next Alarm Type",
            y="Probability (%)",
            color="Horizon",
            barmode="group",
            title=f"Next-Alarm Type Forecast from '{curr_type}'",
        )
        st.plotly_chart(fig_mk, use_container_width=True)
