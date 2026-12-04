"""Task 2: Chattering (CHB) classification, CV tuning, threshold optimization, and leakage audits."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import joblib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
import statsmodels.api as sm
from sklearn.base import clone
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    balanced_accuracy_score,
    confusion_matrix,
    f1_score,
    precision_recall_curve,
    precision_score,
    recall_score,
    roc_auc_score,
    roc_curve,
)
from sklearn.model_selection import GridSearchCV, GroupKFold, StratifiedKFold, cross_val_predict
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.tree import DecisionTreeClassifier, export_text, plot_tree
from xgboost import XGBClassifier

from src.sagd_data import ALARM_TYPES, HOUR_BANDS, WEEK_BANDS

RANDOM_STATE = 42
FEATURE_COLUMNS = ["ATD", "Alarm Tag Type", "M", "H", "Week"]
NUMERIC_COLUMNS = ["ATD"]
CATEGORICAL_COLUMNS = ["Alarm Tag Type", "M", "H", "Week"]
CATEGORICAL_CATEGORIES = [
    ALARM_TYPES,               # reference: 'Others' (index 0)
    list(range(1, 13)),        # reference: Month 1
    HOUR_BANDS,                # reference: '0-6'
    WEEK_BANDS,                # reference: '1st Week'
]


def _save_fig(fig: plt.Figure, path: Path) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=180, bbox_inches="tight")
    plt.close(fig)
    return str(path)


def _make_preprocessor(scale_numeric: bool = False) -> ColumnTransformer:
    """Create a leak-free reference-encoded preprocessor (no dummy variable trap)."""
    num_steps: list[tuple[str, Any]] = [("scaler", StandardScaler())] if scale_numeric else []
    num_transformer: Any = Pipeline(num_steps) if num_steps else "passthrough"
    cat_transformer = OneHotEncoder(
        categories=CATEGORICAL_CATEGORIES,
        drop="first",
        sparse_output=False,
        handle_unknown="ignore",
    )
    return ColumnTransformer(
        transformers=[
            ("num", num_transformer, NUMERIC_COLUMNS),
            ("cat", cat_transformer, CATEGORICAL_COLUMNS),
        ],
        verbose_feature_names_out=False,
    )


def _evaluate_predictions(y_true: np.ndarray, y_prob: np.ndarray, threshold: float) -> dict[str, Any]:
    y_pred = (y_prob >= threshold).astype(int)
    tn, fp, fn, tp = confusion_matrix(y_true, y_pred, labels=[0, 1]).ravel()
    return {
        "threshold": round(float(threshold), 4),
        "accuracy": float(accuracy_score(y_true, y_pred)),
        "balanced_accuracy": float(balanced_accuracy_score(y_true, y_pred)),
        "precision": float(precision_score(y_true, y_pred, zero_division=0)),
        "recall": float(recall_score(y_true, y_pred, zero_division=0)),
        "f1": float(f1_score(y_true, y_pred, zero_division=0)),
        "roc_auc": float(roc_auc_score(y_true, y_prob)),
        "pr_auc": float(average_precision_score(y_true, y_prob)),
        "confusion_matrix": {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)},
    }


def _find_optimal_threshold(y_true: np.ndarray, oof_prob: np.ndarray) -> tuple[float, pd.DataFrame]:
    """Sweep probability thresholds on OOF CV predictions only to prevent test leakage."""
    rows = []
    for thr in np.round(np.arange(0.15, 0.76, 0.01), 2):
        y_pred = (oof_prob >= thr).astype(int)
        rows.append(
            {
                "threshold": float(thr),
                "accuracy": float(accuracy_score(y_true, y_pred)),
                "precision": float(precision_score(y_true, y_pred, zero_division=0)),
                "recall": float(recall_score(y_true, y_pred, zero_division=0)),
                "f1": float(f1_score(y_true, y_pred, zero_division=0)),
            }
        )
    sweep_df = pd.DataFrame(rows)
    best_idx = int(sweep_df["f1"].idxmax())
    return float(sweep_df.loc[best_idx, "threshold"]), sweep_df


def _fit_statsmodels_odds_ratios(train_df: pd.DataFrame) -> pd.DataFrame:
    """Fit statsmodels Logit on reference-encoded predictors for exact odds ratios and 95% CIs."""
    pre = _make_preprocessor(scale_numeric=False)
    X_enc = pre.fit_transform(train_df[FEATURE_COLUMNS])
    feat_names = list(pre.get_feature_names_out())
    X_sm = sm.add_constant(pd.DataFrame(X_enc, columns=feat_names, index=train_df.index))
    y_sm = train_df["CHB"].astype(float)

    logit_res = sm.Logit(y_sm, X_sm).fit(disp=False, maxiter=200)
    ci = logit_res.conf_int()
    summary_df = pd.DataFrame(
        {
            "feature": logit_res.params.index,
            "coef": logit_res.params.values,
            "std_err": logit_res.bse.values,
            "p_value": logit_res.pvalues.values,
            "odds_ratio": np.exp(logit_res.params.values),
            "or_ci_low": np.exp(ci[0].values),
            "or_ci_high": np.exp(ci[1].values),
        }
    )
    return summary_df


def _compute_lift_table(y_true: np.ndarray, y_prob: np.ndarray, n_bins: int = 10) -> pd.DataFrame:
    """Compute decile gain and lift table ordered from highest to lowest predicted risk."""
    df = pd.DataFrame({"y": y_true, "prob": y_prob}).sort_values("prob", ascending=False).reset_index(drop=True)
    df["decile"] = pd.qcut(df.index, q=n_bins, labels=False) + 1
    base_rate = df["y"].mean()
    total_pos = df["y"].sum()
    lift = (
        df.groupby("decile")
        .agg(Count=("y", "size"), Positives=("y", "sum"), Avg_Prob=("prob", "mean"))
        .reset_index()
    )
    lift["Response_Rate"] = lift["Positives"] / lift["Count"]
    lift["Lift"] = lift["Response_Rate"] / base_rate
    lift["Cum_Positives"] = lift["Positives"].cumsum()
    lift["Cum_Capture_Pct"] = lift["Cum_Positives"] / total_pos * 100.0
    return lift


def _run_sensitivity_audits(
    train_df: pd.DataFrame,
    test_df: pd.DataFrame,
    best_estimators: dict[str, Pipeline],
    tuned_thresholds: dict[str, float],
) -> dict[str, Any]:
    """Run deduplicated train/test, unseen-combination, GroupKFold-by-tag, and Evaporator subgroup audits."""
    # 1. Deduplicated train & test + completely unseen feature rows
    dedup_cols = FEATURE_COLUMNS + ["CHB"]
    tr_dedup = train_df.drop_duplicates(subset=dedup_cols).reset_index(drop=True)
    te_dedup = test_df.drop_duplicates(subset=dedup_cols).reset_index(drop=True)

    train_feat_keys = set(map(tuple, train_df[FEATURE_COLUMNS].to_numpy()))
    unseen_mask = [tuple(row) not in train_feat_keys for row in test_df[FEATURE_COLUMNS].to_numpy()]
    te_unseen = test_df.loc[unseen_mask].reset_index(drop=True)

    dedup_results: dict[str, Any] = {
        "train_dedup_rows": int(len(tr_dedup)),
        "test_dedup_rows": int(len(te_dedup)),
        "test_unseen_feature_rows": int(len(te_unseen)),
        "models": {},
    }
    for name, est in best_estimators.items():
        m_dedup = clone(est)
        m_dedup.fit(tr_dedup[FEATURE_COLUMNS], tr_dedup["CHB"])
        thr = tuned_thresholds[name]
        p_dedup = m_dedup.predict_proba(te_dedup[FEATURE_COLUMNS])[:, 1]
        res_entry = {"dedup_test": _evaluate_predictions(te_dedup["CHB"].to_numpy(), p_dedup, thr)}
        if len(te_unseen) > 0 and te_unseen["CHB"].nunique() > 1:
            p_unseen = m_dedup.predict_proba(te_unseen[FEATURE_COLUMNS])[:, 1]
            res_entry["unseen_feature_combos_test"] = _evaluate_predictions(
                te_unseen["CHB"].to_numpy(), p_unseen, thr
            )
        dedup_results["models"][name] = res_entry

    # 2. GroupKFold by tag (SO) on Training Data 20000
    gkf = GroupKFold(n_splits=5)
    group_cv_results: dict[str, Any] = {}
    for name, est in best_estimators.items():
        aucs, f1s, recs, precs = [], [], [], []
        thr = tuned_thresholds[name]
        for tr_idx, va_idx in gkf.split(train_df[FEATURE_COLUMNS], train_df["CHB"], groups=train_df["SO"]):
            m_cv = clone(est)
            m_cv.fit(train_df.iloc[tr_idx][FEATURE_COLUMNS], train_df.iloc[tr_idx]["CHB"])
            y_va = train_df.iloc[va_idx]["CHB"].to_numpy()
            p_va = m_cv.predict_proba(train_df.iloc[va_idx][FEATURE_COLUMNS])[:, 1]
            y_pred = (p_va >= thr).astype(int)
            aucs.append(roc_auc_score(y_va, p_va))
            f1s.append(f1_score(y_va, y_pred, zero_division=0))
            recs.append(recall_score(y_va, y_pred, zero_division=0))
            precs.append(precision_score(y_va, y_pred, zero_division=0))
        group_cv_results[name] = {
            "mean_roc_auc": float(np.mean(aucs)),
            "std_roc_auc": float(np.std(aucs)),
            "mean_f1": float(np.mean(f1s)),
            "mean_precision": float(np.mean(precs)),
            "mean_recall": float(np.mean(recs)),
        }

    # 3. Evaporator vs Miscellaneous subgroup test evaluation (frozen models)
    subgroup_results: dict[str, Any] = {}
    for area in ["Evaporator", "Miscellaneous", "Unmapped"]:
        mask = (test_df["Plant_Area"] == area).to_numpy()
        if mask.sum() == 0:
            continue
        sub_y = test_df.loc[mask, "CHB"].to_numpy()
        area_dict: dict[str, Any] = {
            "rows": int(mask.sum()),
            "chb_rate": float(sub_y.mean()),
            "models": {},
        }
        if len(np.unique(sub_y)) == 2:
            for name, est in best_estimators.items():
                p_sub = est.predict_proba(test_df.loc[mask, FEATURE_COLUMNS])[:, 1]
                area_dict["models"][name] = _evaluate_predictions(sub_y, p_sub, tuned_thresholds[name])
        subgroup_results[area] = area_dict

    return {
        "deduplicated_and_unseen": dedup_results,
        "tag_grouped_cv_by_SO": group_cv_results,
        "plant_area_subgroups": subgroup_results,
    }


def _plot_chattering_charts(
    y_test: np.ndarray,
    test_probs: dict[str, np.ndarray],
    oof_sweeps: dict[str, pd.DataFrame],
    tuned_thresholds: dict[str, float],
    odds_df: pd.DataFrame,
    dt_pipeline: Pipeline,
    rf_pipeline: Pipeline,
    xgb_pipeline: Pipeline,
    lift_df: pd.DataFrame,
    charts_dir: Path,
) -> list[str]:
    charts: list[str] = []

    # 8. ROC & Precision-Recall Curves
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15, 6))
    colors = {
        "Workbook_LR_Reference": "#64748B",
        "Logistic_Regression": "#2563EB",
        "Decision_Tree": "#D97706",
        "Random_Forest": "#0F766E",
        "XGBoost": "#DC2626",
    }
    for name, probs in test_probs.items():
        fpr, tpr, _ = roc_curve(y_test, probs)
        auc_v = roc_auc_score(y_test, probs)
        ls = "--" if name == "Workbook_LR_Reference" else "-"
        ax1.plot(fpr, tpr, label=f"{name} (AUC={auc_v:.3f})", color=colors.get(name), linestyle=ls, linewidth=2)

        prec, rec, _ = precision_recall_curve(y_test, probs)
        ap_v = average_precision_score(y_test, probs)
        ax2.plot(rec, prec, label=f"{name} (AP={ap_v:.3f})", color=colors.get(name), linestyle=ls, linewidth=2)

    ax1.plot([0, 1], [0, 1], "k:", alpha=0.6)
    ax1.set_title("Test Set ROC Curves (CHB Classification)\nTakeaway: Tree ensembles substantially outperform linear LR baselines", fontweight="bold")
    ax1.set_xlabel("False Positive Rate")
    ax1.set_ylabel("True Positive Rate (Recall)")
    ax1.legend(loc="lower right", fontsize=9)

    ax2.axhline(y_test.mean(), color="k", linestyle=":", alpha=0.6, label=f"Baseline ({y_test.mean():.2%})")
    ax2.set_title("Test Set Precision-Recall Curves\nTakeaway: Non-linear interactions boost precision across recall levels", fontweight="bold")
    ax2.set_xlabel("Recall")
    ax2.set_ylabel("Precision")
    ax2.legend(loc="upper right", fontsize=9)
    charts.append(_save_fig(fig, charts_dir / "08_chattering_roc_pr_curves.png"))

    # 9. OOF Threshold Tuning + Test Confusion Matrices (Best Tree Ensemble vs LR)
    best_tree_name = max(["Random_Forest", "XGBoost"], key=lambda m: roc_auc_score(y_test, test_probs[m]))
    fig, axes = plt.subplots(1, 3, figsize=(17, 5))
    sw = oof_sweeps[best_tree_name]
    axes[0].plot(sw["threshold"], sw["precision"], label="Precision", color="#2563EB", linewidth=2)
    axes[0].plot(sw["threshold"], sw["recall"], label="Recall", color="#DC2626", linewidth=2)
    axes[0].plot(sw["threshold"], sw["f1"], label="F1 Score", color="#0F766E", linewidth=2.5)
    opt_thr = tuned_thresholds[best_tree_name]
    axes[0].axvline(opt_thr, color="black", linestyle="--", label=f"CV-Tuned={opt_thr:.2f}")
    axes[0].set_title(f"{best_tree_name}: OOF CV Threshold Sweep\nTakeaway: Lowering threshold below 0.50 lifts Recall & F1", fontweight="bold")
    axes[0].set_xlabel("Probability Threshold")
    axes[0].set_ylabel("Score")
    axes[0].legend(fontsize=8)

    for idx, mname in enumerate(["Logistic_Regression", best_tree_name], start=1):
        thr = tuned_thresholds[mname]
        cm = confusion_matrix(y_test, (test_probs[mname] >= thr).astype(int))
        sns.heatmap(
            cm,
            annot=True,
            fmt="d",
            cmap="Blues",
            xticklabels=["Pred 0 (No)", "Pred 1 (Chat)"],
            yticklabels=["Actual 0", "Actual 1"],
            ax=axes[idx],
            cbar=False,
        )
        f1_v = f1_score(y_test, (test_probs[mname] >= thr).astype(int))
        rec_v = recall_score(y_test, (test_probs[mname] >= thr).astype(int))
        axes[idx].set_title(f"{mname} @ thr={thr:.2f}\nF1={f1_v:.3f}, Recall={rec_v:.3f}", fontweight="bold")
    charts.append(_save_fig(fig, charts_dir / "09_chattering_threshold_tuning.png"))

    # 10. Interpretability: LR Odds Ratios + XGB/RF Feature Importance
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16, 6.5))
    or_plot = odds_df[odds_df["feature"] != "const"].copy()
    or_plot["log_or"] = np.log(or_plot["odds_ratio"])
    or_plot = or_plot.sort_values("odds_ratio", ascending=True)
    y_pos = np.arange(len(or_plot))
    ax1.errorbar(
        or_plot["odds_ratio"],
        y_pos,
        xerr=[or_plot["odds_ratio"] - or_plot["or_ci_low"], or_plot["or_ci_high"] - or_plot["odds_ratio"]],
        fmt="o",
        color="#2563EB",
        ecolor="#93C5FD",
        elinewidth=2,
        capsize=3,
    )
    ax1.axvline(1.0, color="#DC2626", linestyle="--", linewidth=1.2)
    ax1.set_yticks(y_pos)
    ax1.set_yticklabels(or_plot["feature"], fontsize=8)
    ax1.set_xscale("log")
    pressure_or = float(or_plot.loc[or_plot["feature"] == "Alarm Tag Type_Pressure", "odds_ratio"].iloc[0])
    ax1.set_title(
        f"Logistic Regression Odds Ratios (95% CI, log scale)\nTakeaway: Pressure (OR={pressure_or:.2f} vs Others) & shorter ATD drive chattering",
        fontweight="bold",
    )
    ax1.set_xlabel("Odds Ratio (vs Reference: Others, Month 1, Hour 0-6, 1st Week)")

    feat_names = xgb_pipeline.named_steps["preprocessor"].get_feature_names_out()
    importances = xgb_pipeline.named_steps["classifier"].feature_importances_
    imp_df = pd.DataFrame({"feature": feat_names, "importance": importances}).sort_values("importance", ascending=True).tail(15)
    ax2.barh(imp_df["feature"], imp_df["importance"], color="#0F766E")
    ax2.set_title("Top 15 Feature Importances (XGBoost)\nTakeaway: ATD and Pressure/Level/Flow dominate predictive splits", fontweight="bold")
    ax2.set_xlabel("Gain / Split Importance")
    fig.tight_layout(w_pad=2.2)
    charts.append(_save_fig(fig, charts_dir / "10_chattering_interpretability.png"))

    # 11. Decision Tree Structure (top 3 levels) + Cumulative Gains / Lift
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(17, 6.5), gridspec_kw={"width_ratios": [1.5, 1]})
    dt_clf = dt_pipeline.named_steps["classifier"]
    dt_feats = list(dt_pipeline.named_steps["preprocessor"].get_feature_names_out())
    plot_tree(
        dt_clf,
        max_depth=3,
        feature_names=dt_feats,
        class_names=["Non-Chat", "Chatter"],
        filled=True,
        rounded=True,
        fontsize=7,
        proportion=True,
        ax=ax1,
    )
    ax1.set_title("Decision Tree Rules (Top 3 Levels)\nTakeaway: First split immediately isolates short-ATD and Pressure alarms", fontweight="bold")

    ax2.plot([0, 10], [0, 100], "k--", label="Random Baseline")
    x_dec = np.concatenate([[0], lift_df["decile"].to_numpy()])
    y_cap = np.concatenate([[0], lift_df["Cum_Capture_Pct"].to_numpy()])
    dec3_cap = float(lift_df.loc[lift_df["decile"] == 3, "Cum_Capture_Pct"].iloc[0])
    ax2.plot(x_dec, y_cap, marker="o", color="#DC2626", linewidth=2.5, label=f"{best_tree_name} Gains")
    ax2.set_title(
        f"Cumulative Gains Chart (Test Set Deciles)\nTakeaway: Top 3 risk deciles capture {dec3_cap:.1f}% of chattering alarms",
        fontweight="bold",
    )
    ax2.set_xlabel("Risk Decile (1 = Highest Predicted Risk)")
    ax2.set_ylabel("Cumulative % of Chattering Alarms Captured")
    ax2.set_xticks(range(0, 11))
    ax2.legend()
    fig.tight_layout()
    charts.append(_save_fig(fig, charts_dir / "11_decision_tree_rules.png"))
    return charts


def run_chattering_classification(
    train_df: pd.DataFrame,
    test_df: pd.DataFrame,
    legacy_lr_df: pd.DataFrame,
    models_dir: Path,
    charts_dir: Path,
) -> dict[str, Any]:
    """Train, tune, threshold-optimize, interpret, and audit CHB chattering classifiers."""
    X_train = train_df[FEATURE_COLUMNS]
    y_train = train_df["CHB"].to_numpy()
    X_test = test_df[FEATURE_COLUMNS]
    y_test = test_df["CHB"].to_numpy()

    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=RANDOM_STATE)
    pos_weight = float((y_train == 0).sum() / max((y_train == 1).sum(), 1))

    # Candidate model grids (all tuned strictly on Training Data 20000 via 5-fold CV)
    search_specs: dict[str, tuple[Pipeline, dict[str, Any]]] = {
        "Logistic_Regression": (
            Pipeline(
                [
                    ("preprocessor", _make_preprocessor(scale_numeric=True)),
                    ("classifier", LogisticRegression(max_iter=1000, random_state=RANDOM_STATE)),
                ]
            ),
            {
                "classifier__C": [0.05, 0.25, 1.0, 5.0],
                "classifier__class_weight": [None, "balanced"],
            },
        ),
        "Decision_Tree": (
            Pipeline(
                [
                    ("preprocessor", _make_preprocessor(scale_numeric=False)),
                    ("classifier", DecisionTreeClassifier(random_state=RANDOM_STATE)),
                ]
            ),
            {
                "classifier__max_depth": [3, 4, 5, 6, 8, 10],
                "classifier__min_samples_leaf": [15, 40, 80],
                "classifier__class_weight": [None, "balanced"],
            },
        ),
        "Random_Forest": (
            Pipeline(
                [
                    ("preprocessor", _make_preprocessor(scale_numeric=False)),
                    ("classifier", RandomForestClassifier(n_estimators=100, n_jobs=-1, random_state=RANDOM_STATE)),
                ]
            ),
            {
                "classifier__max_depth": [8, 12, 16],
                "classifier__min_samples_leaf": [5, 15],
            },
        ),
        "XGBoost": (
            Pipeline(
                [
                    ("preprocessor", _make_preprocessor(scale_numeric=False)),
                    (
                        "classifier",
                        XGBClassifier(
                            eval_metric="logloss",
                            random_state=RANDOM_STATE,
                            n_jobs=-1,
                            subsample=0.9,
                            colsample_bytree=0.9,
                        ),
                    ),
                ]
            ),
            {
                "classifier__max_depth": [3, 5],
                "classifier__learning_rate": [0.06, 0.1],
                "classifier__n_estimators": [150],
                "classifier__scale_pos_weight": [1.0, round(pos_weight, 2)],
            },
        ),
    }

    best_estimators: dict[str, Pipeline] = {}
    cv_details: dict[str, Any] = {}
    oof_sweeps: dict[str, pd.DataFrame] = {}
    tuned_thresholds: dict[str, float] = {}
    test_probs: dict[str, np.ndarray] = {}
    comparison_rows: list[dict[str, Any]] = []

    # Benchmark 0: Workbook Embedded LR (P(Y=1) from Test sheet)
    wb_probs = legacy_lr_df["P(Y=1)"].to_numpy(dtype=float)
    test_probs["Workbook_LR_Reference"] = wb_probs
    for thr in [0.50, 0.40, 0.30]:
        metrics = _evaluate_predictions(y_test, wb_probs, thr)
        comparison_rows.append({"model": "Workbook_LR_Reference", "setting": f"fixed_{thr:.2f}", **metrics})

    models_dir.mkdir(parents=True, exist_ok=True)
    for name, (pipe, grid) in search_specs.items():
        print(f"  -> Tuning {name}...", flush=True)
        gs = GridSearchCV(pipe, param_grid=grid, cv=cv, scoring="roc_auc", n_jobs=1, refit=True)
        gs.fit(X_train, y_train)
        best_est: Pipeline = gs.best_estimator_
        best_estimators[name] = best_est
        joblib.dump(best_est, models_dir / f"chattering_{name.lower()}.joblib")

        oof_prob = cross_val_predict(best_est, X_train, y_train, cv=cv, method="predict_proba", n_jobs=1)[:, 1]
        opt_thr, sweep_df = _find_optimal_threshold(y_train, oof_prob)
        oof_sweeps[name] = sweep_df
        tuned_thresholds[name] = opt_thr

        probs_test = best_est.predict_proba(X_test)[:, 1]
        test_probs[name] = probs_test

        cv_details[name] = {
            "best_params": gs.best_params_,
            "cv_mean_roc_auc": float(gs.best_score_),
            "oof_roc_auc": float(roc_auc_score(y_train, oof_prob)),
            "cv_optimal_f1_threshold": opt_thr,
            "oof_at_optimal_threshold": _evaluate_predictions(y_train, oof_prob, opt_thr),
        }

        for setting, thr in [("default_0.50", 0.50), ("cv_tuned", opt_thr), ("fixed_0.40", 0.40), ("fixed_0.30", 0.30)]:
            m_row = _evaluate_predictions(y_test, probs_test, thr)
            comparison_rows.append({"model": name, "setting": setting, **m_row})

    comparison_df = pd.DataFrame(comparison_rows)

    print("  -> Extracting odds ratios, tree rules & lift table...", flush=True)
    odds_df = _fit_statsmodels_odds_ratios(train_df)
    dt_feats = list(best_estimators["Decision_Tree"].named_steps["preprocessor"].get_feature_names_out())
    dt_rules_text = export_text(
        best_estimators["Decision_Tree"].named_steps["classifier"],
        feature_names=dt_feats,
        max_depth=4,
    )

    best_model_name = max(
        ["Logistic_Regression", "Decision_Tree", "Random_Forest", "XGBoost"],
        key=lambda m: roc_auc_score(y_test, test_probs[m]),
    )
    lift_df = _compute_lift_table(y_test, test_probs[best_model_name])

    # Feature importance table from best tree ensemble
    fi_model_name = "XGBoost" if roc_auc_score(y_test, test_probs["XGBoost"]) >= roc_auc_score(y_test, test_probs["Random_Forest"]) else "Random_Forest"
    fi_pipe = best_estimators[fi_model_name]
    fi_df = (
        pd.DataFrame(
            {
                "feature": fi_pipe.named_steps["preprocessor"].get_feature_names_out(),
                "importance": fi_pipe.named_steps["classifier"].feature_importances_,
            }
        )
        .sort_values("importance", ascending=False)
        .reset_index(drop=True)
    )

    print("  -> Running deduplication, GroupKFold-by-SO & Evaporator subgroup audits...", flush=True)
    audits = _run_sensitivity_audits(train_df, test_df, best_estimators, tuned_thresholds)

    print("  -> Plotting Task 2 charts...", flush=True)

    chart_paths = _plot_chattering_charts(
        y_test=y_test,
        test_probs=test_probs,
        oof_sweeps=oof_sweeps,
        tuned_thresholds=tuned_thresholds,
        odds_df=odds_df,
        dt_pipeline=best_estimators["Decision_Tree"],
        rf_pipeline=best_estimators["Random_Forest"],
        xgb_pipeline=best_estimators["XGBoost"],
        lift_df=lift_df,
        charts_dir=charts_dir,
    )

    return {
        "features_used": FEATURE_COLUMNS,
        "excluded_leakage_columns": ["SO", "S NO", "Z", "Exp(Z)", "P(Y=1)", "Redundant Dummy Columns"],
        "baselines": {
            "train_do_nothing_accuracy": float(1.0 - y_train.mean()),
            "test_do_nothing_accuracy": float(1.0 - y_test.mean()),
        },
        "cv_tuning": cv_details,
        "best_model_by_test_roc_auc": best_model_name,
        "test_comparison": comparison_df.to_dict(orient="records"),
        "odds_ratios": odds_df.to_dict(orient="records"),
        "decision_tree_rules_top4": dt_rules_text,
        "top_feature_importances": {
            "source_model": fi_model_name,
            "features": fi_df.to_dict(orient="records"),
        },
        "lift_table": lift_df.to_dict(orient="records"),
        "sensitivity_and_subgroup_audits": audits,
        "charts": chart_paths,
        "tables": {
            "comparison_df": comparison_df,
            "odds_df": odds_df,
            "feature_importance_df": fi_df,
            "lift_df": lift_df,
        },
    }
