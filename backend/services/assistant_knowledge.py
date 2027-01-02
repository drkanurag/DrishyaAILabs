"""Approved, minimized project-specific knowledge base and static evaluation artifact loader.

Contains ONLY approved project definitions, methodology summaries, KPI targets,
and verified evaluation figures from committed JSON reports. Does NOT contain
or expose the copyrighted IM009B workbook or IIMB case-study PDF text.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[2]
MODEL_COMPARISON_PATH = (
    ROOT_DIR / "reports" / "sagd_retraining" / "model_comparison.json"
)
DATASET_MANIFEST_PATH = (
    ROOT_DIR / "reports" / "sagd_retraining" / "dataset_manifest.json"
)
SAGD_SUMMARY_PATH = ROOT_DIR / "reports" / "sagd_alarm_intelligence_summary.json"


@lru_cache(maxsize=8)
def _load_json(path_str: str, mtime_ns: int) -> dict[str, Any]:
    return json.loads(Path(path_str).read_text(encoding="utf-8"))


def _safe_json(path: Path) -> dict[str, Any] | None:
    try:
        stat = path.stat()
        return _load_json(str(path.resolve()), stat.st_mtime_ns)
    except (OSError, ValueError):
        return None


def get_model_evaluation_payload() -> dict[str, Any]:
    """Return verified, read-only model comparison metrics from committed reports."""
    comp = _safe_json(MODEL_COMPARISON_PATH)
    manifest = _safe_json(DATASET_MANIFEST_PATH)
    summary = _safe_json(SAGD_SUMMARY_PATH)

    chattering_models: list[dict[str, Any]] = []
    if comp and isinstance(comp.get("models"), dict):
        labels = {
            "logistic_regression": "Logistic Regression",
            "decision_tree": "Decision Tree",
            "random_forest": "Random Forest",
            "gradient_boosting": "Gradient Boosting",
            "xgboost": "XGBoost",
        }
        for key, label in labels.items():
            entry = comp["models"].get(key)
            if not entry:
                continue
            val = entry.get("validation_default_threshold", {})
            test = entry.get("test_default_threshold", {})
            chattering_models.append(
                {
                    "id": key,
                    "name": label,
                    "validation": val,
                    "test_sheet_overlapping": test,
                    "threshold_selection": entry.get("threshold_selection", {}),
                    "recommended_experimental": key == comp.get("recommended_model"),
                    "deployment_eligible": False,
                }
            )

    chb_profile = None
    audit_info = None
    if summary:
        audit_info = summary.get("audit")
        chb_profile = summary.get("task1_descriptive", {}).get("chattering_profile")

    return {
        "dataset_version": comp.get("dataset_version") if comp else None,
        "protocol": comp.get("protocol") if comp else None,
        "recommended_model": "decision_tree",
        "deployment_allowed": False,
        "chattering_classification": {
            "models": chattering_models,
            "data_quality": manifest.get("duplicate_handling") if manifest else None,
            "duplicate_findings": manifest.get("duplicate_findings") if manifest else None,
            "midterm_comparison": {
                "note": (
                    "Earlier midterm Decision Tree reported 87.1% recall and 51.2% precision "
                    "under a different row-level preparation protocol. The stricter end-term "
                    "grouped-by-tag validation (SO, no shared tags across splits) removes "
                    "overlapping patterns and conflicting labels, yielding 63.0% recall and "
                    "77.8% specificity at threshold 0.50 (TP=87, FN=51, FP=723, TN=2,528)."
                ),
                "overlapping_test_sheet_warning": (
                    "The designated workbook test sheet shares 1,485 predictor rows and ~99% "
                    "of tags with training. Decision Tree's 95.5% recall on that sheet is NOT "
                    "independent validation evidence."
                ),
            },
            "chb_profile": chb_profile,
        },
        "flood_forecast_research": {
            "status": "PRESENTATION_REPORTED_NOT_REPRODUCED",
            "models_evaluated": ["Logistic Regression", "Random Forest", "XGBoost"],
            "recorded_xgboost_test_recall": 0.533,
            "recorded_xgboost_detected": "153 of 287 recorded flood targets",
            "operational_enabled": False,
            "note": (
                "Experimental research result reported in the final presentation. "
                "The exact benchmark script is not committed in this repository, so "
                "these figures are labeled presentation-reported rather than newly reproduced."
            ),
        },
        "next_alarm_category": {
            "status": "BELOW_TARGET_EXPERIMENTAL_ONLY",
            "target_accuracy": 0.75,
            "operational_enabled": False,
            "end_term_presentation_comparison": [
                {"model": "Markov Chain", "accuracy": 0.664, "notes": "Ties persistence"},
                {"model": "Persistence Baseline", "accuracy": 0.664, "notes": "Repeat current category"},
                {"model": "Random Forest", "accuracy": 0.659, "notes": "Experimental"},
                {"model": "Multiclass Logistic Regression", "accuracy": 0.653, "notes": "Experimental"},
                {"model": "Majority Baseline", "accuracy": 0.324, "notes": "Always predict Level"},
            ],
            "earlier_chronological_note": (
                "Earlier full-workbook chronological in-sample Markov evaluation recorded "
                "66.5% top-1 accuracy (85,396 transitions) vs ~36.7% Level share, and an "
                "80/20 split protocol recorded ~66.3% vs 32.6% majority baseline. Neither "
                "outperforms persistence or reaches the 75% target."
            ),
            "note": (
                "Different evaluation protocols are kept separate. Do not mix in-sample, "
                "presentation-reported, and holdout results."
            ),
        },
        "audit_summary": audit_info,
        "source_artifacts": [
            "reports/sagd_retraining/model_comparison.json",
            "reports/sagd_retraining/dataset_manifest.json",
            "reports/sagd_alarm_intelligence_summary.json",
        ],
    }


KNOWLEDGE_ENTRIES: list[dict[str, Any]] = [
    {
        "source_id": "KB:business-problem",
        "title": "Case Study Scope & Business Problem (IM007B Summary)",
        "revision": "project-v3",
        "section": "Scope",
        "verification_status": "VERIFIED_PROJECT_SUMMARY",
        "keywords": {
            "case", "study", "osum", "sagd", "alberta", "business", "problem",
            "overview", "evaporator", "3k", "pilot", "scope", "operators", "shift",
        },
        "excerpt": (
            "Alarm overload study for Osum Oil Sands Corporation's SAGD plant (Alberta). "
            "Case narrative cites ~3-4 operators per shift facing repetitive alarms and floods. "
            "Primary pilot scope is Evaporator 1-4 and combined evaporator groups (27,329 rows, "
            "112 tags in workbook). Not every 3K-series tag belongs to an evaporator; use verified "
            "alarm-group classifications. This system is historical analytical decision support only — "
            "not a DCS replacement or autonomous plant-control system."
        ),
    },
    {
        "source_id": "KB:chattering-definition",
        "title": "Alarm Chattering vs Flood Definitions",
        "revision": "project-v3",
        "section": "Definitions",
        "verification_status": "VERIFIED_DEFINITION",
        "keywords": {
            "chattering", "flood", "difference", "definition", "chb", "60", "second",
            "minute", "10", "rule", "proxy", "lifecycle", "recurrence", "30",
        },
        "excerpt": (
            "Case-study chattering proxy: 3 or more records of the same alarm tag within a closed "
            "60-second rolling window (third occurrence confirms repetition). Distinct from: "
            "(1) workbook CHB binary classification label (no timestamps), (2) 30-minute supporting "
            "recurrence, (3) confirmed active-to-cleared lifecycle chattering (unavailable here), "
            "and (4) future chattering forecasts (disabled). Case-study alarm flood proxy: strictly "
            "more than 10 alarm records within a closed rolling 10-minute window."
        ),
    },
    {
        "source_id": "KB:dec11-2020",
        "title": "11 December 2020 Reconciliation (39 vs 38)",
        "revision": "project-v3",
        "section": "Case Day",
        "verification_status": "VERIFIED_RECONCILIATION",
        "keywords": {
            "december", "dec", "11", "2020", "39", "38", "368", "772", "15",
            "discrepancy", "narrative", "first", "shift", "ldah",
        },
        "excerpt": (
            "On 11 December 2020, both the case narrative and workbook record 772 total alarms "
            "and 368 alarms in Shift 1 (06:00-14:00) across 15 tags. For the full day, the case "
            "narrative cites 39 distinct alarms whereas the workbook records 38 unique TagName values "
            "(dominated by LDAH-3708 with 638 alarms, Miscellaneous; only 11 evaporator alarms). "
            "Different wording/counting definitions explain why the two numbers are reported separately "
            "rather than overwritten."
        ),
    },
    {
        "source_id": "KB:flood-coverage-gap",
        "title": "Why Monitored Time in Flood Is Unavailable",
        "revision": "project-v3",
        "section": "Data Gaps",
        "verification_status": "VERIFIED_DATA_LIMITATION",
        "keywords": {
            "monitored", "time", "percent", "percentage", "coverage", "uptime", "unavailable",
            "1218", "30922", "3.94", "176", "177", "fixed", "rolling", "bin", "peak",
        },
        "excerpt": (
            "The historical workbook logs alarm timestamps only — it lacks verified monitored "
            "hours and console IDs. Therefore, verified % of monitored time in flood is "
            "'Unavailable — verified monitoring coverage required'. The recorded 1,218 overloaded "
            "fixed 10-minute bins out of 30,922 nonempty bins (~3.94%) measures nonempty-bin share, "
            "NOT % of monitored time. Fixed-bin peak is 176 (2019-12-17 14:40); rolling minute-grid "
            "peak is 177."
        ),
    },
    {
        "source_id": "KB:model-decision-tree",
        "title": "Chattering Model Selection & Recall Gap",
        "revision": "SAGD-IM009B-5db25e4f4b62",
        "section": "Model Evaluation",
        "verification_status": "VERIFIED_EVALUATION",
        "keywords": {
            "model", "recommended", "decision", "tree", "random", "forest", "xgboost",
            "logistic", "regression", "gradient", "boosting", "90", "recall", "specificity",
            "midterm", "end-term", "endterm", "decrease", "drop", "95.5", "87.1", "threshold",
            "kpi", "achieved",
        },
        "excerpt": (
            "Under strict GroupShuffleSplit by tag (SO) on cleaned data (13,548 train rows after "
            "removing conflicting labels & exact repeats), no model satisfied recall >= 90% AND "
            "specificity >= 70% (NO_ACCEPTABLE_THRESHOLD). Decision Tree (thr=0.50) achieved the "
            "highest validation balanced accuracy (70.4%: recall 63.0%, precision 10.7%, specificity "
            "77.8%, TP=87, FN=51, FP=723, TN=2,528) and is recommended only as an interpretable "
            "experimental diagnostic over Random Forest (recall 37.7%). Midterm recall (87.1%) and "
            "overlapping test-sheet recall (95.5%, ~99% seen tags) are NOT directly comparable or "
            "independent evidence."
        ),
    },
    {
        "source_id": "KB:atd-limitation",
        "title": "Why ATD Is Unsuitable for Advance Chattering Prediction",
        "revision": "project-v3",
        "section": "Feature Engineering",
        "verification_status": "VERIFIED_DATA_LIMITATION",
        "keywords": {
            "atd", "active", "duration", "advance", "future", "forecast", "leakage",
            "unit", "timestamp", "join", "sheet", "chb",
        },
        "excerpt": (
            "ATD (Active Time Duration) is only known after an alarm clears — using it to predict "
            "chattering in advance introduces post-event information leakage. In addition, the unit "
            "of ATD in the workbook is unverified, and the labelled CHB sheets have no exact event "
            "timestamps to join them to the timestamped visualization sheet."
        ),
    },
    {
        "source_id": "KB:markov-persistence",
        "title": "Next Alarm Category Markov Chain vs Baselines",
        "revision": "project-v3",
        "section": "Next Alarm",
        "verification_status": "VERIFIED_EVALUATION",
        "keywords": {
            "markov", "chain", "next", "category", "persistence", "majority", "baseline",
            "outperform", "beat", "75", "66.4", "66.3", "accuracy", "predict", "transition",
        },
        "excerpt": (
            "Next-alarm prediction covers 5 categories only: Flow, Level, Pressure, Temperature, "
            "and Others (not specific tags, times, or root causes). In the end-term presentation "
            "experiment, Markov Chain (66.4%) tied the persistence baseline (66.4%), ahead of Random "
            "Forest (65.9%), Multiclass Logistic Regression (65.3%), and Majority baseline (32.4%). "
            "Markov does NOT outperform persistence and does NOT meet the 75% accuracy target."
        ),
    },
    {
        "source_id": "KB:chb-category-share",
        "title": "CHB Proportion by Alarm Category (Training Data 20000)",
        "revision": "SAGD-IM009B-5db25e4f4b62",
        "section": "Chattering Profile",
        "verification_status": "VERIFIED_SUMMARY",
        "keywords": {
            "category", "highest", "chb", "proportion", "rate", "pressure", "flow",
            "level", "temperature", "others", "51.5", "34.2",
        },
        "excerpt": (
            "In Training Data 20000 (20,000 rows, 22.83% overall CHB rate): Pressure has the "
            "highest CHB proportion at 51.5% (1,658/3,220), followed by Flow 34.2% (1,013/2,966), "
            "Others 21.4% (908/4,242), Level 11.3% (815/7,187), and Temperature 7.2% (172/2,385). "
            "These are retrospective workbook labels without linked event timestamps."
        ),
    },
    {
        "source_id": "KB:pilot-requirements",
        "title": "Data Required for a Live Plant Pilot",
        "revision": "project-v3",
        "section": "Deployment Readiness",
        "verification_status": "VERIFIED_GOVERNANCE",
        "keywords": {
            "additional", "data", "required", "live", "pilot", "production", "ready",
            "deployment", "gap", "missing", "future", "kpi", "achieved", "not",
        },
        "excerpt": (
            "None of the three primary KPIs are currently achieved or verified for production. "
            "A live pilot requires: (1) confirmed source timezone and UTC-offset timestamps, "
            "(2) explicit ACTIVE/ACKNOWLEDGED/CLEARED lifecycle transitions, (3) verified "
            "console and asset IDs, (4) monitored uptime logs for flood-rate denominators, "
            "(5) linked timestamps on adjudicated chattering labels, (6) verified ATD units and "
            "severity-to-urgency mappings, and (7) a matched 8-week baseline vs pilot period."
        ),
    },
    {
        "source_id": "KB:safe-investigation-steps",
        "title": "Safe Human-Led Tag Investigation Guidance",
        "revision": "project-v3",
        "section": "Guidance",
        "verification_status": "VERIFIED_GOVERNANCE",
        "keywords": {
            "investigate", "investigation", "steps", "how", "repeated", "tag", "chart",
            "explain", "review", "operator", "engineer", "guidance",
        },
        "excerpt": (
            "Safe human-led review steps for repeated alarm tags: (1) verify the date range, "
            "evaporator group, and dataset revision on screen; (2) check whether bursts cluster "
            "in specific shifts or inside rolling 10-minute flood periods; (3) compare raw counts "
            "vs duplicate fingerprints and median inter-alarm gaps; (4) consult site-approved "
            "procedures and involve the responsible human supervisor for active plant concerns. "
            "Never disable alarms or alter DCS setpoints solely from historical patterns."
        ),
    },
]


def retrieve_knowledge(question: str, limit: int = 4) -> list[dict[str, Any]]:
    import re

    tokens = set(re.findall(r"[a-z0-9]+(?:[-_.][a-z0-9]+)*", question.lower()))
    scored: list[tuple[int, dict[str, Any]]] = []
    for entry in KNOWLEDGE_ENTRIES:
        overlap = len(tokens & entry["keywords"])
        if overlap > 0:
            scored.append((overlap, entry))
    scored.sort(key=lambda pair: (-pair[0], pair[1]["source_id"]))
    return [item for _, item in scored[:limit]]
