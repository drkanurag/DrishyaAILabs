"""Task 1: Descriptive analytics, ISA 18.2 flood metrics, Evaporator breakdown, and charts."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import Any

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns

from backend.services.sagd_windows import rolling_floods
from src.sagd_data import ALARM_TYPES, DAY_NAMES, HOUR_BANDS, WEEK_BANDS

sns.set_theme(style="whitegrid", context="notebook")
PALETTE = {
    "Evaporator": "#0F766E",
    "Miscellaneous": "#475569",
    "Unmapped": "#94A3B8",
    "Accent": "#DC2626",
    "Amber": "#D97706",
    "Blue": "#2563EB",
}


def _save_fig(fig: plt.Figure, path: Path) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=180, bbox_inches="tight")
    plt.close(fig)
    return str(path)


def _pareto_table(series: pd.Series, top_n: int = 20) -> tuple[pd.DataFrame, dict[str, Any]]:
    counts = series.value_counts()
    total = int(counts.sum())
    pareto = pd.DataFrame({"TagName": counts.index, "Count": counts.to_numpy()})
    pareto["SharePct"] = pareto["Count"] / total * 100.0
    pareto["CumPct"] = pareto["SharePct"].cumsum()
    tags_50 = int((pareto["CumPct"] <= 50.0).sum()) + 1
    tags_80 = int((pareto["CumPct"] <= 80.0).sum()) + 1
    stats = {
        "total_tags": int(len(pareto)),
        "tags_for_50pct": min(tags_50, len(pareto)),
        "tags_for_80pct": min(tags_80, len(pareto)),
        "top_10_share_pct": float(pareto.head(10)["SharePct"].sum()),
        "top_20_share_pct": float(pareto.head(20)["SharePct"].sum()),
    }
    return pareto.head(top_n), stats


def _compute_flood_metrics(viz_df: pd.DataFrame) -> dict[str, Any]:
    """Compute ANSI/ISA 18.2 alarm flood metrics (>10 alarms per 10-minute window)."""
    t_start = viz_df["Date Timestamp"].min().floor("10min")
    t_end = viz_df["Date Timestamp"].max().floor("10min")
    full_10m_index = pd.date_range(t_start, t_end, freq="10min")
    total_10m_bins = len(full_10m_index)

    def _fixed_bin_stats(sub: pd.DataFrame) -> dict[str, Any]:
        counts = sub["Date Timestamp"].dt.floor("10min").value_counts()
        flood_bins = int((counts > 10).sum())
        max_bin_ts = counts.idxmax() if len(counts) else None
        return {
            "total_10m_bins": int(total_10m_bins),
            "active_10m_bins": int(len(counts)),
            "flood_10m_bins": flood_bins,
            "pct_total_time_in_flood": float(flood_bins / total_10m_bins * 100.0),
            "pct_active_bins_in_flood": float(flood_bins / max(len(counts), 1) * 100.0),
            "max_alarms_in_10m": int(counts.max()) if len(counts) else 0,
            "peak_10m_window": max_bin_ts.isoformat()
            if max_bin_ts is not None
            else None,
        }

    overall_fixed = _fixed_bin_stats(viz_df)
    evap_fixed = _fixed_bin_stats(viz_df[viz_df["Is_Evaporator"]])

    # Duration uses second-resolution changes in the rolling count,
    # clipped to the timestamp envelope (not guaranteed plant uptime).
    exact_times = sorted(viz_df["Date Timestamp"].dropna().tolist())
    exact_start, exact_end = exact_times[0], exact_times[-1]
    flood_episodes = rolling_floods(
        exact_times, timedelta(minutes=10), 10, exact_start, exact_end
    )
    observed_minutes = (exact_end - exact_start).total_seconds() / 60
    rolling_flood_minutes = sum(
        (right - left).total_seconds() / 60 for left, right, _ in flood_episodes
    )
    # Use a zero threshold to measure the actual peak even if there was no flood.
    occupied_windows = rolling_floods(
        exact_times, timedelta(minutes=10), 0, exact_start, exact_end
    )
    exact_peak = max((peak for _, _, peak in occupied_windows), default=0)

    # Yearly & Monthly flood rates (fixed 10-min bins over calendar period)
    bin_counts = viz_df.groupby(viz_df["Date Timestamp"].dt.floor("10min")).size()
    bin_df = bin_counts.rename("Count").to_frame()
    bin_df["Year"] = bin_df.index.year
    bin_df["YearMonth"] = bin_df.index.to_period("M").astype(str)

    all_bins_df = pd.DataFrame(index=full_10m_index)
    all_bins_df["Year"] = all_bins_df.index.year
    all_bins_df["YearMonth"] = all_bins_df.index.to_period("M").astype(str)
    all_bins_df["Count"] = bin_counts.reindex(full_10m_index, fill_value=0).to_numpy()
    all_bins_df["IsFlood"] = all_bins_df["Count"] > 10

    yearly_flood = (
        all_bins_df.groupby("Year")
        .agg(
            Total_10m_Bins=("IsFlood", "size"),
            Flood_Bins=("IsFlood", "sum"),
            Flood_Pct=("IsFlood", lambda s: float(s.mean() * 100.0)),
            Max_10m_Count=("Count", "max"),
        )
        .reset_index()
    )
    monthly_flood = (
        all_bins_df.groupby("YearMonth")
        .agg(
            Total_10m_Bins=("IsFlood", "size"),
            Flood_Bins=("IsFlood", "sum"),
            Flood_Pct=("IsFlood", lambda s: float(s.mean() * 100.0)),
            Max_10m_Count=("Count", "max"),
        )
        .reset_index()
    )
    months_over_1pct = monthly_flood[monthly_flood["Flood_Pct"] >= 1.0].copy()

    return {
        "overall_fixed_10m": overall_fixed,
        "evaporator_fixed_10m": evap_fixed,
        "rolling_10m_minute_grid": {
            "method": "Exact rolling timestamps; legacy key retained.",
            "observation_basis": "Timestamp envelope; unknown downtime is not distinguishable.",
            "total_minutes": observed_minutes,
            "flood_minutes": rolling_flood_minutes,
            "pct_time_in_flood": 100 * rolling_flood_minutes / observed_minutes
            if observed_minutes
            else None,
            "max_rolling_10m": exact_peak,
            "episode_count": len(flood_episodes),
        },
        "yearly_flood_table": yearly_flood,
        "monthly_flood_table": monthly_flood,
        "months_exceeding_1pct_target": months_over_1pct.to_dict(orient="records"),
    }


def _compute_dec11_verification(viz_df: pd.DataFrame) -> dict[str, Any]:
    """Reproduce the 11 Dec 2020 case numbers and Exhibit 1 hourly escalation."""
    dec11 = viz_df[viz_df["Date"] == pd.Timestamp("2020-12-11").date()].copy()
    shift1 = dec11[(dec11["Hour"] >= 6) & (dec11["Hour"] < 14)]
    hourly_all = dec11.groupby("Hour").size().reindex(range(24), fill_value=0)
    exhibit1 = {f"{h:02d}:00-{h+1:02d}:00": int(hourly_all.loc[h]) for h in range(6, 14)}
    top_tags = (
        dec11.groupby(["TagName", "Grouping of Alarms", "Naming"])
        .size()
        .rename("Count")
        .reset_index()
        .sort_values("Count", ascending=False)
        .head(10)
        .to_dict(orient="records")
    )
    return {
        "total_alarms": int(len(dec11)),
        "unique_tags": int(dec11["TagName"].nunique()),
        "case_reported_unique_tags": 39,
        "shift1_alarms": int(len(shift1)),
        "shift1_unique_tags": int(shift1["TagName"].nunique()),
        "evaporator_alarms_dec11": int(dec11["Is_Evaporator"].sum()),
        "exhibit1_hourly_06_to_14": exhibit1,
        "hourly_series": hourly_all.to_dict(),
        "top_tags_dec11": top_tags,
    }


def _compute_chattering_profile(train_df: pd.DataFrame) -> dict[str, Any]:
    """Compute chattering rates across ATD buckets, alarm types, time bands, and Evaporator area."""
    df = train_df.copy()
    df["ATD_Bucket"] = pd.cut(
        df["ATD"],
        bins=[-0.1, 0, 5, 15, 60, 300, 10000],
        labels=["0s", "1-5s", "6-15s", "16-60s", "61-300s", ">300s"],
    )

    def _rate_table(col: str, order: list[Any] | None = None) -> list[dict[str, Any]]:
        grp = (
            df.groupby(col, observed=False)["CHB"]
            .agg(Count="count", Chattering="sum", Chattering_Rate="mean")
            .reset_index()
        )
        if order is not None:
            grp[col] = pd.Categorical(grp[col], categories=order, ordered=True)
            grp = grp.sort_values(col)
        grp["Chattering_Pct"] = grp["Chattering_Rate"] * 100.0
        return grp.to_dict(orient="records")

    return {
        "overall_chb_rate": float(df["CHB"].mean()),
        "atd_le_5_vs_gt_5": {
            "ATD <= 5": {
                "count": int((df["ATD"] <= 5).sum()),
                "chb_rate": float(df.loc[df["ATD"] <= 5, "CHB"].mean()),
            },
            "ATD > 5": {
                "count": int((df["ATD"] > 5).sum()),
                "chb_rate": float(df.loc[df["ATD"] > 5, "CHB"].mean()),
            },
        },
        "by_atd_bucket": _rate_table("ATD_Bucket"),
        "by_type": _rate_table("Alarm Tag Type", ALARM_TYPES),
        "by_month": _rate_table("M", list(range(1, 13))),
        "by_hour_band": _rate_table("H", HOUR_BANDS),
        "by_week": _rate_table("Week", WEEK_BANDS),
        "by_plant_area": _rate_table("Plant_Area", ["Evaporator", "Miscellaneous", "Unmapped"]),
        "by_alarm_group": _rate_table("Alarm_Group"),
    }


def _plot_descriptive_charts(
    viz_df: pd.DataFrame,
    chb_profile: dict[str, Any],
    flood_stats: dict[str, Any],
    dec11_stats: dict[str, Any],
    pareto_all: pd.DataFrame,
    pareto_evap: pd.DataFrame,
    daily_df: pd.DataFrame,
    charts_dir: Path,
) -> list[str]:
    charts: list[str] = []

    # 1. Monthly volume stacked (Evaporator vs Miscellaneous) + yearly summary
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15, 5), gridspec_kw={"width_ratios": [3, 1]})
    monthly_area = (
        viz_df.groupby(["YearMonth", "Plant_Area"]).size().unstack(fill_value=0)[["Evaporator", "Miscellaneous"]]
    )
    monthly_totals = monthly_area.sum(axis=1)
    peak_ym = str(monthly_totals.idxmax())
    peak_cnt = int(monthly_totals.max())
    monthly_area.plot(
        kind="bar",
        stacked=True,
        ax=ax1,
        color=[PALETTE["Evaporator"], PALETTE["Miscellaneous"]],
        width=0.82,
    )
    ax1.set_title(
        f"Monthly Alarm Volume: Evaporator vs Misc (2018-2020)\nTakeaway: Volume surged in 2019-2020, peaking in {peak_ym} ({peak_cnt:,} alarms)",
        fontweight="bold",
    )
    ax1.set_xlabel("Month")
    ax1.set_ylabel("Alarm Count")
    tick_idx = range(0, len(monthly_area), 3)
    ax1.set_xticks(list(tick_idx))
    ax1.set_xticklabels([monthly_area.index[i] for i in tick_idx], rotation=45, ha="right")
    ax1.legend(title="Plant Area")

    yearly_area = viz_df.groupby(["Year", "Plant_Area"]).size().unstack(fill_value=0)[["Evaporator", "Miscellaneous"]]
    yearly_area.plot(kind="bar", stacked=True, ax=ax2, color=[PALETTE["Evaporator"], PALETTE["Miscellaneous"]])
    ax2.set_title("Annual Alarm Volume\n(2020 YTD through Dec 11)", fontweight="bold")
    ax2.set_xlabel("Year")
    ax2.set_ylabel("Alarm Count")
    ax2.tick_params(axis="x", rotation=0)
    fig.tight_layout(w_pad=2.0)
    charts.append(_save_fig(fig, charts_dir / "01_monthly_volume_evap_vs_misc.png"))

    # 2. Hourly pattern by Shift + Hour x Day-of-Week Heatmap
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16, 5.4))
    hourly_area = viz_df.groupby(["Hour", "Plant_Area"]).size().unstack(fill_value=0)[["Evaporator", "Miscellaneous"]]
    hourly_area.plot(kind="bar", stacked=True, ax=ax1, color=[PALETTE["Evaporator"], PALETTE["Miscellaneous"]], width=0.8)
    ax1.axvspan(5.5, 13.5, color="#FEF3C7", alpha=0.45, zorder=0, label="Shift 1 (06-14)")
    ax1.axvspan(13.5, 21.5, color="#E0F2FE", alpha=0.35, zorder=0, label="Shift 2 (14-22)")
    ax1.set_title("Hourly Alarm Pattern Across 8-Hour Shifts\nTakeaway: Daytime hours (08:00-16:00) carry peak load", fontweight="bold")
    ax1.set_xlabel("Hour of Day")
    ax1.set_ylabel("Total Alarms (2018-2020)")
    ax1.tick_params(axis="x", rotation=0)
    ax1.legend(fontsize=8)

    hm = viz_df.pivot_table(index="DayName", columns="Hour", values="TagName", aggfunc="count", fill_value=0)
    hm = hm.reindex(DAY_NAMES)
    sns.heatmap(hm, cmap="YlOrRd", ax=ax2, cbar_kws={"label": "Alarm Count"})
    ax2.set_title("Hour x Day-of-Week Heatmap\nTakeaway: Mid-day weekdays & Tue/Thu afternoons peak", fontweight="bold")
    ax2.set_xlabel("Hour of Day")
    ax2.set_ylabel("Day of Week")
    fig.tight_layout(w_pad=2.4)
    charts.append(_save_fig(fig, charts_dir / "02_hourly_shift_and_dow_heatmap.png"))

    # 3. Alarm Type, Severity, and Grouping Breakdown
    fig, axes = plt.subplots(1, 3, figsize=(17, 5.2))
    type_area = viz_df.groupby(["Naming", "Plant_Area"]).size().unstack(fill_value=0)
    type_area = type_area.loc[type_area.sum(axis=1).sort_values(ascending=False).index, ["Evaporator", "Miscellaneous"]]
    type_area.plot(kind="bar", stacked=True, ax=axes[0], color=[PALETTE["Evaporator"], PALETTE["Miscellaneous"]])
    axes[0].set_title("Alarm Type Breakdown\nTakeaway: Level leads (36.7%), then Others (20.1%)", fontweight="bold")
    axes[0].set_xlabel("Alarm Type")
    axes[0].set_ylabel("Alarm Count")
    axes[0].tick_params(axis="x", rotation=25)

    sev = viz_df["Severity"].value_counts().sort_index()
    bars = axes[1].bar(sev.index.astype(str), sev.values, color=["#2563EB", "#D97706", "#475569", "#DC2626"])
    for b in bars:
        pct = b.get_height() / len(viz_df) * 100
        axes[1].text(b.get_x() + b.get_width() / 2, b.get_height() + 800, f"{pct:.1f}%", ha="center", fontsize=9)
    axes[1].set_title("Severity Code Distribution\nTakeaway: 85.0% carry Severity 3 (weak triage)", fontweight="bold")
    axes[1].set_xlabel("Severity Code")
    axes[1].set_ylabel("Alarm Count")

    grp = viz_df["Grouping of Alarms"].value_counts().sort_values(ascending=True)
    grp_colors = [PALETTE["Evaporator"] if g != "Miscellaneous" else PALETTE["Miscellaneous"] for g in grp.index]
    axes[2].barh(grp.index, grp.values, color=grp_colors)
    axes[2].set_title("Alarm Group Breakdown\nTakeaway: Evap groups = 32.0% (27,329), led by Evap 3 & 4", fontweight="bold")
    axes[2].set_xlabel("Alarm Count")
    fig.tight_layout(w_pad=2.5)
    charts.append(_save_fig(fig, charts_dir / "03_type_severity_group_breakdown.png"))

    # 4. Pareto Top 20 Overall + Top 15 Evaporator Tags
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(17, 6))
    tag_area = viz_df.drop_duplicates("TagName").set_index("TagName")["Plant_Area"].to_dict()
    bar_colors = [PALETTE["Evaporator"] if tag_area.get(t) == "Evaporator" else PALETTE["Miscellaneous"] for t in pareto_all["TagName"]]
    x_pos = np.arange(len(pareto_all))
    ax1.bar(x_pos, pareto_all["Count"], color=bar_colors)
    ax1.set_xticks(x_pos)
    ax1.set_xticklabels(pareto_all["TagName"], rotation=60, ha="right", fontsize=8)
    ax1.set_ylabel("Alarm Count")
    top20_pct = pareto_all["SharePct"].sum()
    ax1.set_title(
        f"Top 20 Offending Tags (Pareto Overall)\nTakeaway: Top 20 of 701 tags drive {top20_pct:.1f}% of all alarms",
        fontweight="bold",
    )
    ax1_r = ax1.twinx()
    ax1_r.plot(x_pos, pareto_all["CumPct"], color=PALETTE["Accent"], marker="o", linewidth=2, markersize=4)
    ax1_r.set_ylabel("Cumulative Share (%)", color=PALETTE["Accent"])
    ax1_r.set_ylim(0, 105)
    ax1_r.grid(False)

    evap_top15 = pareto_evap.head(15).iloc[::-1]
    ax2.barh(evap_top15["TagName"], evap_top15["Count"], color=PALETTE["Evaporator"])
    ax2.set_title("Top 15 Evaporator Bad-Actor Tags\nTakeaway: Top Evap tags drive concentrated nuisance volume", fontweight="bold")
    ax2.set_xlabel("Alarm Count")
    fig.subplots_adjust(wspace=0.45)
    charts.append(_save_fig(fig, charts_dir / "04_top_tags_pareto.png"))

    # 5. 11 Dec 2020 Build-up & Top 10 Worst Days
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16, 5.2))
    hrs = list(range(6, 14))
    ex_vals = [dec11_stats["hourly_series"].get(h, 0) for h in hrs]
    ex_labels = [f"{h:02d}-{h+1:02d}" for h in hrs]
    bars = ax1.bar(ex_labels, ex_vals, color=PALETTE["Accent"])
    for b in bars:
        ax1.text(b.get_x() + b.get_width() / 2, b.get_height() + 3, f"{int(b.get_height())}", ha="center", fontweight="bold", fontsize=9)
    ax1.set_title("11 Dec 2020 Shift 1 Build-Up (Exhibit 1)\nTakeaway: Escalated 1 -> 190/hr (368 alarms in Shift 1)", fontweight="bold")
    ax1.set_xlabel("Hour Window (Shift 1)")
    ax1.set_ylabel("Alarm Count")

    top10_days = daily_df.sort_values("Total_Alarms", ascending=False).head(10).iloc[::-1]
    y_pos = np.arange(len(top10_days))
    ax2.barh(y_pos, top10_days["Total_Alarms"], color=PALETTE["Miscellaneous"], label="Total Alarms")
    ax2.barh(y_pos, top10_days["Unique_Tags"], color=PALETTE["Evaporator"], label="Unique Tags")
    ax2.set_yticks(y_pos)
    ax2.set_yticklabels([str(d) for d in top10_days["Date"]])
    ax2.set_title("Top 10 Worst Days: Total vs Unique Tags\nTakeaway: Dec 11 had 772 alarms from 38 tags (20.3x repeat)", fontweight="bold")
    ax2.set_xlabel("Count")
    ax2.legend()
    fig.tight_layout(w_pad=2.2)
    charts.append(_save_fig(fig, charts_dir / "05_dec11_2020_and_peak_days.png"))

    # 6. ANSI/ISA 18.2 Alarm Floods (% time >10 alarms per 10-min vs 1% target)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15, 5))
    mf = flood_stats["monthly_flood_table"]
    colors_mf = [PALETTE["Accent"] if p >= 1.0 else PALETTE["Blue"] for p in mf["Flood_Pct"]]
    ax1.bar(range(len(mf)), mf["Flood_Pct"], color=colors_mf)
    ax1.axhline(1.0, color="black", linestyle="--", linewidth=1.5, label="ANSI/ISA 18.2 Target (<1.0%)")
    t_idx = range(0, len(mf), 3)
    ax1.set_xticks(list(t_idx))
    ax1.set_xticklabels([mf["YearMonth"].iloc[i] for i in t_idx], rotation=45, ha="right")
    ax1.set_title("Monthly % Time in Alarm Flood (>10 Alarms / 10-Min)\nTakeaway: Red months breached the 1% ISA 18.2 limit despite a 0.79% 3-yr average", fontweight="bold")
    ax1.set_ylabel("% of 10-Min Windows in Flood")
    ax1.legend()

    yf = flood_stats["yearly_flood_table"]
    bars_yf = ax2.bar(yf["Year"].astype(str), yf["Flood_Pct"], color=[PALETTE["Accent"] if p >= 1.0 else PALETTE["Evaporator"] for p in yf["Flood_Pct"]])
    ax2.axhline(1.0, color="black", linestyle="--", linewidth=1.5, label="ISA 18.2 Target (<1.0%)")
    for b in bars_yf:
        ax2.text(b.get_x() + b.get_width() / 2, b.get_height() + 0.03, f"{b.get_height():.2f}%", ha="center", fontweight="bold")
    ax2.set_title("Annual Alarm Flood Rate vs ISA 18.2 Target\nTakeaway: Flood intensity spiked sharply in 2020", fontweight="bold")
    ax2.set_xlabel("Year")
    ax2.set_ylabel("% of Time in Flood")
    ax2.legend()
    charts.append(_save_fig(fig, charts_dir / "06_isa182_alarm_floods.png"))

    # 7. Chattering Profile (ATD, Type, Month, Hour, Week, Evap vs Misc)
    fig, axes = plt.subplots(2, 3, figsize=(16, 9))
    atd_df = pd.DataFrame(chb_profile["by_atd_bucket"])
    axes[0, 0].bar(atd_df["ATD_Bucket"].astype(str), atd_df["Chattering_Pct"], color=PALETTE["Accent"])
    axes[0, 0].set_title("Chattering Rate by Active Duration (ATD)\nTakeaway: Short duration (<=5s) chatters at 55.4% vs 13.8% above 5s", fontweight="bold", fontsize=10)
    axes[0, 0].set_ylabel("Chattering Rate (%)")

    tp_df = pd.DataFrame(chb_profile["by_type"]).sort_values("Chattering_Pct", ascending=False)
    axes[0, 1].bar(tp_df["Alarm Tag Type"], tp_df["Chattering_Pct"], color=PALETTE["Amber"])
    axes[0, 1].set_title("Chattering Rate by Alarm Type\nTakeaway: Pressure (51.5%) & Flow (34.2%) are highest risk", fontweight="bold", fontsize=10)
    axes[0, 1].tick_params(axis="x", rotation=20)

    pa_df = pd.DataFrame(chb_profile["by_plant_area"])
    axes[0, 2].bar(pa_df["Plant_Area"], pa_df["Chattering_Pct"], color=[PALETTE["Evaporator"], PALETTE["Miscellaneous"], PALETTE["Unmapped"]])
    axes[0, 2].set_title("Chattering Rate: Evaporator vs Misc\nTakeaway: Evaporator-mapped tags exhibit distinct chattering profile", fontweight="bold", fontsize=10)

    mo_df = pd.DataFrame(chb_profile["by_month"])
    axes[1, 0].plot(mo_df["M"], mo_df["Chattering_Pct"], marker="o", color=PALETTE["Blue"], linewidth=2)
    axes[1, 0].set_xticks(range(1, 13))
    axes[1, 0].set_title("Chattering Rate by Month (Seasonality)\nTakeaway: Peaks in Aug, Nov, Dec (~30%); troughs in Jul & Sep (~13%)", fontweight="bold", fontsize=10)
    axes[1, 0].set_xlabel("Month")
    axes[1, 0].set_ylabel("Chattering Rate (%)")

    hb_df = pd.DataFrame(chb_profile["by_hour_band"])
    axes[1, 1].bar(hb_df["H"], hb_df["Chattering_Pct"], color="#0284C7")
    axes[1, 1].set_title("Chattering Rate by Hour Band\nTakeaway: 13-18 and 19-24 (~25%) exceed 0-6 (18.1%)", fontweight="bold", fontsize=10)
    axes[1, 1].set_xlabel("Hour Band")

    wk_df = pd.DataFrame(chb_profile["by_week"])
    axes[1, 2].bar(wk_df["Week"], wk_df["Chattering_Pct"], color="#7C3AED")
    axes[1, 2].set_title("Chattering Rate by Week of Month\nTakeaway: 3rd Week peaks at 28.0% vs 1st Week at 13.9%", fontweight="bold", fontsize=10)
    axes[1, 2].tick_params(axis="x", rotation=15)

    fig.tight_layout()
    charts.append(_save_fig(fig, charts_dir / "07_chattering_profile.png"))
    return charts


def run_descriptive_analytics(
    viz_df: pd.DataFrame,
    train_df: pd.DataFrame,
    charts_dir: Path,
) -> dict[str, Any]:
    """Run Task 1 descriptive analytics across full plant log, Evaporator breakdown, and chattering profile."""
    evap_df = viz_df[viz_df["Is_Evaporator"]]
    misc_df = viz_df[~viz_df["Is_Evaporator"]]

    pareto_all, pareto_all_stats = _pareto_table(viz_df["TagName"], top_n=20)
    pareto_evap, pareto_evap_stats = _pareto_table(evap_df["TagName"], top_n=15)

    daily = (
        viz_df.groupby("Date")
        .agg(
            Total_Alarms=("TagName", "count"),
            Unique_Tags=("TagName", "nunique"),
            Evap_Alarms=("Is_Evaporator", "sum"),
        )
        .reset_index()
    )
    daily["Repeat_Ratio"] = daily["Total_Alarms"] / daily["Unique_Tags"]

    span_days = (viz_df["Date Timestamp"].max() - viz_df["Date Timestamp"].min()).total_seconds() / 86400.0
    span_hours = span_days * 24.0

    flood_stats = _compute_flood_metrics(viz_df)
    dec11_stats = _compute_dec11_verification(viz_df)
    chb_profile = _compute_chattering_profile(train_df)

    # Evaporator vs Miscellaneous comparative summary
    def _area_kpis(sub: pd.DataFrame) -> dict[str, Any]:
        return {
            "total_alarms": int(len(sub)),
            "share_pct": float(len(sub) / len(viz_df) * 100.0),
            "unique_tags": int(sub["TagName"].nunique()),
            "alarms_per_day": float(len(sub) / span_days),
            "alarms_per_hour": float(len(sub) / span_hours),
            "type_distribution_pct": (sub["Naming"].value_counts(normalize=True) * 100.0).round(2).to_dict(),
            "severity_distribution_pct": (sub["Severity"].value_counts(normalize=True) * 100.0).round(2).to_dict(),
            "shift_distribution_pct": (sub["Shift"].value_counts(normalize=True) * 100.0).round(2).to_dict(),
        }

    chart_paths = _plot_descriptive_charts(
        viz_df=viz_df,
        chb_profile=chb_profile,
        flood_stats=flood_stats,
        dec11_stats=dec11_stats,
        pareto_all=pareto_all,
        pareto_evap=pareto_evap,
        daily_df=daily,
        charts_dir=charts_dir,
    )

    return {
        "kpis": {
            "total_alarms": int(len(viz_df)),
            "unique_tags": int(viz_df["TagName"].nunique()),
            "span_days": round(span_days, 2),
            "alarms_per_day_avg": round(len(viz_df) / span_days, 2),
            "alarms_per_hour_avg": round(len(viz_df) / span_hours, 2),
            "alarms_per_operator_hour_3ops": round(len(viz_df) / span_hours / 3.0, 2),
            "alarms_per_operator_hour_4ops": round(len(viz_df) / span_hours / 4.0, 2),
            "active_days": int(len(daily)),
            "median_daily_alarms": float(daily["Total_Alarms"].median()),
            "p95_daily_alarms": float(daily["Total_Alarms"].quantile(0.95)),
            "max_daily_alarms": int(daily["Total_Alarms"].max()),
        },
        "plant_area_comparison": {
            "Overall": _area_kpis(viz_df),
            "Evaporator": _area_kpis(evap_df),
            "Miscellaneous": _area_kpis(misc_df),
        },
        "grouping_counts": viz_df["Grouping of Alarms"].value_counts().to_dict(),
        "yearly_counts": viz_df.groupby("Year").size().to_dict(),
        "day_of_week_counts": viz_df["DayName"].value_counts().reindex(DAY_NAMES).to_dict(),
        "shift_counts": viz_df["Shift"].value_counts().to_dict(),
        "pareto_overall": {"stats": pareto_all_stats, "top_20": pareto_all.to_dict(orient="records")},
        "pareto_evaporator": {"stats": pareto_evap_stats, "top_15": pareto_evap.to_dict(orient="records")},
        "top_10_worst_days": daily.sort_values("Total_Alarms", ascending=False).head(10).astype({"Date": str}).to_dict(orient="records"),
        "dec11_2020": dec11_stats,
        "alarm_floods": {
            "overall_fixed_10m": flood_stats["overall_fixed_10m"],
            "evaporator_fixed_10m": flood_stats["evaporator_fixed_10m"],
            "rolling_10m_minute_grid": flood_stats["rolling_10m_minute_grid"],
            "yearly_flood": flood_stats["yearly_flood_table"].to_dict(orient="records"),
            "monthly_flood": flood_stats["monthly_flood_table"].to_dict(orient="records"),
            "months_exceeding_1pct_target": flood_stats["months_exceeding_1pct_target"],
        },
        "chattering_profile": chb_profile,
        "charts": chart_paths,
        "tables": {
            "daily_summary": daily,
            "pareto_all": pareto_all,
            "pareto_evap": pareto_evap,
            "yearly_flood": flood_stats["yearly_flood_table"],
            "monthly_flood": flood_stats["monthly_flood_table"],
        },
    }
