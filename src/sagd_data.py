"""Data loading, validation, and Evaporator-group mapping for the IM009B SAGD alarm workbook."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import numpy as np
import pandas as pd

TRAINING_SHEET = "Training Data 20000"
TEST_SHEET = "Test Data for LR and DT"
VIZ_SHEET = "Data for Visualization"
MARKOV_SHEET = "Markov Matrix for next alarm "

ALARM_TYPES = ["Others", "Level", "Flow", "Pressure", "Temperature"]
HOUR_BANDS = ["0-6", "7-12", "13-18", "19-24"]
WEEK_BANDS = ["1st Week", "2nd Week", "3rd Week", "4th Week"]
DAY_NAMES = [
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
]
EVAP_GROUPS = ["Evap 1", "Evap 2", "Evap 3", "Evap 4", "Evap 1&2", "Evap 3 & 4"]


@dataclass
class SAGDDatasetBundle:
    """Validated datasets and audit metadata extracted from the IM009B workbook."""

    workbook_path: Path
    raw_train_df: pd.DataFrame
    raw_test_df: pd.DataFrame
    raw_viz_df: pd.DataFrame
    raw_markov_df: pd.DataFrame
    train_df: pd.DataFrame
    test_df: pd.DataFrame
    legacy_lr_df: pd.DataFrame
    viz_df: pd.DataFrame
    markov_counts: pd.DataFrame
    markov_probabilities: pd.DataFrame
    tag_group_map: dict[str, str]
    audit: dict[str, Any]


def resolve_workbook_path(
    root: Path | None = None, explicit_path: str | Path | None = None
) -> Path:
    """Resolve the supplied IM009B Excel workbook path from explicit or standard workspace locations."""
    if explicit_path is None:
        explicit_path = os.environ.get("DRISHYA_SAGD_DATASET_PATH")
    if explicit_path:
        candidate = Path(explicit_path).expanduser()
        if not candidate.is_file():
            raise FileNotFoundError(
                "Authorized SAGD workbook not found at the configured path"
            )
        return candidate

    base = root or Path(__file__).resolve().parents[1]
    candidates = [
        base / "IM009B-XLS-ENG (6)(1).xlsx",
        base / "IM009B-XLS-ENG (6).xlsx",
        base / "data" / "IM009B-XLS-ENG (6)(1).xlsx",
        base / "data" / "IM009B-XLS-ENG.xlsx",
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    raise FileNotFoundError(
        f"Could not find IM009B workbook in {[str(c) for c in candidates]}"
    )


def _assign_shift(hour: int) -> str:
    """Map hour of day (0-23) to the plant's three 8-hour shifts (Shift 1 starts 06:00)."""
    if 6 <= hour < 14:
        return "Shift 1 (06:00-14:00)"
    if 14 <= hour < 22:
        return "Shift 2 (14:00-22:00)"
    return "Shift 3 (22:00-06:00)"


def _normalise_labelled_sheet(
    raw: pd.DataFrame,
    is_test: bool,
    tag_group_map: dict[str, str],
) -> tuple[pd.DataFrame, pd.DataFrame | None]:
    """Normalise Training/Test sheets into canonical schema and isolate legacy LR outputs."""
    df = raw.copy()
    legacy_df: pd.DataFrame | None = None

    if is_test:
        legacy_cols = [c for c in ["S NO", "Z", "Exp(Z)", "P(Y=1)"] if c in df.columns]
        legacy_df = df[legacy_cols].copy()
        df = df.rename(
            columns={
                "D": "Week",
                "Hour 0-6": "Hour:0-6",
                "Hour 7-12": "Hour:7-12",
                "Hour 13-18": "Hour:13-18",
                "Hour 19-24": "Hour:19-24",
                "2nd Week": "2nd week",
                "3rd Week": "3rd week",
                "4th Week": "4th week",
            }
        )

    canonical_cols = [
        "SO",
        "ATD",
        "CHB",
        "M",
        "Alarm Tag Type",
        "H",
        "Week",
        "Flow",
        "Level",
        "Pressure",
        "Temperature",
        "Others",
        "Hour:0-6",
        "Hour:7-12",
        "Hour:13-18",
        "Hour:19-24",
        "1st Week",
        "2nd week",
        "3rd week",
        "4th week",
    ]
    missing = sorted(set(canonical_cols) - set(df.columns))
    if missing:
        raise ValueError(f"Sheet missing expected columns: {missing}")

    df = df[canonical_cols].copy()
    df["Source_Row_Number"] = np.arange(2, len(df) + 2)
    if df[["SO", "Alarm Tag Type", "H", "Week"]].isna().any().any():
        raise ValueError("Labeled sheet contains missing categorical values.")
    df["SO"] = df["SO"].astype(str).str.strip()
    df["Alarm Tag Type"] = df["Alarm Tag Type"].astype(str).str.strip()
    df["H"] = df["H"].astype(str).str.strip()
    df["Week"] = df["Week"].astype(str).str.strip()
    df["ATD"] = pd.to_numeric(df["ATD"], errors="raise")
    df["CHB"] = pd.to_numeric(df["CHB"], errors="raise").astype(int)
    df["M"] = pd.to_numeric(df["M"], errors="raise").astype(int)
    if not np.isfinite(df[["ATD", "M"]].to_numpy(dtype=float)).all():
        raise ValueError("Labeled sheet contains non-finite numeric values.")
    if (df["ATD"] < 0).any():
        raise ValueError("ATD values must be non-negative.")
    if not df["CHB"].isin((0, 1)).all():
        raise ValueError("CHB labels must be 0 or 1.")
    if df[["SO", "Alarm Tag Type", "H", "Week"]].eq("").any().any():
        raise ValueError("Labeled sheet contains empty categorical values.")

    # Validate dummy columns exactly match text columns
    type_dummies = ["Flow", "Level", "Pressure", "Temperature", "Others"]
    hour_dummies = ["Hour:0-6", "Hour:7-12", "Hour:13-18", "Hour:19-24"]
    week_dummies = ["1st Week", "2nd week", "3rd week", "4th week"]

    _validate_one_hot(df, "Alarm Tag Type", type_dummies, _normalise_category)
    _validate_one_hot(df, "H", hour_dummies, _normalise_hour_band)
    _validate_one_hot(df, "Week", week_dummies, _normalise_category)

    df["Alarm_Group"] = df["SO"].map(tag_group_map).fillna("Unmapped")
    df["Plant_Area"] = np.where(
        df["Alarm_Group"].isin(EVAP_GROUPS),
        "Evaporator",
        np.where(df["Alarm_Group"] == "Miscellaneous", "Miscellaneous", "Unmapped"),
    )
    return df, legacy_df


def _normalise_category(value: str) -> str:
    return " ".join(value.strip().casefold().split())


def _normalise_hour_band(value: str) -> str:
    return re.sub(r"^hour\s*[:.]?\s*", "", _normalise_category(value))


def _validate_one_hot(df, label_column, dummy_columns, normalize):
    values = df[dummy_columns].apply(pd.to_numeric, errors="raise")
    if values.isna().any().any() or not values.isin((0, 1)).all().all():
        raise ValueError(f"{label_column} dummy columns must contain only 0 or 1.")
    if not values.sum(axis=1).eq(1).all():
        raise ValueError(f"{label_column} dummy columns must select exactly one value.")

    labels = df[label_column].map(normalize)
    dummy_labels = {normalize(column): column for column in dummy_columns}
    expected = labels.map(dummy_labels)
    if expected.isna().any():
        raise ValueError(f"{label_column} contains an unsupported category.")
    selected = values.idxmax(axis=1)
    if not selected.eq(expected).all():
        raise ValueError(
            f"{label_column} values disagree with their one-hot representation."
        )


def _normalise_viz_sheet(raw: pd.DataFrame) -> pd.DataFrame:
    """Normalise the 85,397-row raw alarm event log and derive calendar/shift attributes."""
    required = {"Date Timestamp", "TagName", "Severity", "Grouping of Alarms", "Naming"}
    missing = sorted(required - set(raw.columns))
    if missing:
        raise ValueError(f"{VIZ_SHEET!r} missing required columns: {missing}")

    viz = raw.copy()
    viz["Sheet_Order"] = np.arange(len(viz))
    viz["Source_Row_Number"] = np.arange(2, len(viz) + 2)
    if viz[list(required)].isna().any().any():
        raise ValueError(f"{VIZ_SHEET!r} contains missing required values.")
    viz["Date Timestamp"] = pd.to_datetime(viz["Date Timestamp"], errors="raise")
    viz["TagName"] = viz["TagName"].astype(str).str.strip()
    severity = pd.to_numeric(viz["Severity"], errors="raise")
    if not severity.isin((1, 2, 3, 4)).all():
        raise ValueError("Severity values must be one of 1, 2, 3, or 4.")
    viz["Severity"] = severity.astype(int)
    viz["Grouping of Alarms"] = viz["Grouping of Alarms"].astype(str).str.strip()
    viz["Naming"] = viz["Naming"].astype(str).str.strip()
    if (
        viz["TagName"].eq("").any()
        or viz["Grouping of Alarms"].eq("").any()
        or viz["Naming"].eq("").any()
    ):
        raise ValueError(f"{VIZ_SHEET!r} contains empty required values.")

    viz["Is_Evaporator"] = viz["Grouping of Alarms"].isin(EVAP_GROUPS)
    viz["Plant_Area"] = np.where(viz["Is_Evaporator"], "Evaporator", "Miscellaneous")
    viz["Date"] = viz["Date Timestamp"].dt.date
    viz["Year"] = viz["Date Timestamp"].dt.year
    viz["Month"] = viz["Date Timestamp"].dt.month
    viz["YearMonth"] = viz["Date Timestamp"].dt.to_period("M").astype(str)
    viz["DayOfWeek"] = viz["Date Timestamp"].dt.dayofweek
    viz["DayName"] = viz["Date Timestamp"].dt.day_name()
    viz["Hour"] = viz["Date Timestamp"].dt.hour
    viz["Shift"] = viz["Hour"].map(_assign_shift)
    viz["TagSeries3K"] = viz["TagName"].str.contains(r"-3\d+", regex=True)
    return viz


def validate_markov_matrices(
    counts: pd.DataFrame, probabilities: pd.DataFrame, alarm_types: list[str]
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Validate state labels, integer non-negative counts, and bounded row-stochastic probabilities."""
    if not alarm_types or len(set(alarm_types)) != len(alarm_types):
        raise ValueError("Markov matrix state labels must be non-empty and unique.")
    if any(not label or label.lower() == "nan" for label in alarm_types):
        raise ValueError("Markov matrix contains missing or ambiguous state labels.")
    if counts.index.tolist() != alarm_types or probabilities.index.tolist() != alarm_types:
        raise ValueError("Markov matrix row and column labels are inconsistent.")
    if counts.columns.tolist() != alarm_types or probabilities.columns.tolist() != alarm_types:
        raise ValueError("Markov matrix column labels do not match state labels.")

    c_vals = counts.to_numpy(dtype=float)
    if not np.isfinite(c_vals).all():
        raise ValueError("Markov transition counts must be finite.")
    if (c_vals < 0).any() or not np.all(c_vals == np.floor(c_vals)):
        raise ValueError("Markov transition counts must be non-negative integers.")

    p_vals = probabilities.to_numpy(dtype=float)
    if not np.isfinite(p_vals).all():
        raise ValueError("Markov transition probabilities must be finite.")
    if ((p_vals < 0.0) | (p_vals > 1.0)).any():
        raise ValueError("Markov transition probabilities must lie in [0, 1].")
    if not np.allclose(p_vals.sum(axis=1), 1.0, atol=1e-6):
        raise ValueError("Markov matrix probabilities are not row-stochastic.")
    return counts.astype(int), probabilities.astype(float)


def _parse_markov_sheet(raw: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Parse and validate the 5x5 count and transition probability matrices from the workbook."""
    alarm_types = raw.iloc[12, 2:7].astype(str).str.strip().tolist()
    counts_raw = raw.iloc[13:18, 1:7].copy()
    probs_raw = raw.iloc[25:30, 1:7].copy()
    counts_raw.columns = ["Current"] + alarm_types
    probs_raw.columns = ["Current"] + alarm_types

    counts = counts_raw.set_index("Current")
    counts.index = counts.index.astype(str).str.strip()
    counts = counts.apply(pd.to_numeric, errors="raise")

    probs = probs_raw.set_index("Current")
    probs.index = probs.index.astype(str).str.strip()
    probs = probs.apply(pd.to_numeric, errors="raise")

    return validate_markov_matrices(counts, probs, alarm_types)


def load_sagd_workbook(workbook_path: str | Path | None = None, progress_callback: Callable[[int], None] | None = None) -> SAGDDatasetBundle:
    """Load, validate, and cross-link all four data sheets from the IM009B workbook."""
    resolved = resolve_workbook_path(explicit_path=workbook_path)
    with pd.ExcelFile(resolved) as xl:
        workbook_sheet_names = tuple(xl.sheet_names)
        sheets = {name.strip().casefold(): name for name in workbook_sheet_names}
        if len(sheets) != len(workbook_sheet_names):
            raise ValueError(
                "Workbook contains sheet names that differ only by whitespace or case."
            )

        def actual_sheet(expected: str) -> str:
            found = sheets.get(expected.strip().casefold())
            if found is None:
                raise ValueError(f"Workbook is missing required sheet {expected!r}.")
            return found

        sheet_mapping = {
            expected.strip(): actual_sheet(expected)
            for expected in (VIZ_SHEET, TRAINING_SHEET, TEST_SHEET, MARKOV_SHEET)
        }

        raw_viz = xl.parse(actual_sheet(VIZ_SHEET))
        if progress_callback:
            progress_callback(8)
        raw_train = xl.parse(actual_sheet(TRAINING_SHEET))
        if progress_callback:
            progress_callback(10)
        raw_test = xl.parse(actual_sheet(TEST_SHEET))
        if progress_callback:
            progress_callback(12)
        raw_markov = xl.parse(actual_sheet(MARKOV_SHEET), header=None)
        if progress_callback:
            progress_callback(14)

    viz_df = _normalise_viz_sheet(raw_viz)

    # Confirm 1-to-1 mapping from TagName to Grouping of Alarms in the visualization log
    tag_group_cardinality = viz_df.groupby("TagName")["Grouping of Alarms"].nunique()
    if (tag_group_cardinality > 1).any():
        raise ValueError("Found TagName mapped to multiple Grouping of Alarms values.")
    tag_group_map = (
        viz_df.drop_duplicates("TagName")
        .set_index("TagName")["Grouping of Alarms"]
        .to_dict()
    )

    train_df, _ = _normalise_labelled_sheet(
        raw_train, is_test=False, tag_group_map=tag_group_map
    )
    test_df, legacy_lr_df = _normalise_labelled_sheet(
        raw_test, is_test=True, tag_group_map=tag_group_map
    )
    assert legacy_lr_df is not None
    markov_counts, markov_probs = _parse_markov_sheet(raw_markov)

    core_cols = ["SO", "ATD", "CHB", "M", "Alarm Tag Type", "H", "Week"]
    feat_cols = ["ATD", "M", "Alarm Tag Type", "H", "Week"]

    train_tags = set(train_df["SO"])
    test_tags = set(test_df["SO"])

    audit = {
        "workbook": resolved.name,
        "train_rows": int(len(train_df)),
        "test_rows": int(len(test_df)),
        "viz_rows": int(len(viz_df)),
        "workbook_sheet_names": list(workbook_sheet_names),
        "sheet_mapping": sheet_mapping,
        "unexpected_sheets": sorted(
            name
            for name in workbook_sheet_names
            if name.strip().casefold()
            not in {
                TRAINING_SHEET.strip().casefold(),
                TEST_SHEET.strip().casefold(),
                VIZ_SHEET.strip().casefold(),
                MARKOV_SHEET.strip().casefold(),
            }
        ),
        "viz_unique_tags": int(viz_df["TagName"].nunique()),
        "viz_time_start": viz_df["Date Timestamp"].min().isoformat(),
        "viz_time_end": viz_df["Date Timestamp"].max().isoformat(),
        "viz_is_chronological": bool(viz_df["Date Timestamp"].is_monotonic_increasing),
        "viz_descending_timestamp_steps": int(
            (viz_df["Date Timestamp"].diff().dt.total_seconds() < 0).sum()
        ),
        "viz_timestamp_precision": (
            "minute"
            if (
                viz_df["Date Timestamp"].dt.second.eq(0)
                & viz_df["Date Timestamp"].dt.microsecond.eq(0)
            ).all()
            else "mixed"
        ),
        "viz_3xxx_series_rows": int(viz_df["TagSeries3K"].sum()),
        "viz_evap_rows": int(viz_df["Is_Evaporator"].sum()),
        "viz_misc_rows": int((~viz_df["Is_Evaporator"]).sum()),
        "train_missing_values": int(train_df[core_cols].isna().sum().sum()),
        "test_missing_values": int(test_df[core_cols].isna().sum().sum()),
        "viz_missing_values": int(
            viz_df[
                [
                    "Date Timestamp",
                    "TagName",
                    "Severity",
                    "Grouping of Alarms",
                    "Naming",
                ]
            ]
            .isna()
            .sum()
            .sum()
        ),
        "viz_exact_duplicate_rows": int(
            viz_df[
                [
                    "Date Timestamp",
                    "TagName",
                    "Severity",
                    "Grouping of Alarms",
                    "Naming",
                ]
            ]
            .duplicated()
            .sum()
        ),
        "viz_unique_complete_row_patterns": int(
            len(
                viz_df.drop_duplicates(
                    subset=[
                        "Date Timestamp",
                        "TagName",
                        "Severity",
                        "Grouping of Alarms",
                        "Naming",
                    ]
                )
            )
        ),
        "train_exact_duplicates": int(train_df[core_cols].duplicated().sum()),
        "train_feature_duplicates": int(train_df[feat_cols].duplicated().sum()),
        "test_exact_duplicates_excl_sno": int(test_df[core_cols].duplicated().sum()),
        "train_chb_rate": float(train_df["CHB"].mean()),
        "test_chb_rate": float(test_df["CHB"].mean()),
        "train_unique_tags": int(len(train_tags)),
        "test_unique_tags": int(len(test_tags)),
        "test_tags_in_train_count": int(len(test_tags & train_tags)),
        "test_rows_with_seen_tag_rate": float(test_df["SO"].isin(train_tags).mean()),
        "train_test_exact_core_overlap_unique": int(
            len(
                pd.merge(
                    train_df[core_cols].drop_duplicates(),
                    test_df[core_cols].drop_duplicates(),
                    how="inner",
                )
            )
        ),
        "train_test_feature_overlap_rows": int(
            pd.merge(
                test_df[feat_cols].reset_index(),
                train_df[feat_cols].drop_duplicates(),
                on=feat_cols,
                how="inner",
            )["index"].nunique()
        ),
        "train_plant_area_counts": train_df["Plant_Area"].value_counts().to_dict(),
        "test_plant_area_counts": test_df["Plant_Area"].value_counts().to_dict(),
    }

    return SAGDDatasetBundle(
        workbook_path=resolved,
        raw_train_df=raw_train,
        raw_test_df=raw_test,
        raw_viz_df=raw_viz,
        raw_markov_df=raw_markov,
        train_df=train_df,
        test_df=test_df,
        legacy_lr_df=legacy_lr_df,
        viz_df=viz_df,
        markov_counts=markov_counts,
        markov_probabilities=markov_probs,
        tag_group_map=tag_group_map,
        audit=audit,
    )
