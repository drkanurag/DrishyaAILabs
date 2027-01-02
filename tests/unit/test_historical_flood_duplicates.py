"""Regression test for Finding 10: flood duplicate counts match the selected date range."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from backend.app.config import settings
from backend.core.database import get_conn, init_database
from backend.services.historical_analytics import Filter, floods


def test_flood_duplicate_sensitivity_matches_selected_range_not_lookback(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite:///{tmp_path / 'hist.db'}")
    monkeypatch.setattr(settings, "ENVIRONMENT", "TEST")
    monkeypatch.setattr(settings, "SEED", False)
    init_database()
    now = datetime.now(timezone.utc).isoformat()
    with get_conn(site_id="s1") as db:
        db.execute(
            "INSERT INTO sites(site_id,name,region,timezone,environment,created_at) VALUES ('s1','S1','AB','UTC','SIMULATION',:p0)",
            (now,),
        )
        db.execute(
            """INSERT INTO dataset_revisions
               (site_id,import_id,dataset_name,dataset_version,source_filename,
                file_sha256,parser_version,status,source_rows,imported_rows,
                rejected_rows,duplicate_rows,source_metadata,quality_report,
                imported_by,created_at)
               VALUES ('s1','r1','sagd','v1','test.xlsx','abc','1.0','READY',3,3,0,1,'{}','{}','admin',:p0)""",
            (now,),
        )
        # Two duplicate rows INSIDE lookback window (before 10:00)
        for i in (1, 2):
            db.execute(
                """INSERT INTO historical_alarm_observations
                   (record_id,site_id,import_id,source_sheet,source_row_id,occurred_at,
                    tag_name,severity,alarm_group,alarm_type,plant_area,is_evaporator,
                    is_3k_series,source_order,row_hash,duplicate_fingerprint,
                    original_values,normalized_values)
                   VALUES (:p0,'s1','r1','viz',:p1,'2025-01-01 09:55:00',
                           'T1',1,'G1','A1','PA1',0,0,:p1,:p2,'fp-dup','{}','{}')""",
                (f"rec-{i}", i, f"hash-{i}"),
            )
        # One unique row INSIDE the selected [10:00, 10:30) range
        db.execute(
            """INSERT INTO historical_alarm_observations
               (record_id,site_id,import_id,source_sheet,source_row_id,occurred_at,
                tag_name,severity,alarm_group,alarm_type,plant_area,is_evaporator,
                is_3k_series,source_order,row_hash,duplicate_fingerprint,
                original_values,normalized_values)
               VALUES ('rec-3','s1','r1','viz',3,'2025-01-01 10:05:00',
                       'T2',1,'G1','A1','PA1',0,0,3,'hash-3','fp-uniq','{}','{}')""",
        )
        flt = Filter(
            "s1",
            start="2025-01-01 10:00:00",
            end="2025-01-01 10:30:00",
            revision_id="r1",
        )
        result = floods(db, flt)

    assert result["records"] == 1
    assert result["duplicate_sensitivity"]["distinct_patterns"] == 1
    assert result["duplicate_sensitivity"]["repeated_rows"] == 0
    assert (
        result["duplicate_sensitivity"]["distinct_patterns"]
        + result["duplicate_sensitivity"]["repeated_rows"]
        == result["records"]
    )
