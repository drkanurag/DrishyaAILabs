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


def _chronological_holdout(df: pd.DataFrame):
    """Split timestamp groups before fitting; mixed ties break adjacency."""
    groups = []
    for at, block in df.groupby("Date Timestamp", sort=True):
        types = block["Naming"].dropna().unique()
        groups.append(
            (at, types[0] if len(types) == 1 and types[0] in STATES else None)
        )
    split = len(groups) * 4 // 5
    train, holdout = groups[:split], groups[split:]

    def pairs(seq):
        return [
            (a, b)
            for (_, a), (_, b) in zip(seq, seq[1:])
            if a is not None and b is not None
        ]

    counts = pd.DataFrame(0, index=STATES, columns=STATES, dtype=int)
    train_pairs, test_pairs = pairs(train), pairs(holdout)
    for a, b in train_pairs:
        counts.loc[a, b] += 1
    freq = counts.sum(axis=0)
    fallback = (
        freq / freq.sum() if freq.sum() else pd.Series(1 / len(STATES), index=STATES)
    )
    probs = counts.div(counts.sum(axis=1).replace(0, np.nan), axis=0).fillna(fallback)
    top = {
        state: probs.loc[state]
        .sort_values(ascending=False, kind="stable")
        .index.tolist()
        for state in STATES
    }
    switches = [(a, b) for a, b in test_pairs if a != b]
    targets = {a: next(b for b in top[a] if b != a) for a in STATES}
    baseline = str(freq.idxmax()) if freq.sum() else None

    def rate(values):
        return sum(values) / len(values) if values else None

    return (
        counts,
        probs,
        {
            "method": "Chronological group holdout; no wraparound or inferred tie order.",
            "train_end": str(train[-1][0]) if train else None,
            "holdout_start": str(holdout[0][0]) if holdout else None,
            "train_pairs": len(train_pairs),
            "transitions_evaluated": len(test_pairs),
            "mixed_or_unknown_timestamp_groups": sum(v is None for _, v in groups),
            "persistence_rate": rate([a == b for a, b in test_pairs]),
            "frequency_baseline_state": baseline,
            "frequency_baseline_accuracy": rate([b == baseline for _, b in test_pairs])
            if baseline
            else None,
            "switch_rate": rate([a != b for a, b in test_pairs]),
            "overall_top1_accuracy": rate([top[a][0] == b for a, b in test_pairs]),
            "overall_top2_accuracy": rate([b in top[a][:2] for a, b in test_pairs]),
            "switch_only_top1_accuracy": rate([targets[a] == b for a, b in switches]),
            "switch_only_random_baseline": 0.25,
            "switch_prediction_targets": targets,
        },
    )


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
        f"Chronological Timestamp-Ordered Matrix (%)\n(Training Timestamp Groups; Self-Loops {np.diag(p_chrono).min()*100:.1f}%-{np.diag(p_chrono).max()*100:.1f}%)",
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
        "State-Transition Network (Chronological, Edges >= 5.5%)",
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
    ax2.set_title("Steady-State vs Empirical Shares", fontweight="bold")
    ax2.set_ylabel("Share (%)")
    ax2.tick_params(axis="x", rotation=20)

    acc_df = pd.DataFrame(
        {
            "Metric": ["Overall Top-1\n(All Events)", "Overall Top-2\n(All Events)", "Switch-Only Top-1\n(Type Changes)", "Random Switch\nBaseline"],
            "Full Plant": [
                (eval_chrono["overall_top1_accuracy"] if eval_chrono["overall_top1_accuracy"] is not None else np.nan) * 100,
                (eval_chrono["overall_top2_accuracy"] if eval_chrono["overall_top2_accuracy"] is not None else np.nan) * 100,
                (eval_chrono["switch_only_top1_accuracy"] if eval_chrono["switch_only_top1_accuracy"] is not None else np.nan) * 100,
                25.0,
            ],
            "Evaporator": [
                (eval_evap["overall_top1_accuracy"] if eval_evap["overall_top1_accuracy"] is not None else np.nan) * 100,
                (eval_evap["overall_top2_accuracy"] if eval_evap["overall_top2_accuracy"] is not None else np.nan) * 100,
                (eval_evap["switch_only_top1_accuracy"] if eval_evap["switch_only_top1_accuracy"] is not None else np.nan) * 100,
                25.0,
            ],
        }
    ).set_index("Metric")
    acc_df.plot(kind="bar", ax=ax3, color=["#2563EB", "#0F766E"])
    ax3.set_title(
        "Chronological Holdout Prediction Accuracy",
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
    rebuilt_sheet_counts, rebuilt_sheet_probs = _build_transition_matrices(
        viz_df["Naming"], wrap_around=True
    )
    matches_workbook_counts = bool(
        (
            rebuilt_sheet_counts.loc[STATES, STATES]
            == workbook_counts.loc[STATES, STATES]
        )
        .all()
        .all()
    )

    chrono_counts, chrono_probs, eval_chrono = _chronological_holdout(viz_df)
    evap_chrono = viz_df[viz_df["Is_Evaporator"]]
    evap_counts, evap_probs, eval_evap = _chronological_holdout(evap_chrono)
    keys = ["Date Timestamp", "TagName", "Severity", "Grouping of Alarms", "Naming"]
    repeated = viz_df.duplicated(keys)
    _, _, eval_dedup = _chronological_holdout(viz_df.loc[~repeated])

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

    charts = _plot_markov_charts(
        p_pub=workbook_probs.loc[STATES, STATES],
        p_chrono=chrono_probs,
        p_evap=evap_probs,
        pi_chrono=pi_chrono,
        empirical_shares=empirical_all,
        eval_chrono=eval_chrono,
        eval_evap=eval_evap,
        charts_dir=charts_dir,
    )

    return {
        "reconciliation": {
            "viz_sheet_is_chronological": bool(
                viz_df["Date Timestamp"].is_monotonic_increasing
            ),
            "published_matches_sheet_order_wraparound": matches_workbook_counts,
            "note": (
                "Published workbook and reconstructed sheet-order counts are descriptive. "
                "Predictive metrics use strict chronological holdout without wraparound."
            ),
        },
        "published_workbook_matrix": {
            "counts": workbook_counts.loc[STATES, STATES].to_dict(orient="index"),
            "probabilities": workbook_probs.loc[STATES, STATES]
            .round(6)
            .to_dict(orient="index"),
            "steady_state": pi_pub.round(6).to_dict(),
            "p2": p2_pub.round(6).to_dict(orient="index"),
            "p3": p3_pub.round(6).to_dict(orient="index"),
            "evaluation": None,
        },
        "sheet_order_reconstruction": {
            "counts": rebuilt_sheet_counts.to_dict(orient="index"),
            "probabilities": rebuilt_sheet_probs.round(6).to_dict(orient="index"),
            "wraparound_used_for_reconciliation_only": True,
        },
        "duplicate_sensitivity": {
            "exact_repeated_rows": int(repeated.sum()),
            "holdout_without_exact_repeats": eval_dedup,
        },
        "chronological_full_plant": {
            "counts": chrono_counts.to_dict(orient="index"),
            "probabilities": chrono_probs.round(6).to_dict(orient="index"),
            "steady_state": pi_chrono.round(6).to_dict(),
            "empirical_shares": empirical_all.round(6).to_dict(),
            "p2": p2_chrono.round(6).to_dict(orient="index"),
            "p3": p3_chrono.round(6).to_dict(orient="index"),
            "evaluation": eval_chrono,
            "worked_operator_examples": _worked_operator_examples(
                chrono_probs, p2_chrono, p3_chrono
            ),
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
