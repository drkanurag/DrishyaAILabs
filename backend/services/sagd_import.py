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
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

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
    payload = json.dumps(
        [occurred_at.isoformat(), tag_name, int(severity), alarm_group, alarm_type],
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def load_bundle(path: str | Path):
    """Parse and validate the workbook with the existing research parser."""
    from src.sagd_data import load_sagd_workbook

    return load_sagd_workbook(str(path))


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
        _evaporator,
        _series,
        sheet_order,
    ) in ordered.head(10).itertuples(index=False, name=None):
        preview.append(
            {
                "source_order": int(sheet_order),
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


def _valid_rows(viz):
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
    for (
        occurred_at,
        tag_name,
        severity,
        alarm_group,
        alarm_type,
        is_evaporator,
        is_3k,
        sheet_order,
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
        digest = row_hash(occurred_at, tag, value, group, alarm)
        if digest in seen:
            repeated += 1
        seen.add(digest)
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
                digest,
            )
        )
    return kept, rejected, repeated


def _insert_rows(db: Database, site_id: str, import_id: str, rows: list[tuple]) -> int:
    postgres = db.conn.dialect.name == "postgresql"
    statement = (
        "INSERT {or_ignore} INTO sagd_historical_alarm_records "
        "(record_id, site_id, import_id, source_row_id, occurred_at, "
        "source_timezone, tag_name, severity, alarm_group, alarm_type, "
        "plant_area, is_evaporator, is_3k_series, source_order, row_hash) "
        "VALUES (:p0,:p1,:p2,:p3,:p4,NULL,:p5,:p6,:p7,:p8,:p9,:p10,:p11,:p12,:p13) "
        "{suffix}"
    ).format(
        or_ignore="" if postgres else "OR IGNORE",
        suffix="ON CONFLICT DO NOTHING" if postgres else "",
    )
    for start in range(0, len(rows), CHUNK):
        batch = rows[start : start + CHUNK]
        payload = [
            (
                str(uuid.uuid4()),
                site_id,
                import_id,
                order,
                occurred_at if postgres else occurred_at.isoformat(sep=" "),
                tag,
                value,
                group,
                alarm,
                "Evaporator" if is_evaporator else "Miscellaneous",
                is_evaporator,
                is_3k,
                order,
                digest,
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
                digest,
            ) in batch
        ]
        db.executemany(statement, payload)
    return int(
        db.execute(
            "SELECT COUNT(*) AS n FROM sagd_historical_alarm_records WHERE import_id=:p0",
            (import_id,),
        ).fetchone()["n"]
    )


def _save_markov(db: Database, import_id: str, bundle) -> None:
    counts = bundle.markov_counts
    probs = bundle.markov_probabilities
    rows = [
        (
            import_id,
            str(current),
            str(next_type),
            int(counts.loc[current, next_type]),
            float(probs.loc[current, next_type]),
        )
        for current in counts.index
        for next_type in counts.columns
    ]
    db.executemany(
        "INSERT INTO sagd_markov_transitions "
        "(import_id, current_type, next_type, alarm_count, probability) "
        "VALUES (:p0,:p1,:p2,:p3,:p4)",
        rows,
    )


def _completed_import(db: Database, site_id: str, digest: str):
    return db.execute(
        """SELECT * FROM sagd_imports
           WHERE site_id=:p0 AND file_sha256=:p1 AND status='COMPLETED'""",
        (site_id, digest),
    ).fetchone()


def _version_conflict(db: Database, site_id: str, version: str):
    return db.execute(
        """SELECT file_sha256 FROM sagd_imports
           WHERE site_id=:p0 AND COALESCE(revision_version,dataset_version)=:p1 AND status='COMPLETED'""",
        (site_id, version),
    ).fetchone()


def _serialize_activation(db: Database, site_id: str) -> None:
    if db.conn.dialect.name == "postgresql":
        db.execute("SELECT pg_advisory_xact_lock(hashtext('sagd:' || :p0))", (site_id,))
    else:
        # SQLite serializes writers even when no active row exists yet.
        db.execute(
            "UPDATE sagd_active_revisions SET active_import_id=active_import_id WHERE site_id=:p0",
            (site_id,),
        )


def import_workbook(
    db: Database,
    path: str | Path,
    site_id: str,
    actor: str,
    version: str = "v1",
    replace: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Validate one workbook and optionally store it for one site."""
    resolved = Path(path)
    if not resolved.is_file():
        raise FileNotFoundError("Workbook not found")
    digest = file_sha256(resolved)
    if not dry_run:
        _serialize_activation(db, site_id)
    existing = _completed_import(db, site_id, digest)
    if existing is not None:
        return {
            "status": "ALREADY_IMPORTED",
            "import_id": existing["import_id"],
            "imported_rows": int(existing["imported_rows"]),
            "coverage_start": str(existing["coverage_start"]),
            "coverage_end": str(existing["coverage_end"]),
            "message": "This workbook is already imported for this site.",
        }
    clash = _version_conflict(db, site_id, version)
    if clash is not None and not replace:
        raise ValueError(
            f"Dataset version {version!r} already exists. Use a new version "
            "name or request a replacement."
        )

    bundle = load_bundle(resolved)
    summary = workbook_summary(bundle)
    rows, rejected, repeated = _valid_rows(bundle.viz_df)
    summary.update(
        {
            "file_sha256": digest,
            "imported_rows": len(rows),
            "rejected_rows": rejected,
            "duplicate_rows": repeated,
            "duplicate_note": "Repeated fields are retained as original source observations; the log cannot establish whether these are duplicate logging or distinct events.",
            "dataset_version": version,
        }
    )
    if dry_run:
        summary["status"] = "VALIDATED"
        return summary

    import_id = str(uuid.uuid4())
    db.execute(
        """INSERT INTO sagd_imports
           (import_id, site_id, dataset_name, dataset_version, revision_version, file_sha256, status,
            source_rows, imported_rows, rejected_rows, duplicate_rows,
            coverage_start, coverage_end, imported_by, created_at, completed_at)
           VALUES (:p0,:p1,:p2,:p3,:p4,:p5,'RUNNING',:p6,0,0,0,NULL,NULL,:p7,:p8,NULL)""",
        (
            import_id,
            site_id,
            DATASET_NAME,
            import_id if clash else version,
            version,
            digest,
            summary["sheets"]["historical_rows"],
            actor,
            _now() if db.conn.dialect.name == "postgresql" else _now().isoformat(),
        ),
    )
    if not rows:
        raise ValueError("Workbook contains no valid historical records")
    stored = _insert_rows(db, site_id, import_id, rows)
    if stored != len(rows):
        raise ValueError("Workbook contains duplicate source row positions")
    _save_markov(db, import_id, bundle)
    db.execute(
        """UPDATE sagd_imports
           SET status='COMPLETED', imported_rows=:p0, rejected_rows=:p1,
               duplicate_rows=:p2, coverage_start=:p3, coverage_end=:p4,
               completed_at=:p5
           WHERE import_id=:p6""",
        (
            stored,
            rejected,
            repeated,
            (
                bundle.viz_df["Date Timestamp"].min().to_pydatetime()
                if db.conn.dialect.name == "postgresql"
                else bundle.viz_df["Date Timestamp"].min().isoformat(sep=" ")
            ),
            (
                bundle.viz_df["Date Timestamp"].max().to_pydatetime()
                if db.conn.dialect.name == "postgresql"
                else bundle.viz_df["Date Timestamp"].max().isoformat(sep=" ")
            ),
            _now() if db.conn.dialect.name == "postgresql" else _now().isoformat(),
            import_id,
        ),
    )
    activate_revision(db, site_id, import_id)
    summary.update(
        {"status": "IMPORTED", "import_id": import_id, "stored_rows": stored}
    )
    return summary


def activate_revision(db: Database, site_id: str, import_id: str) -> None:
    _serialize_activation(db, site_id)
    revision = db.execute(
        """SELECT import_id FROM sagd_imports
           WHERE site_id=:p0 AND import_id=:p1 AND status='COMPLETED'""",
        (site_id, import_id),
    ).fetchone()
    if not revision:
        raise LookupError("Dataset revision not found")
    db.execute(
        """INSERT INTO sagd_active_revisions (site_id, active_import_id)
           VALUES (:p0,:p1) ON CONFLICT (site_id)
           DO UPDATE SET active_import_id=excluded.active_import_id""",
        (site_id, import_id),
    )


def dataset_status(db: Database, site_id: str) -> dict[str, Any]:
    """Return the data sources of one site without mixing them."""
    latest = db.execute(
        """SELECT * FROM sagd_imports WHERE site_id=:p0
           ORDER BY created_at DESC LIMIT 1""",
        (site_id,),
    ).fetchone()
    active = db.execute(
        "SELECT active_import_id FROM sagd_active_revisions WHERE site_id=:p0",
        (site_id,),
    ).fetchone()
    historical = db.execute(
        """SELECT COUNT(*) AS n, COUNT(DISTINCT tag_name) AS tags,
                  MIN(occurred_at) AS first_at, MAX(occurred_at) AS last_at
           FROM sagd_historical_alarm_records WHERE site_id=:p0 AND import_id=(
               SELECT active_import_id FROM sagd_active_revisions WHERE site_id=:p0
           )""",
        (site_id,),
    ).fetchone()
    operational = db.execute(
        """SELECT COUNT(*) AS n, MAX(occurred_at) AS last_at
           FROM alarm_events WHERE site_id=:p0""",
        (site_id,),
    ).fetchone()
    return {
        "site_id": site_id,
        "active_import_id": active["active_import_id"] if active else None,
        "historical": {
            "records": int(historical["n"] or 0),
            "unique_tags": int(historical["tags"] or 0),
            "coverage_start": str(historical["first_at"])
            if historical["first_at"]
            else None,
            "coverage_end": str(historical["last_at"])
            if historical["last_at"]
            else None,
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
        """SELECT import_id, COALESCE(revision_version,dataset_version) AS dataset_version, status, source_rows, imported_rows,
                  rejected_rows, duplicate_rows, coverage_start, coverage_end,
                  imported_by, created_at, completed_at
           FROM sagd_imports WHERE site_id=:p0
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
