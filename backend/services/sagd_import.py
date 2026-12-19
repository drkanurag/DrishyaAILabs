"""Import the authorized SAGD historical workbook into its own tables.

The workbook is a timestamp-only alarm log. It is never written to
``alarm_events`` and never treated as an ACTIVE or CLEARED transition.

Import rules:

- one workbook file is imported once per site, keyed by its SHA-256;
- rows keep the original timezone-naive timestamp and the original order;
- each row has a hash so a repeated row is counted, not stored twice;
- a new dataset version needs an explicit ``replace`` request.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from backend.core.database import Database

CHUNK = 2000
SEVERITY_RANGE = (1, 4)
DATASET_NAME = "IM009B SAGD historical alarm log"
COLUMNS = (
    "Date Timestamp",
    "TagName",
    "Severity",
    "Grouping of Alarms",
    "Naming",
    "Is_Evaporator",
    "TagSeries3K",
    "Sheet_Order",
    "Source_Row_Number",
)


def file_sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def row_hash(
    occurred_at: datetime,
    tag_name: str,
    severity: int,
    alarm_group: str,
    alarm_type: str,
) -> str:
    return duplicate_fingerprint(
        occurred_at, tag_name, severity, alarm_group, alarm_type
    )


def digest(parts: list[Any]) -> str:
    payload = json.dumps(
        parts,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def observation_id(workbook_sha256: str, sheet_name: str, row_number: int) -> str:
    return digest([workbook_sha256, sheet_name, row_number])


def duplicate_fingerprint(
    occurred_at: datetime,
    tag_name: str,
    severity: int,
    alarm_group: str,
    alarm_type: str,
) -> str:
    return digest(
        [
            occurred_at.isoformat(),
            tag_name,
            int(severity),
            alarm_group,
            alarm_type,
        ]
    )


def _now() -> datetime:
    return datetime.now(timezone.utc)


def load_bundle(
    path: str | Path, progress_callback: Callable[[int], None] | None = None
):
    """Parse and validate the workbook with the existing research parser."""
    from src.sagd_data import load_sagd_workbook

    return load_sagd_workbook(str(path), progress_callback=progress_callback)


def workbook_summary(bundle) -> dict[str, Any]:
    """Return validation facts and the first records for a preview."""
    viz = bundle.viz_df
    ordered = viz.loc[:, list(COLUMNS)]
    preview = []
    for (
        occurred_at,
        tag_name,
        severity,
        alarm_group,
        alarm_type,
        _,
        _,
        sheet_order,
        source_row_number,
    ) in ordered.head(10).itertuples(index=False, name=None):
        preview.append(
            {
                "source_order": int(sheet_order),
                "source_row_number": int(source_row_number),
                "occurred_at": occurred_at.isoformat(),
                "tag_name": str(tag_name),
                "severity": int(severity),
                "alarm_group": str(alarm_group),
                "alarm_type": str(alarm_type),
            }
        )
    return {
        "dataset_name": DATASET_NAME,
        "workbook": bundle.workbook_path.name,
        "audit": _jsonable(bundle.audit),
        "sheets": {
            "training_rows": int(len(bundle.train_df)),
            "test_rows": int(len(bundle.test_df)),
            "historical_rows": int(len(viz)),
        },
        "unique_tags": int(viz["TagName"].nunique()),
        "coverage_start": viz["Date Timestamp"].min().isoformat(),
        "coverage_end": viz["Date Timestamp"].max().isoformat(),
        "severity_counts": {
            str(int(k)): int(v)
            for k, v in viz["Severity"].value_counts().sort_index().items()
        },
        "alarm_type_counts": {
            str(k): int(v) for k, v in viz["Naming"].value_counts().items()
        },
        "alarm_group_counts": {
            str(k): int(v) for k, v in viz["Grouping of Alarms"].value_counts().items()
        },
        "evaporator_rows": int(viz["Is_Evaporator"].sum()),
        "miscellaneous_rows": int((~viz["Is_Evaporator"]).sum()),
        "missing_values": int(
            viz[["Date Timestamp", "TagName", "Severity", "Naming"]].isna().sum().sum()
        ),
        "timezone": "not specified in the workbook; original naive timestamps kept",
        "preview": preview,
    }


def _jsonable(value):
    if value is None:
        return None
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if hasattr(value, "to_pydatetime"):
        return value.to_pydatetime().isoformat()
    if hasattr(value, "isoformat") and not isinstance(value, str):
        return value.isoformat()
    if hasattr(value, "item"):
        value = value.item()
    if isinstance(value, float) and not (-float("inf") < value < float("inf")):
        return None
    return value


def _valid_rows(viz, raw_viz=None):
    """Return rows to store, the rejected count and the repeated-field count.

    Repeated fields are kept. Three alarms on the same tag in the same minute
    are separate records and are the evidence for repetition analysis.
    """
    rejected = 0
    repeated = 0
    kept: list[tuple] = []
    seen: set[str] = set()
    low, high = SEVERITY_RANGE
    ordered = viz.loc[:, list(COLUMNS)]
    source_columns = [
        "Date Timestamp",
        "TagName",
        "Severity",
        "Grouping of Alarms",
        "Naming",
    ]
    for (
        occurred_at,
        tag_name,
        severity,
        alarm_group,
        alarm_type,
        is_evaporator,
        is_3k,
        sheet_order,
        source_row_number,
    ) in ordered.itertuples(index=False, name=None):
        tag = str(tag_name).strip()
        group = str(alarm_group).strip()
        alarm = str(alarm_type).strip()
        value = int(severity)
        if hasattr(occurred_at, "to_pydatetime"):
            occurred_at = occurred_at.to_pydatetime()
        if (
            not isinstance(occurred_at, datetime)
            or not tag
            or not group
            or not alarm
            or not low <= value <= high
        ):
            rejected += 1
            continue
        fingerprint = duplicate_fingerprint(occurred_at, tag, value, group, alarm)
        if fingerprint in seen:
            repeated += 1
        seen.add(fingerprint)
        source_row = (
            raw_viz.iloc[int(source_row_number) - 2] if raw_viz is not None else None
        )
        normalized_source_values = (
            occurred_at,
            tag_name,
            severity,
            alarm_group,
            alarm_type,
        )
        original_values = {
            column: _jsonable(
                source_row[column]
                if source_row is not None
                else normalized_source_values[index]
            )
            for index, column in enumerate(source_columns)
        }
        kept.append(
            (
                occurred_at,
                tag,
                value,
                group,
                alarm,
                bool(is_evaporator),
                bool(is_3k),
                int(sheet_order),
                int(source_row_number),
                fingerprint,
                json.dumps(original_values, ensure_ascii=False, allow_nan=False),
                json.dumps(
                    {
                        "occurred_at": occurred_at.isoformat(),
                        "tag_name": tag,
                        "severity": value,
                        "alarm_group": group,
                        "alarm_type": alarm,
                        "plant_area": "Evaporator"
                        if is_evaporator
                        else "Miscellaneous",
                    },
                    ensure_ascii=False,
                    allow_nan=False,
                ),
            )
        )
    return kept, rejected, repeated


def _insert_rows(
    db: Database,
    site_id: str,
    import_id: str,
    rows: list[tuple],
    workbook_sha256: str,
    progress_callback: Callable[[int], None] | None = None,
) -> int:
    postgres = db.conn.dialect.name == "postgresql"
    statement = (
        "INSERT {or_ignore} INTO historical_alarm_observations "
        "(record_id, site_id, import_id, source_sheet, source_row_id, occurred_at, "
        "source_timezone, tag_name, severity, alarm_group, alarm_type, "
        "plant_area, is_evaporator, is_3k_series, source_order, row_hash, "
        "duplicate_fingerprint, original_values, normalized_values) "
        "VALUES (:p0,:p1,:p2,:p3,:p4,:p5,NULL,:p6,:p7,:p8,:p9,:p10,"
        ":p11,:p12,:p13,:p14,:p15,:p16,:p17) "
        "{suffix}"
    ).format(
        or_ignore="" if postgres else "OR IGNORE",
        suffix="ON CONFLICT DO NOTHING" if postgres else "",
    )
    for start in range(0, len(rows), CHUNK):
        batch = rows[start : start + CHUNK]
        payload = [
            (
                "",
                site_id,
                import_id,
                "Data for Visualization",
                source_row_number,
                occurred_at if postgres else occurred_at.isoformat(sep=" "),
                tag,
                value,
                group,
                alarm,
                "Evaporator" if is_evaporator else "Miscellaneous",
                is_evaporator,
                is_3k,
                order,
                fingerprint,
                fingerprint,
                original_values,
                normalized_values,
            )
            for (
                occurred_at,
                tag,
                value,
                group,
                alarm,
                is_evaporator,
                is_3k,
                order,
                source_row_number,
                fingerprint,
                original_values,
                normalized_values,
            ) in batch
        ]
        payload = [
            (
                observation_id(workbook_sha256, row[3], row[4]),
                *row[1:],
            )
            for row in payload
        ]
        db.executemany(statement, payload)
        if progress_callback and (
            start // CHUNK % 5 == 0 or start + len(batch) == len(rows)
        ):
            progress_callback(20 + int(55 * (start + len(batch)) / max(len(rows), 1)))
    return int(
        db.execute(
            "SELECT COUNT(*) AS n FROM historical_alarm_observations WHERE import_id=:p0",
            (import_id,),
        ).fetchone()["n"]
    )


def _save_markov(db: Database, site_id: str, import_id: str, bundle) -> dict[str, Any]:
    counts = bundle.markov_counts
    probs = bundle.markov_probabilities
    rows = [
        (
            site_id,
            import_id,
            "PUBLISHED_ROW_ORDER",
            str(current),
            str(next_type),
            int(counts.loc[current, next_type]),
            float(probs.loc[current, next_type]),
        )
        for current in counts.index
        for next_type in counts.columns
    ]
    db.executemany(
        "INSERT INTO historical_markov_matrices "
        "(site_id, import_id, matrix_kind, current_type, next_type, alarm_count, probability) "
        "VALUES (:p0,:p1,:p2,:p3,:p4,:p5,:p6)",
        rows,
    )
    types = [str(value) for value in counts.index]
    normalized_types = {value.casefold(): value for value in types}
    timestamp_groups: list[tuple[Any, str | None]] = []
    ambiguous_timestamp_groups = 0
    unknown_type_rows = 0
    for timestamp, group in bundle.viz_df.groupby("Date Timestamp", sort=True):
        labels = [
            normalized_types.get(str(value).strip().casefold())
            for value in group["Naming"]
        ]
        if len(group) != 1 or labels[0] is None:
            timestamp_groups.append((timestamp.to_pydatetime(), None))
            if len(group) != 1:
                ambiguous_timestamp_groups += 1
            if any(label is None for label in labels):
                unknown_type_rows += len(group)
        else:
            timestamp_groups.append((timestamp.to_pydatetime(), labels[0]))

    training_counts = {
        current: {next_type: 0 for next_type in types} for current in types
    }
    train_edges: list[tuple[str, str]] = []
    holdout_edges: list[tuple[str, str]] = []
    split_at = None
    if len(timestamp_groups) >= 5:
        split_at = timestamp_groups[max(1, int(len(timestamp_groups) * 0.8))][0]
        for current, following in zip(timestamp_groups, timestamp_groups[1:]):
            current_at, current_type = current
            next_at, next_type = following
            if current_type is None or next_type is None:
                continue
            edge = (current_type, next_type)
            if next_at < split_at:
                training_counts[current_type][next_type] += 1
                train_edges.append(edge)
            elif current_at >= split_at:
                holdout_edges.append(edge)

    transition_rows = [
        (
            site_id,
            import_id,
            "CHRONOLOGICAL_TRAINING",
            current,
            next_type,
            training_counts[current][next_type],
            (
                training_counts[current][next_type]
                / sum(training_counts[current].values())
                if sum(training_counts[current].values())
                else 0.0
            ),
        )
        for current in types
        for next_type in types
    ]
    db.executemany(
        "INSERT INTO historical_markov_matrices "
        "(site_id, import_id, matrix_kind, current_type, next_type, alarm_count, probability) "
        "VALUES (:p0,:p1,:p2,:p3,:p4,:p5,:p6)",
        transition_rows,
    )
    train_next_counts = {label: 0 for label in types}
    for _, next_type in train_edges:
        train_next_counts[next_type] += 1
    majority_type = max(types, key=lambda label: train_next_counts[label])
    predictions = [
        (
            current,
            max(types, key=lambda label: training_counts[current][label]),
            following,
        )
        for current, following in holdout_edges
        if sum(training_counts[current].values()) > 0
    ]
    supported = len(predictions)
    correct = sum(prediction == actual for _, prediction, actual in predictions)
    baseline_correct = sum(majority_type == actual for _, actual in holdout_edges)
    accuracy = correct / supported if supported else None
    baseline_accuracy = baseline_correct / len(holdout_edges) if holdout_edges else None
    release_eligible = bool(
        supported >= 100 and accuracy is not None and accuracy >= 0.75
    )
    return {
        "status": "EVALUATED" if supported else "INSUFFICIENT_CHRONOLOGICAL_SUPPORT",
        "split_method": "chronological 80/20 split at distinct source timestamps",
        "split_at": split_at.isoformat(sep=" ") if split_at else None,
        "training_transitions": len(train_edges),
        "holdout_transitions": len(holdout_edges),
        "scored_holdout_transitions": supported,
        "prediction_coverage": (
            supported / len(holdout_edges) if holdout_edges else None
        ),
        "top1_accuracy": accuracy,
        "majority_baseline_accuracy": baseline_accuracy,
        "ambiguous_timestamp_groups_excluded": ambiguous_timestamp_groups,
        "unknown_alarm_type_rows_excluded": unknown_type_rows,
        "release_eligible": release_eligible,
        "operational_predictions_enabled": False,
        "limitations": [
            "Equal timestamps are unordered and excluded from chronological transitions.",
            "Only exact source labels matching the workbook type vocabulary are used.",
            "This retrospective holdout does not authorize operational forecasts.",
        ],
    }


def _save_chb_samples(
    db: Database, site_id: str, import_id: str, bundle, workbook_sha256: str
) -> None:
    rows = []
    for sheet_name, raw_frame, frame in (
        ("Training Data 20000", bundle.raw_train_df, bundle.train_df),
        ("Test Data for LR and DT", bundle.raw_test_df, bundle.test_df),
    ):
        for (_, normalized), (_, original) in zip(
            frame.iterrows(), raw_frame.iterrows()
        ):
            source_row = int(normalized["Source_Row_Number"])
            normalized_values = {
                key: _jsonable(value) for key, value in normalized.to_dict().items()
            }
            original_values = {
                key: _jsonable(value) for key, value in original.to_dict().items()
            }
            features = {
                key: normalized_values[key]
                for key in normalized_values
                if key not in {"CHB", "Source_Row_Number", "Alarm_Group", "Plant_Area"}
            }
            rows.append(
                (
                    digest([workbook_sha256, sheet_name, source_row]),
                    site_id,
                    import_id,
                    sheet_name,
                    source_row,
                    str(normalized["SO"]),
                    int(normalized["CHB"]),
                    json.dumps(original_values, ensure_ascii=False, allow_nan=False),
                    json.dumps(normalized_values, ensure_ascii=False, allow_nan=False),
                    json.dumps(features, ensure_ascii=False, allow_nan=False),
                )
            )
    statement = (
        "INSERT INTO historical_chb_samples "
        "(sample_id,site_id,import_id,source_sheet,source_row_id,tag_name,"
        "chb_label,original_values,normalized_values,features) "
        "VALUES (:p0,:p1,:p2,:p3,:p4,:p5,:p6,:p7,:p8,:p9)"
    )
    for start in range(0, len(rows), CHUNK):
        db.executemany(statement, rows[start : start + CHUNK])


def _completed_import(db: Database, site_id: str, digest: str):
    return db.execute(
        """SELECT * FROM dataset_revisions
           WHERE site_id=:p0 AND file_sha256=:p1 AND status='COMPLETED'""",
        (site_id, digest),
    ).fetchone()


def _version_conflict(db: Database, site_id: str, version: str):
    return db.execute(
        """SELECT file_sha256 FROM dataset_revisions
           WHERE site_id=:p0 AND dataset_version=:p1 AND status='COMPLETED'""",
        (site_id, version),
    ).fetchone()


def _serialize_activation(db: Database, site_id: str) -> None:
    if db.conn.dialect.name == "postgresql":
        db.execute(
            "SELECT pg_advisory_xact_lock(hashtext('dataset:' || :p0))",
            (site_id,),
        )
    else:
        db.execute(
            "UPDATE dataset_active SET active_import_id=active_import_id WHERE site_id=:p0",
            (site_id,),
        )


def activate_revision(
    db: Database,
    site_id: str,
    import_id: str,
    expected_active_revision: str | None = None,
) -> None:
    _serialize_activation(db, site_id)
    revision = db.execute(
        """SELECT import_id FROM dataset_revisions
           WHERE site_id=:p0 AND import_id=:p1 AND status='COMPLETED'""",
        (site_id, import_id),
    ).fetchone()
    if revision is None:
        raise LookupError("Dataset revision not found.")
    current = db.execute(
        "SELECT active_import_id FROM dataset_active WHERE site_id=:p0",
        (site_id,),
    ).fetchone()
    actual = current["active_import_id"] if current else None
    if actual != expected_active_revision:
        raise ValueError("Active dataset revision changed before publication.")
    if current:
        result = db.execute(
            """UPDATE dataset_active SET active_import_id=:p0
               WHERE site_id=:p1 AND active_import_id=:p2""",
            (import_id, site_id, expected_active_revision),
        )
    else:
        result = db.execute(
            """INSERT INTO dataset_active(site_id,active_import_id)
               VALUES(:p0,:p1) ON CONFLICT(site_id) DO NOTHING""",
            (site_id, import_id),
        )
    if result.rowcount != 1:
        raise ValueError("Active dataset revision changed before publication.")


def _already_imported_payload(existing: Any) -> dict[str, Any]:
    return {
        "status": "ALREADY_IMPORTED",
        "import_id": existing["import_id"],
        "imported_rows": int(existing["imported_rows"]),
        "coverage_start": str(existing["coverage_start"]),
        "coverage_end": str(existing["coverage_end"]),
        "message": "This workbook is already imported for this site.",
    }


def import_workbook(
    db: Database,
    path: str | Path,
    site_id: str,
    actor: str,
    version: str = "v1",
    replace: bool = False,
    dry_run: bool = False,
    expected_active_revision: str | None = None,
    check_active_revision: bool = False,
    progress_callback: Callable[[int], None] | None = None,
    parse_progress_callback: Callable[[int], None] | None = None,
    source_filename: str | None = None,
) -> dict[str, Any]:
    """Validate one workbook and optionally store it for one site."""
    resolved = Path(path)
    if not resolved.is_file():
        raise FileNotFoundError("Workbook not found")
    digest = file_sha256(resolved)
    # Fast-path repeat uploads before spending CPU parsing the workbook.
    # Still validate active revision expectations under the lock when required.
    fast_existing = _completed_import(db, site_id, digest)
    if fast_existing is not None:
        if not dry_run:
            _serialize_activation(db, site_id)
        if check_active_revision:
            fast_active = db.execute(
                "SELECT active_import_id FROM dataset_active WHERE site_id=:p0",
                (site_id,),
            ).fetchone()
            if (
                fast_active["active_import_id"] if fast_active else None
            ) != expected_active_revision:
                raise ValueError(
                    "Active dataset revision changed while this import was queued."
                )
        return _already_imported_payload(fast_existing)
    # Parse before acquiring the activation lock; keep revision checks below under it.
    bundle = (
        load_bundle(resolved, parse_progress_callback)
        if parse_progress_callback
        else load_bundle(resolved)
    )
    if not dry_run:
        _serialize_activation(db, site_id)
    active = db.execute(
        "SELECT active_import_id FROM dataset_active WHERE site_id=:p0",
        (site_id,),
    ).fetchone()
    active_import_id = active["active_import_id"] if active else None
    if check_active_revision and active_import_id != expected_active_revision:
        raise ValueError(
            "Active dataset revision changed while this import was queued."
        )
    existing = _completed_import(db, site_id, digest)
    if existing is not None:
        return _already_imported_payload(existing)
    clash = _version_conflict(db, site_id, version)
    if clash is not None and not replace:
        raise ValueError(
            f"Dataset version {version!r} already exists. Use a new version "
            "name or request a replacement."
        )

    if progress_callback:
        progress_callback(15)
    summary = workbook_summary(bundle)
    rows, rejected, repeated = _valid_rows(bundle.viz_df, bundle.raw_viz_df)
    summary.update(
        {
            "file_sha256": digest,
            "imported_rows": len(rows),
            "rejected_rows": rejected,
            "duplicate_rows": repeated,
            "duplicate_note": "Exact row patterns are retained and distinguished by source sheet and row; duplicates are not assumed erroneous.",
            "dataset_version": version,
        }
    )
    if dry_run:
        if progress_callback:
            progress_callback(90)
        summary["status"] = "VALIDATED"
        return summary

    import_id = str(uuid.uuid4())
    db.execute(
        """INSERT INTO dataset_revisions
           (import_id, site_id, dataset_name, dataset_version, revision_version,
            source_filename, file_sha256, parser_version, status,
            source_rows, imported_rows, rejected_rows, duplicate_rows,
            coverage_start, coverage_end, source_metadata, quality_report,
            imported_by, previous_import_id, created_at, completed_at)
           VALUES (:p0,:p1,:p2,:p3,:p4,:p5,:p6,:p7,'STAGING',
            :p8,0,0,0,NULL,NULL,:p9,:p10,:p11,:p12,:p13,NULL)""",
        (
            import_id,
            site_id,
            DATASET_NAME,
            version,
            version,
            source_filename if source_filename is not None else resolved.name,
            digest,
            "sagd-workbook-v2",
            summary["sheets"]["historical_rows"],
            json.dumps(
                {
                    "sheet_names": bundle.audit.get("workbook_sheet_names", []),
                    "sheet_mapping": bundle.audit.get("sheet_mapping", {}),
                    "timezone": "unknown; source timestamps remain timezone-naive",
                },
                ensure_ascii=False,
                allow_nan=False,
            ),
            json.dumps(summary, ensure_ascii=False, allow_nan=False, default=str),
            actor,
            active_import_id,
            _now().isoformat(),
        ),
    )
    if not rows:
        raise ValueError("Workbook contains no valid historical records.")
    stored = _insert_rows(db, site_id, import_id, rows, digest, progress_callback)
    if stored != len(rows):
        raise ValueError("Workbook source-row identities are not unique.")
    _save_chb_samples(db, site_id, import_id, bundle, digest)
    if progress_callback:
        progress_callback(82)
    summary["chronological_markov"] = _save_markov(db, site_id, import_id, bundle)
    if progress_callback:
        progress_callback(92)
    db.execute(
        """UPDATE dataset_revisions SET quality_report=:p0
           WHERE site_id=:p1 AND import_id=:p2 AND status='STAGING'""",
        (
            json.dumps(summary, ensure_ascii=False, allow_nan=False, default=str),
            site_id,
            import_id,
        ),
    )
    db.execute(
        """UPDATE dataset_revisions
           SET status='COMPLETED', imported_rows=:p0, rejected_rows=:p1,
               duplicate_rows=:p2, coverage_start=:p3, coverage_end=:p4,
               completed_at=:p5
           WHERE site_id=:p6 AND import_id=:p7 AND status='STAGING'""",
        (
            stored,
            rejected,
            repeated,
            bundle.viz_df["Date Timestamp"].min().to_pydatetime().isoformat(),
            bundle.viz_df["Date Timestamp"].max().to_pydatetime().isoformat(),
            _now().isoformat(),
            site_id,
            import_id,
        ),
    )
    activate_revision(db, site_id, import_id, expected_active_revision=active_import_id)
    summary.update(
        {"status": "IMPORTED", "import_id": import_id, "stored_rows": stored}
    )
    return summary


def _exclusive_upper_bound(value: Any) -> str | None:
    """Return a half-open exclusive upper bound (+1 microsecond) for preset queries."""
    if value is None:
        return None
    dt = (
        value
        if isinstance(value, datetime)
        else datetime.fromisoformat(str(value).replace(" ", "T", 1))
    )
    if dt.tzinfo is not None and dt.utcoffset() is not None:
        return None
    return (dt + timedelta(microseconds=1)).isoformat(sep=" ")


def dataset_status(db: Database, site_id: str) -> dict[str, Any]:
    """Return the data sources of one site without mixing them."""
    active_row = db.execute(
        "SELECT active_import_id FROM dataset_active WHERE site_id=:p0",
        (site_id,),
    ).fetchone()
    active_revision_id = (
        str(active_row["active_import_id"])
        if active_row is not None and active_row["active_import_id"] is not None
        else None
    )
    latest = db.execute(
        """SELECT * FROM dataset_revisions WHERE site_id=:p0
           ORDER BY created_at DESC LIMIT 1""",
        (site_id,),
    ).fetchone()
    if active_revision_id is not None:
        historical = db.execute(
            """SELECT COUNT(*) AS n, COUNT(DISTINCT tag_name) AS tags,
                      MIN(occurred_at) AS first_at, MAX(occurred_at) AS last_at
               FROM historical_alarm_observations
               WHERE site_id=:p0 AND import_id=:p1""",
            (site_id, active_revision_id),
        ).fetchone()
    else:
        historical = {"n": 0, "tags": 0, "first_at": None, "last_at": None}
    operational = db.execute(
        """SELECT COUNT(*) AS n, MAX(occurred_at) AS last_at
           FROM alarm_events WHERE site_id=:p0""",
        (site_id,),
    ).fetchone()
    last_at = historical["last_at"]
    return {
        "site_id": site_id,
        "historical": {
            "active_revision_id": active_revision_id,
            "records": int(historical["n"] or 0),
            "unique_tags": int(historical["tags"] or 0),
            "coverage_start": str(historical["first_at"])
            if historical["first_at"]
            else None,
            "coverage_end": str(last_at) if last_at else None,
            "coverage_end_exclusive": _exclusive_upper_bound(last_at),
            "source": "HISTORICAL CASE DATA",
        },
        "operational": {
            "events": int(operational["n"] or 0),
            "latest_event_at": str(operational["last_at"])
            if operational["last_at"]
            else None,
            "source": "LIVE OPERATIONAL DATA",
        },
        "latest_import": (
            {
                "import_id": latest["import_id"],
                "dataset_version": latest["revision_version"]
                or latest["dataset_version"],
                "status": latest["status"],
                "imported_rows": int(latest["imported_rows"]),
                "coverage_start": str(latest["coverage_start"])
                if latest["coverage_start"]
                else None,
                "coverage_end": str(latest["coverage_end"])
                if latest["coverage_end"]
                else None,
                "completed_at": str(latest["completed_at"])
                if latest["completed_at"]
                else None,
            }
            if latest is not None
            else None
        ),
    }


def import_history(db: Database, site_id: str, limit: int = 20) -> list[dict]:
    rows = db.execute(
        """SELECT import_id, dataset_version, status, source_rows, imported_rows,
                  rejected_rows, duplicate_rows, coverage_start, coverage_end,
                  imported_by, created_at, completed_at
           FROM dataset_revisions WHERE site_id=:p0
           ORDER BY created_at DESC LIMIT :p1""",
        (site_id, limit),
    ).fetchall()
    return [
        {
            key: (str(value) if key.endswith("_at") and value is not None else value)
            for key, value in dict(row).items()
        }
        for row in rows
    ]
