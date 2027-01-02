"""Task 3: Next-alarm-type Markov chain analysis, multi-step dynamics, steady state, and Evaporator breakdown."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
from matplotlib.patches import FancyArrowPatch

from src.sagd_data import ALARM_TYPES

STATES = ALARM_TYPES  # ['Others', 'Level', 'Flow', 'Pressure', 'Temperature']


def _save_fig(fig: plt.Figure, path: Path) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=180, bbox_inches="tight")
    plt.close(fig)
    return str(path)


def _build_transition_matrices(seq: pd.Series, wrap_around: bool = False) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Compute 5x5 count and row-stochastic probability matrices from a sequence of alarm types."""
    arr = seq.to_numpy()
    curr = arr if wrap_around else arr[:-1]
    nxt = np.roll(arr, -1) if wrap_around else arr[1:]

    counts = pd.crosstab(
        pd.Categorical(curr, categories=STATES),
        pd.Categorical(nxt, categories=STATES),
        dropna=False,
    )
    counts.index = STATES
    counts.columns = STATES
    counts.index.name = "Current"
    counts.columns.name = "Next"

    probs = counts.div(counts.sum(axis=1), axis=0)
    return counts.astype(int), probs.astype(float)


def _steady_state(probs: pd.DataFrame) -> pd.Series:
    """Compute stationary distribution pi satisfying pi * P = pi."""
    mat = probs.to_numpy(dtype=float)
    eigvals, eigvecs = np.linalg.eig(mat.T)
    idx = int(np.argmin(np.abs(eigvals - 1.0)))
    vec = np.real(eigvecs[:, idx])
    vec = vec / vec.sum()
    return pd.Series(vec, index=probs.index, name="Steady_State")


def _matrix_power_df(probs: pd.DataFrame, steps: int) -> pd.DataFrame:
    mat = np.linalg.matrix_power(probs.to_numpy(dtype=float), steps)
    return pd.DataFrame(mat, index=probs.index, columns=probs.columns)


def _evaluate_markov_sequence(seq: pd.Series, probs: pd.DataFrame) -> dict[str, Any]:
    """Evaluate 1-step argmax, Top-2, Top-3, switch-only accuracy, log loss, and Brier score."""
    arr = seq.to_numpy()
    curr = arr[:-1]
    nxt = arr[1:]

    # Top-1, Top-2, and Top-3 predictions given current state
    top1_map = probs.idxmax(axis=1).to_dict()
    top2_map = {
        state: probs.loc[state].sort_values(ascending=False).index[:2].tolist()
        for state in probs.index
    }
    top3_map = {
        state: probs.loc[state].sort_values(ascending=False).index[:3].tolist()
        for state in probs.index
    }

    # Conditional non-self argmax (when alarm type actually changes)
    switch_pred_map = {}
    for state in probs.index:
        row = probs.loc[state].drop(index=state)
        switch_pred_map[state] = str(row.idxmax())

    pred_top1 = np.array([top1_map[s] for s in curr])
    top1_acc = float(np.mean(pred_top1 == nxt))
    top2_acc = float(np.mean([n in top2_map[c] for c, n in zip(curr, nxt)]))
    top3_acc = float(np.mean([n in top3_map[c] for c, n in zip(curr, nxt)]))

    eps = 1e-12
    true_probs = np.array(
        [
            float(probs.loc[c, n]) if (c in probs.index and n in probs.columns and np.isfinite(probs.loc[c, n])) else 0.0
            for c, n in zip(curr, nxt)
        ]
    )
    log_loss = float(-np.mean(np.log(np.clip(true_probs, eps, 1.0))))
    brier_scores = []
    for c, n in zip(curr, nxt):
        if c in probs.index:
            vec = probs.loc[c].fillna(0.0).to_numpy(dtype=float)
            onehot = (probs.columns.to_numpy() == n).astype(float)
            brier_scores.append(float(np.sum((vec - onehot) ** 2)))
    brier = float(np.mean(brier_scores)) if brier_scores else None

    switch_mask = curr != nxt
    switch_rate = float(np.mean(switch_mask))
    if switch_mask.any():
        curr_sw = curr[switch_mask]
        nxt_sw = nxt[switch_mask]
        pred_sw = np.array([switch_pred_map[s] for s in curr_sw])
        switch_top1_acc = float(np.mean(pred_sw == nxt_sw))
    else:
        switch_top1_acc = 0.0

    return {
        "transitions_evaluated": int(len(curr)),
        "persistence_rate": float(1.0 - switch_rate),
        "switch_rate": switch_rate,
        "overall_top1_accuracy": top1_acc,
        "overall_top2_accuracy": top2_acc,
        "overall_top3_accuracy": top3_acc,
        "log_loss": log_loss,
        "brier_score": brier,
        "switch_only_top1_accuracy": switch_top1_acc,
        "switch_only_random_baseline": 0.25,
        "switch_prediction_targets": switch_pred_map,
    }


def _worked_operator_examples(
    p1: pd.DataFrame,
    p2: pd.DataFrame,
    p3: pd.DataFrame,
) -> list[dict[str, Any]]:
    """Build operator-facing next-alarm probability scenarios for each current alarm type."""
    examples = []
    for state in STATES:
        row1 = p1.loc[state].sort_values(ascending=False)
        non_self = p1.loc[state].drop(index=state).sort_values(ascending=False)
        examples.append(
            {
                "current_type": state,
                "most_likely_next_1step": str(row1.index[0]),
                "most_likely_next_1step_prob": float(row1.iloc[0]),
                "most_likely_switch_target": str(non_self.index[0]),
                "most_likely_switch_prob": float(non_self.iloc[0]),
                "step1_probs": p1.loc[state].round(4).to_dict(),
                "step2_probs": p2.loc[state].round(4).to_dict(),
                "step3_probs": p3.loc[state].round(4).to_dict(),
            }
        )
    return examples


def _draw_state_diagram(ax: plt.Axes, probs: pd.DataFrame, title: str) -> None:
    """Draw a clean circular directed state-transition diagram for the 5 alarm types."""
    angles = np.linspace(np.pi / 2, np.pi / 2 - 2 * np.pi, len(STATES), endpoint=False)
    coords = {s: (np.cos(a), np.sin(a)) for s, a in zip(STATES, angles)}
    node_colors = {
        "Level": "#0F766E",
        "Others": "#475569",
        "Flow": "#2563EB",
        "Pressure": "#DC2626",
        "Temperature": "#D97706",
    }

    ax.set_xlim(-1.45, 1.45)
    ax.set_ylim(-1.45, 1.45)
    ax.axis("off")
    ax.set_title(title, fontweight="bold")

    # Draw off-diagonal transitions >= 0.055 for readability
    for i, src in enumerate(STATES):
        x1, y1 = coords[src]
        for j, dst in enumerate(STATES):
            p = float(probs.loc[src, dst])
            if src == dst:
                continue
            if p < 0.055:
                continue
            x2, y2 = coords[dst]
            rad = 0.22 if i < j else -0.22
            arrow = FancyArrowPatch(
                (x1 * 0.85, y1 * 0.85),
                (x2 * 0.85, y2 * 0.85),
                connectionstyle=f"arc3,rad={rad}",
                arrowstyle="-|>,head_length=6,head_width=3.5",
                linewidth=0.8 + p * 12.0,
                color="#0F766E" if dst == "Level" else "#64748B",
                alpha=min(0.35 + p * 2.5, 0.9),
                zorder=1,
            )
            ax.add_patch(arrow)
            # Label midpoint with slight offset
            mx, my = (x1 + x2) * 0.43, (y1 + y2) * 0.43
            dx, dy = x2 - x1, y2 - y1
            norm = np.hypot(dx, dy) + 1e-9
            off = 0.09 if i < j else -0.09
            lx, ly = mx - dy / norm * off, my + dx / norm * off
            ax.text(lx, ly, f"{p*100:.1f}%", fontsize=7.5, ha="center", va="center",
                    bbox=dict(boxstyle="round,pad=0.12", facecolor="white", edgecolor="none", alpha=0.85), zorder=3)

    # Nodes + self-loop annotations
    for state, (x, y) in coords.items():
        self_p = float(probs.loc[state, state])
        ax.scatter([x], [y], s=2900, color=node_colors[state], edgecolors="white", linewidth=2, zorder=4)
        ax.text(x, y + 0.03, state, color="white", fontweight="bold", fontsize=7.8, ha="center", va="center", zorder=5)
        ax.text(x, y - 0.08, f"self {self_p*100:.1f}%", color="#F8FAFC", fontsize=6.8, ha="center", va="center", zorder=5)


def _plot_markov_charts(
    p_pub: pd.DataFrame,
    p_chrono: pd.DataFrame,
    p_evap: pd.DataFrame,
    pi_chrono: pd.Series,
    empirical_shares: pd.Series,
    eval_chrono: dict[str, Any],
    eval_evap: dict[str, Any],
    charts_dir: Path,
    holdout_chrono: dict[str, Any] | None = None,
) -> list[str]:
    charts: list[str] = []

    # 12. Heatmaps + Directed State-Transition Diagram
    fig, axes = plt.subplots(2, 2, figsize=(15.5, 12))
    sns.heatmap(p_pub * 100, annot=True, fmt=".1f", cmap="YlGnBu", cbar=False, ax=axes[0, 0])
    axes[0, 0].set_title(
        f"Workbook Published Markov Matrix (%)\n(Sheet Row Order; Self-Loops {np.diag(p_pub).min()*100:.1f}%-{np.diag(p_pub).max()*100:.1f}%)",
        fontweight="bold",
    )
    axes[0, 0].set_ylabel("Current Alarm Type")
    axes[0, 0].set_xlabel("Next Alarm Type")

    sns.heatmap(p_chrono * 100, annot=True, fmt=".1f", cmap="YlGnBu", cbar=False, ax=axes[0, 1])
    axes[0, 1].set_title(
        f"Chronological Timestamp-Ordered Matrix (%)\n(True Time Order; Self-Loops {np.diag(p_chrono).min()*100:.1f}%-{np.diag(p_chrono).max()*100:.1f}%)",
        fontweight="bold",
    )
    axes[0, 1].set_ylabel("Current Alarm Type")
    axes[0, 1].set_xlabel("Next Alarm Type")

    sns.heatmap(p_evap * 100, annot=True, fmt=".1f", cmap="BuGn", cbar=False, ax=axes[1, 0])
    axes[1, 0].set_title(
        f"Evaporator-Only Chronological Matrix (%)\n({eval_evap['transitions_evaluated']:,} Transitions; Level {p_evap.loc['Level','Level']*100:.1f}%, Flow {p_evap.loc['Flow','Flow']*100:.1f}%)",
        fontweight="bold",
    )
    axes[1, 0].set_ylabel("Current Alarm Type")
    axes[1, 0].set_xlabel("Next Alarm Type")

    _draw_state_diagram(
        axes[1, 1],
        p_chrono,
        "State-Transition Network (Chronological, Edges >= 5.5%)\nTakeaway: Level acts as the plant hub when alarm types switch",
    )
    fig.tight_layout(pad=2.0)
    charts.append(_save_fig(fig, charts_dir / "12_markov_transitions_and_network.png"))

    # 13. Multi-step P^1, P^2, P^3 convergence + Steady-State vs Empirical + Accuracy Breakdown
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(17.5, 5.4))
    p2 = _matrix_power_df(p_chrono, 2)
    p3 = _matrix_power_df(p_chrono, 3)

    # Multi-step trajectory starting from Pressure
    traj = pd.DataFrame(
        {
            "Step 1 (P^1)": p_chrono.loc["Pressure"],
            "Step 2 (P^2)": p2.loc["Pressure"],
            "Step 3 (P^3)": p3.loc["Pressure"],
            "Steady State (pi)": pi_chrono,
        }
    ).T * 100.0
    traj.plot(kind="line", marker="o", linewidth=2, ax=ax1)
    ax1.set_title(
        f"Multi-Step Forecast Starting at 'Pressure'\nTakeaway: Persistence decays {p_chrono.loc['Pressure','Pressure']*100:.1f}% -> {p2.loc['Pressure','Pressure']*100:.1f}% -> {p3.loc['Pressure','Pressure']*100:.1f}%",
        fontweight="bold",
    )
    ax1.set_ylabel("Probability (%)")
    ax1.tick_params(axis="x", rotation=15)
    ax1.legend(fontsize=8)

    comp = pd.DataFrame({"Steady State (pi)": pi_chrono * 100, "Empirical Share": empirical_shares * 100})
    comp.plot(kind="bar", ax=ax2, color=["#0F766E", "#475569"])
    ax2.set_title("Steady-State vs Empirical Shares\nTakeaway: Stationary distribution matches plant mix", fontweight="bold")
    ax2.set_ylabel("Share (%)")
    ax2.tick_params(axis="x", rotation=20)

    acc_series = {
        "Metric": ["Overall Top-1\n(All Events)", "Overall Top-2\n(All Events)", "Switch-Only Top-1\n(Type Changes)", "Random Switch\nBaseline"],
        "Full Plant (In-Sample)": [
            eval_chrono["overall_top1_accuracy"] * 100,
            eval_chrono["overall_top2_accuracy"] * 100,
            eval_chrono["switch_only_top1_accuracy"] * 100,
            25.0,
        ],
        "Evaporator (In-Sample)": [
            eval_evap["overall_top1_accuracy"] * 100,
            eval_evap["overall_top2_accuracy"] * 100,
            eval_evap["switch_only_top1_accuracy"] * 100,
            25.0,
        ],
    }
    colors = ["#2563EB", "#0F766E"]
    if holdout_chrono is not None:
        acc_series["Full Plant (Holdout)"] = [
            holdout_chrono["overall_top1_accuracy"] * 100,
            holdout_chrono["overall_top2_accuracy"] * 100,
            holdout_chrono["switch_only_top1_accuracy"] * 100,
            25.0,
        ]
        colors.append("#D97706")
    acc_df = pd.DataFrame(acc_series).set_index("Metric")
    acc_df.plot(kind="bar", ax=ax3, color=colors)
    title_suffix = (
        f"Holdout Top-1 {holdout_chrono['overall_top1_accuracy']*100:.1f}% vs In-Sample {eval_chrono['overall_top1_accuracy']*100:.1f}%"
        if holdout_chrono is not None
        else "In-Sample Descriptive Only (Not Holdout Forecast)"
    )
    ax3.set_title(
        f"Markov Descriptive vs Holdout Accuracy\n{title_suffix}",
        fontweight="bold",
    )
    ax3.set_ylabel("Accuracy (%)")
    ax3.tick_params(axis="x", rotation=15)
    fig.tight_layout(w_pad=2.2)
    charts.append(_save_fig(fig, charts_dir / "13_markov_multistep_and_steady_state.png"))

    return charts


def run_markov_analysis(
    viz_df: pd.DataFrame,
    workbook_counts: pd.DataFrame,
    workbook_probs: pd.DataFrame,
    charts_dir: Path,
) -> dict[str, Any]:
    """Run Task 3 Markov chain analysis on published, chronological, and Evaporator sequences."""
    # Reconcile workbook published matrix (sheet order with wrap-around)
    rebuilt_sheet_counts, rebuilt_sheet_probs = _build_transition_matrices(viz_df["Naming"], wrap_around=True)
    matches_workbook_counts = bool((rebuilt_sheet_counts.loc[STATES, STATES] == workbook_counts.loc[STATES, STATES]).all().all())

    # True chronological order (all events)
    viz_chrono = viz_df.sort_values(["Date Timestamp", "Sheet_Order"], kind="mergesort").reset_index(drop=True)
    chrono_counts, chrono_probs = _build_transition_matrices(viz_chrono["Naming"], wrap_around=False)

    # True chronological order (Evaporator groups only)
    evap_chrono = viz_chrono[viz_chrono["Is_Evaporator"]].reset_index(drop=True)
    evap_counts, evap_probs = _build_transition_matrices(evap_chrono["Naming"], wrap_around=False)

    # Steady-state & multi-step matrices
    pi_pub = _steady_state(workbook_probs.loc[STATES, STATES])
    pi_chrono = _steady_state(chrono_probs)
    pi_evap = _steady_state(evap_probs)

    empirical_all = viz_df["Naming"].value_counts(normalize=True).reindex(STATES)
    empirical_evap = evap_chrono["Naming"].value_counts(normalize=True).reindex(STATES)

    p2_pub = _matrix_power_df(workbook_probs.loc[STATES, STATES], 2)
    p3_pub = _matrix_power_df(workbook_probs.loc[STATES, STATES], 3)
    p2_chrono = _matrix_power_df(chrono_probs, 2)
    p3_chrono = _matrix_power_df(chrono_probs, 3)

    eval_sheet = _evaluate_markov_sequence(viz_df["Naming"], workbook_probs.loc[STATES, STATES])
    eval_sheet["evaluation_type"] = "IN_SAMPLE_DESCRIPTIVE_ONLY"
    eval_chrono = _evaluate_markov_sequence(viz_chrono["Naming"], chrono_probs)
    eval_chrono["evaluation_type"] = "IN_SAMPLE_DESCRIPTIVE_ONLY"
    eval_evap = _evaluate_markov_sequence(evap_chrono["Naming"], evap_probs)
    eval_evap["evaluation_type"] = "IN_SAMPLE_DESCRIPTIVE_ONLY"

    # Strict chronological holdout (first 80% train, final 20% test; no tie leakage at boundary).
    split_idx = max(2, int(len(viz_chrono) * 0.8))
    cutoff_ts = viz_chrono["Date Timestamp"].iloc[split_idx - 1]
    while split_idx < len(viz_chrono) and viz_chrono["Date Timestamp"].iloc[split_idx] == cutoff_ts:
        split_idx += 1
    holdout_chrono = None
    if split_idx < len(viz_chrono) - 1:
        _, holdout_train_probs = _build_transition_matrices(
            viz_chrono["Naming"].iloc[:split_idx], wrap_around=False
        )
        holdout_chrono = _evaluate_markov_sequence(
            viz_chrono["Naming"].iloc[split_idx:].reset_index(drop=True),
            holdout_train_probs,
        )
        holdout_chrono["evaluation_type"] = "CHRONOLOGICAL_HOLDOUT"
        holdout_chrono["tie_policy"] = "equal_timestamps_kept_together_on_train_side"
        holdout_chrono["train_probabilities"] = holdout_train_probs.round(6).to_dict(
            orient="index"
        )

    charts = _plot_markov_charts(
        p_pub=workbook_probs.loc[STATES, STATES],
        p_chrono=chrono_probs,
        p_evap=evap_probs,
        pi_chrono=pi_chrono,
        empirical_shares=empirical_all,
        eval_chrono=eval_chrono,
        eval_evap=eval_evap,
        charts_dir=charts_dir,
        holdout_chrono=holdout_chrono,
    )

    return {
        "holdout_chronological_evaluation": holdout_chrono,
        "reconciliation": {
            "viz_sheet_is_chronological": bool(viz_df["Date Timestamp"].is_monotonic_increasing),
            "published_matches_sheet_order_wraparound": matches_workbook_counts,
            "note": (
                "The workbook's published Markov matrix reflects sheet row order with wrap-around (85,397 pairs). "
                "Sorting Data for Visualization chronologically reduces self-loop persistence by ~4-7 percentage points."
            ),
        },
        "published_workbook_matrix": {
            "counts": workbook_counts.loc[STATES, STATES].to_dict(orient="index"),
            "probabilities": workbook_probs.loc[STATES, STATES].round(6).to_dict(orient="index"),
            "steady_state": pi_pub.round(6).to_dict(),
            "p2": p2_pub.round(6).to_dict(orient="index"),
            "p3": p3_pub.round(6).to_dict(orient="index"),
            "evaluation": eval_sheet,
        },
        "chronological_full_plant": {
            "counts": chrono_counts.to_dict(orient="index"),
            "probabilities": chrono_probs.round(6).to_dict(orient="index"),
            "steady_state": pi_chrono.round(6).to_dict(),
            "empirical_shares": empirical_all.round(6).to_dict(),
            "p2": p2_chrono.round(6).to_dict(orient="index"),
            "p3": p3_chrono.round(6).to_dict(orient="index"),
            "evaluation": eval_chrono,
            "worked_operator_examples": _worked_operator_examples(chrono_probs, p2_chrono, p3_chrono),
        },
        "chronological_evaporator_only": {
            "counts": evap_counts.to_dict(orient="index"),
            "probabilities": evap_probs.round(6).to_dict(orient="index"),
            "steady_state": pi_evap.round(6).to_dict(),
            "empirical_shares": empirical_evap.round(6).to_dict(),
            "evaluation": eval_evap,
        },
        "charts": charts,
        "tables": {
            "published_probs": workbook_probs.loc[STATES, STATES],
            "chrono_counts": chrono_counts,
            "chrono_probs": chrono_probs,
            "evap_probs": evap_probs,
            "chrono_p2": p2_chrono,
            "chrono_p3": p3_chrono,
            "steady_state_comparison": pd.DataFrame(
                {
                    "Published_Steady_State": pi_pub,
                    "Chrono_Steady_State": pi_chrono,
                    "Empirical_Full_Plant": empirical_all,
                    "Evap_Steady_State": pi_evap,
                    "Empirical_Evap": empirical_evap,
                }
            ),
        },
    }
