from __future__ import annotations

import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.metrics import classification_report, confusion_matrix
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

SEVERITY_ORDER = ["Low", "Medium", "High", "Critical"]
RISK_WEIGHTS = {"Low": 1, "Medium": 2, "High": 3, "Critical": 4}
FEATURE_COLUMNS = [
    "Alarm_Type",
    "Location",
    "Device_ID",
    "Status",
    "Duration_Minutes",
    "Response_Time_Minutes",
    "Frequency",
    "Previous_Alarm_Count",
    "Hour",
    "Day_Of_Week",
    "Month",
    "Weekend",
    "Repeated_Alarm_Flag",
]
NUMERIC_FEATURES = [
    "Duration_Minutes",
    "Response_Time_Minutes",
    "Frequency",
    "Previous_Alarm_Count",
    "Hour",
    "Day_Of_Week",
    "Month",
    "Weekend",
    "Repeated_Alarm_Flag",
]
CATEGORICAL_FEATURES = ["Alarm_Type", "Location", "Device_ID", "Status"]


def generate_synthetic_alarm_data(output_path: str | Path | None = None, n_rows: int = 5000) -> pd.DataFrame:
    rng = np.random.default_rng(42)
    alarm_types = ["Power_Failure", "Temperature_High", "Pressure_Alarm", "Valve_Open", "Network_Outage", "Flow_Deviation", "Safety_Interlock", "Motor_Overheat"]
    locations = ["Plant_A", "Plant_B", "Plant_C", "Cooling_Station", "Warehouse", "Boiler_Hall"]
    devices = [f"D{i:03d}" for i in range(1, 51)]
    statuses = ["Open", "Acknowledged", "Closed"]

    records = []
    for _ in range(n_rows):
        alarm_type = rng.choice(alarm_types, p=[0.18, 0.16, 0.12, 0.1, 0.14, 0.12, 0.1, 0.08])
        location = rng.choice(locations, p=[0.22, 0.2, 0.18, 0.14, 0.12, 0.14])
        device = rng.choice(devices)
        ts = pd.Timestamp("2023-01-01") + pd.to_timedelta(rng.integers(0, 365 * 24 * 60), unit="min")
        duration = rng.normal(48, 30)
        response_time = max(5, rng.normal(18, 12))
        previous_count = int(rng.integers(0, 5))
        frequency = int(rng.integers(1, 10))
        status = rng.choice(statuses, p=[0.45, 0.35, 0.2])
        event_load = 1 if location in ["Plant_A", "Plant_B"] else 0.6

        base_score = 0.0
        if alarm_type in ["Power_Failure", "Safety_Interlock", "Network_Outage"]:
            base_score += 35
        if alarm_type in ["Temperature_High", "Pressure_Alarm", "Motor_Overheat"]:
            base_score += 20
        if location in ["Boiler_Hall", "Plant_A"]:
            base_score += 20
        if device.endswith("7") or device.endswith("9"):
            base_score += 12
        if duration > 120:
            base_score += 15
        if response_time > 30:
            base_score += 12
        if previous_count > 1:
            base_score += 10
        if frequency > 5:
            base_score += 8
        if status == "Open":
            base_score += 8
        base_score += event_load * 10

        if base_score >= 80:
            severity = "Critical"
        elif base_score >= 60:
            severity = "High"
        elif base_score >= 35:
            severity = "Medium"
        else:
            severity = "Low"

        record = {
            "Alarm_ID": f"ALM-{_ + 1:05d}",
            "Timestamp": ts,
            "Alarm_Type": alarm_type,
            "Location": location,
            "Device_ID": device,
            "Severity": severity,
            "Status": status,
            "Duration_Minutes": max(5, round(duration, 1)),
            "Response_Time_Minutes": max(1, round(response_time, 1)),
            "Frequency": frequency,
            "Previous_Alarm_Count": previous_count,
            "Root_Cause": rng.choice(["Electrical", "Thermal", "Mechanical", "Communication", "Process", "Unknown"]),
            "Department": rng.choice(["Operations", "Maintenance", "Security", "Production", "Utilities"]),
        }
        records.append(record)

    df = pd.DataFrame(records)
    if output_path is not None:
        path = Path(output_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(path, index=False)
    return df


def clean_alarm_data_with_report(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Clean alarm records and return a structured report of every change made."""
    cleaned = df.copy()
    rows_before = int(len(cleaned))
    raw_timestamps = cleaned["Timestamp"].copy() if "Timestamp" in cleaned.columns else None
    cleaned["Timestamp"] = pd.to_datetime(cleaned["Timestamp"], errors="coerce")
    invalid_timestamps = int(cleaned["Timestamp"].isna().sum() - (raw_timestamps.isna().sum() if raw_timestamps is not None else 0))
    invalid_timestamps = max(0, invalid_timestamps)

    deduped = cleaned.drop_duplicates().reset_index(drop=True)
    duplicates_dropped = int(rows_before - len(deduped))
    cleaned = deduped

    trimmed_cells = 0
    replaced_unknowns = 0
    for col in ["Alarm_Type", "Location", "Device_ID", "Status", "Root_Cause", "Department", "Severity"]:
        if col in cleaned.columns:
            missing_orig = cleaned[col].isna()
            orig_str = cleaned[col].where(~missing_orig, "").astype(str)
            stripped = orig_str.str.strip()
            trimmed_cells += int(((orig_str != stripped) & ~missing_orig).sum())
            if col == "Severity":
                cleaned[col] = stripped.mask(missing_orig, "Unknown").str.title().replace(
                    {"Critical": "Critical", "High": "High", "Medium": "Medium", "Low": "Low"}
                )
            else:
                cleaned[col] = stripped.mask(missing_orig, np.nan)
    for col in ["Alarm_Type", "Location", "Device_ID", "Root_Cause", "Department"]:
        if col in cleaned.columns:
            missing_mask = cleaned[col].isna() | cleaned[col].astype(str).isin(["nan", "None", ""])
            replaced_unknowns += int(missing_mask.sum())
            cleaned[col] = cleaned[col].where(~missing_mask, "Unknown")

    imputed_numeric: dict[str, int] = {}
    for col in ["Duration_Minutes", "Response_Time_Minutes", "Frequency", "Previous_Alarm_Count"]:
        if col in cleaned.columns:
            cleaned[col] = pd.to_numeric(cleaned[col], errors="coerce")
            n_missing = int(cleaned[col].isna().sum())
            if n_missing:
                imputed_numeric[col] = n_missing
            fill_value = 0 if col == "Previous_Alarm_Count" else cleaned[col].median()
            cleaned[col] = cleaned[col].fillna(fill_value)

    report = {
        "rows_before": rows_before,
        "rows_after": int(len(cleaned)),
        "duplicates_dropped": duplicates_dropped,
        "invalid_timestamps_coerced_to_nat": invalid_timestamps,
        "whitespace_cells_trimmed": trimmed_cells,
        "missing_categoricals_set_unknown": replaced_unknowns,
        "numeric_values_imputed": imputed_numeric,
        "changed": bool(
            duplicates_dropped
            or invalid_timestamps
            or trimmed_cells
            or replaced_unknowns
            or imputed_numeric
        ),
    }
    return cleaned, report


def clean_alarm_data(df: pd.DataFrame) -> pd.DataFrame:
    cleaned, _ = clean_alarm_data_with_report(df)
    return cleaned


def generate_bursty_synthetic_alarm_data(
    output_path: str | Path | None = None,
    *,
    n_tags: int = 12,
    hours: int = 48,
    seed: int = 42,
) -> pd.DataFrame:
    """SIMULATION ONLY: generate synthetic alarms with real bursty tag dynamics.

    Unlike the legacy random-counter generator, this injects genuine per-tag
    burst arrivals (and shared asset root-cause episodes) so forward-looking
    chattering labels (``>=3`` activations of the same tag within 30 minutes)
    reflect actual event order rather than an independent random integer.
    """
    rng = np.random.default_rng(seed)
    start = pd.Timestamp("2025-01-01T00:00:00Z")
    total_minutes = hours * 60
    assets = [f"UNIT-{(i % 3) + 1}" for i in range(n_tags)]
    consoles = [f"CONSOLE-{(i % 2) + 1}" for i in range(n_tags)]
    tags = [f"TAG-{i + 1:03d}" for i in range(n_tags)]
    alarm_types = ["Pressure_Alarm", "Temperature_High", "Flow_Deviation", "Level_High"]
    severities = ["Low", "Medium", "High", "Critical"]

    rows = []
    event_idx = 1
    for i, tag in enumerate(tags):
        # Background sparse arrivals (~1 per 4 hours)
        t = float(rng.exponential(240))
        while t < total_minutes:
            rows.append((t, tag, assets[i], consoles[i], alarm_types[i % len(alarm_types)], str(rng.choice(severities, p=[0.25, 0.4, 0.25, 0.1])), "background"))
            t += float(rng.exponential(240))
        # Injected chattering bursts (3-6 arrivals spaced 2-8 minutes apart)
        burst_count = 3 if i < n_tags // 2 else 1
        for _ in range(burst_count):
            bt = float(rng.uniform(30, total_minutes - 60))
            n_in_burst = int(rng.integers(3, 7))
            for _ in range(n_in_burst):
                if bt >= total_minutes:
                    break
                rows.append((bt, tag, assets[i], consoles[i], alarm_types[i % len(alarm_types)], str(rng.choice(["High", "Critical"], p=[0.7, 0.3])), "injected_burst"))
                bt += float(rng.uniform(2, 8))

    rows.sort(key=lambda r: r[0])
    records = []
    for offset_min, tag, asset, console, atype, sev, regime in rows:
        records.append(
            {
                "source_event_id": f"SIM-B-{event_idx:05d}",
                "site_id": "simulation",
                "asset_id": asset,
                "console_id": console,
                "tag_name": tag,
                "alarm_type": atype,
                "state": "ACTIVE",
                "priority": sev,
                "occurred_at": start + pd.Timedelta(minutes=float(offset_min)),
                "simulation_regime": regime,
            }
        )
        event_idx += 1

    df = pd.DataFrame(records)
    if output_path is not None:
        path = Path(output_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(path, index=False)
    return df


def engineer_features(df: pd.DataFrame) -> pd.DataFrame:
    engineered = df.copy()
    engineered["Hour"] = engineered["Timestamp"].dt.hour
    engineered["Day_Of_Week"] = engineered["Timestamp"].dt.dayofweek
    engineered["Month"] = engineered["Timestamp"].dt.month
    engineered["Weekday"] = engineered["Timestamp"].dt.day_name()
    engineered["Weekend"] = engineered["Day_Of_Week"].apply(lambda x: int(x >= 5))
    engineered["Shift"] = engineered["Hour"].apply(lambda h: "Night" if h < 6 else "Morning" if h < 12 else "Afternoon" if h < 18 else "Evening")
    engineered["Repeated_Alarm_Flag"] = (engineered["Previous_Alarm_Count"] > 0).astype(int)
    engineered["Device_Alarm_Count"] = engineered["Device_ID"].map(engineered["Device_ID"].value_counts())
    engineered["Location_Alarm_Count"] = engineered["Location"].map(engineered["Location"].value_counts())
    device_risk = engineered.groupby("Device_ID")["Severity"].value_counts(normalize=True).unstack(fill_value=0)
    device_risk = device_risk.reindex(SEVERITY_ORDER, axis=1, fill_value=0)
    engineered["Device_Critical_Rate"] = engineered["Device_ID"].map(device_risk.get("Critical", 0))
    location_risk = engineered.groupby("Location")["Severity"].value_counts(normalize=True).unstack(fill_value=0)
    location_risk = location_risk.reindex(SEVERITY_ORDER, axis=1, fill_value=0)
    engineered["Location_Critical_Rate"] = engineered["Location"].map(location_risk.get("Critical", 0))
    engineered["Alarm_Intelligence_Score"] = engineered.apply(
        lambda row: min(
            100,
            10
            + RISK_WEIGHTS.get(row["Severity"], 1) * 20
            + min(row["Previous_Alarm_Count"] * 8, 20)
            + min(row["Duration_Minutes"] / 3, 20)
            + min(row["Response_Time_Minutes"] / 2, 20)
            + min(row["Frequency"] * 2, 15),
        ),
        axis=1,
    )
    return engineered


def build_and_evaluate_model(data_path: str | Path) -> dict:
    df = pd.read_csv(data_path)
    cleaned = clean_alarm_data(df)
    engineered = engineer_features(cleaned)

    X = engineered[FEATURE_COLUMNS]
    y = engineered["Severity"]
    X_train, X_test, y_train, y_test = train_test_split(
        X,
        y,
        test_size=0.2,
        stratify=y,
        random_state=42,
    )

    preprocessor = ColumnTransformer(
        transformers=[
            (
                "numeric",
                Pipeline([("imputer", SimpleImputer(strategy="median"))]),
                NUMERIC_FEATURES,
            ),
            (
                "categorical",
                Pipeline(
                    [
                        ("imputer", SimpleImputer(strategy="most_frequent")),
                        ("onehot", OneHotEncoder(handle_unknown="ignore")),
                    ]
                ),
                CATEGORICAL_FEATURES,
            ),
        ]
    )

    model = RandomForestClassifier(
        n_estimators=300,
        random_state=42,
        class_weight="balanced_subsample",
        min_samples_leaf=2,
    )
    pipeline = Pipeline([("preprocessor", preprocessor), ("classifier", model)])
    pipeline.fit(X_train, y_train)

    predictions = pipeline.predict(X_test)
    report = classification_report(y_test, predictions, output_dict=True)
    cnf_matrix = confusion_matrix(y_test, predictions, labels=SEVERITY_ORDER)

    summary = {
        "test_size": 0.2,
        "classes": SEVERITY_ORDER,
        "classification_report": report,
        "confusion_matrix": cnf_matrix.tolist(),
        "model_type": "RandomForestClassifier",
    }

    return {"model": pipeline, "df": engineered, "summary": summary, "y_test": y_test, "predictions": predictions}


def save_model(model, output_path: str | Path) -> None:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, path)


def load_model(model_path: str | Path):
    from src.model_loader import load_verified_joblib

    return load_verified_joblib(model_path)


def predict_alarm_severity(model, row: dict) -> dict:
    df = pd.DataFrame([row])
    df = clean_alarm_data(df)
    df = engineer_features(df)
    features = df[FEATURE_COLUMNS]
    prediction = model.predict(features)
    probs = model.predict_proba(features)
    class_names = model.named_steps["classifier"].classes_
    prob_map = {label: round(float(score) * 100, 2) for label, score in zip(class_names, probs[0])}
    return {"prediction": prediction[0], "probabilities": prob_map}


def get_feature_importance(model) -> pd.DataFrame:
    """Extract feature importances from the trained pipeline."""
    classifier = model.named_steps["classifier"]
    preprocessor = model.named_steps["preprocessor"]
    importances = classifier.feature_importances_

    feature_names = []
    for name, transformer, columns in preprocessor.transformers_:
        if name == "numeric":
            feature_names.extend(columns)
        elif name == "categorical":
            encoder = transformer.named_steps["onehot"]
            cat_features = encoder.get_feature_names_out(columns)
            feature_names.extend(cat_features)

    importance_df = pd.DataFrame({
        "Feature": feature_names[:len(importances)],
        "Importance": importances,
    }).sort_values("Importance", ascending=False).reset_index(drop=True)

    # Group categorical one-hot encoded features back to their parent category
    grouped_rows = []
    seen_parents = set()
    for _, row in importance_df.iterrows():
        feat = row["Feature"]
        parent = None
        for cat in CATEGORICAL_FEATURES:
            if feat.startswith(cat + "_"):
                parent = cat
                break
        if parent:
            if parent not in seen_parents:
                child_mask = importance_df["Feature"].str.startswith(parent + "_")
                grouped_rows.append({
                    "Feature": parent,
                    "Importance": importance_df.loc[child_mask, "Importance"].sum(),
                })
                seen_parents.add(parent)
        else:
            grouped_rows.append({"Feature": feat, "Importance": row["Importance"]})

    return pd.DataFrame(grouped_rows).sort_values("Importance", ascending=False).reset_index(drop=True)


def save_summary(summary: dict, output_path: str | Path) -> None:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fp:
        json.dump(summary, fp, indent=2)


def resolve_project_paths() -> dict:
    root = Path(__file__).resolve().parent.parent
    return {
        "root": root,
        "data": root / "data" / "raw_alarm_data.csv",
        "report": root / "reports" / "model_summary.json",
        "model": root / "models" / "registry" / "chattering_pit_v2.joblib",
    }
