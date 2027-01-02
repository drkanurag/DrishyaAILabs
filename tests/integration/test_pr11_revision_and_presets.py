"""PR #11 regression tests: active revision pinning, exclusive preset bounds, and adjacent ranges."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from backend.core.database import get_conn
from backend.services import historical_analytics, sagd_import


def _seed_site(db, site_id: str) -> None:
    db.execute(
        "INSERT INTO sites (site_id, name, environment, created_at) VALUES (:p0, :p1, 'SIMULATION', :p2) ON CONFLICT DO NOTHING",
        (site_id, site_id, datetime.now(timezone.utc).isoformat()),
    )


def _insert_rev(
    db, site_id: str, rev_id: str, version: str, status: str, created_at: str
) -> None:
    db.execute(
        """INSERT INTO dataset_revisions
           (import_id, site_id, dataset_name, dataset_version, revision_version,
            source_filename, file_sha256, parser_version, source_rows,
            status, imported_rows, rejected_rows, duplicate_rows,
            source_metadata, quality_report, imported_by, created_at)
           VALUES (:p0, :p1, 'sagd', :p2, :p2, 'x.xlsx', :p3, 'v2', 0,
                   'STAGING', 0, 0, 0, '{}', '{}', 'tester', :p4)""",
        (rev_id, site_id, version, f"sha-{rev_id}", created_at),
    )
    if status != "STAGING":
        db.execute(
            "UPDATE dataset_revisions SET status=:p0 WHERE site_id=:p1 AND import_id=:p2",
            (status, site_id, rev_id),
        )


def _insert_obs(
    db, site_id: str, rev_id: str, row_id: int, occurred_at: str, tag: str = "T1"
) -> None:
    db.execute(
        """INSERT INTO historical_alarm_observations
           (record_id, import_id, site_id, source_sheet, source_row_id,
            occurred_at, source_timezone, tag_name, severity, alarm_group, alarm_type,
            plant_area, is_evaporator, is_3k_series, source_order, row_hash,
            duplicate_fingerprint, original_values, normalized_values)
           VALUES (:p0, :p1, :p2, 'Viz', :p3, :p4, NULL, :p5, 2, 'G1', 'HH',
                   'Evaporator', 1, 0, :p3, :p6, :p6, '{}', '{}')""",
        (
            f"{rev_id}-r-{row_id}",
            rev_id,
            site_id,
            row_id,
            occurred_at,
            tag,
            f"h-{rev_id}-{row_id}",
        ),
    )


def test_dataset_status_pins_active_revision_separate_from_latest_import(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'rev.db'}")
    monkeypatch.setenv("DRISHYA_ENV", "SIMULATION")
    monkeypatch.setenv("AUTH_SECRET", "test-secret-pr11-1234567890")
    import backend.core.database as db_mod

    db_mod.init_database()
    site_id = f"site-rev-{uuid.uuid4().hex[:8]}"
    rev_active = f"rev-a-{uuid.uuid4().hex[:6]}"
    rev_newer = f"rev-n-{uuid.uuid4().hex[:6]}"
    t0 = datetime(2026, 2, 1, 10, 0, 0)
    t_now = datetime.now(timezone.utc)

    with get_conn(site_id=site_id) as db:
        _seed_site(db, site_id)
        _insert_rev(
            db,
            site_id,
            rev_active,
            "v1",
            "STAGING",
            (t_now - timedelta(hours=2)).isoformat(),
        )
        _insert_obs(db, site_id, rev_active, 1, t0.isoformat(sep=" "), "T-ACT")
        db.execute(
            """INSERT INTO historical_markov_matrices
               (site_id, import_id, matrix_kind, current_type, next_type, alarm_count, probability)
               VALUES (:p0, :p1, 'PUBLISHED_ROW_ORDER', 'Flow', 'Pressure', 7, 1.0)""",
            (site_id, rev_active),
        )
        db.execute(
            "UPDATE dataset_revisions SET status='COMPLETED', imported_rows=1 WHERE site_id=:p0 AND import_id=:p1",
            (site_id, rev_active),
        )
        db.execute(
            "INSERT INTO dataset_active (site_id, active_import_id) VALUES (:p0, :p1)",
            (site_id, rev_active),
        )

        # Newer completed revision (not yet active) + pointer change simulation
        _insert_rev(
            db,
            site_id,
            rev_newer,
            "v2",
            "STAGING",
            (t_now - timedelta(minutes=5)).isoformat(),
        )
        _insert_obs(
            db,
            site_id,
            rev_newer,
            1,
            (t0 + timedelta(days=5)).isoformat(sep=" "),
            "T-NEW",
        )
        _insert_obs(
            db,
            site_id,
            rev_newer,
            2,
            (t0 + timedelta(days=6)).isoformat(sep=" "),
            "T-NEW",
        )
        db.execute(
            """INSERT INTO historical_markov_matrices
               (site_id, import_id, matrix_kind, current_type, next_type, alarm_count, probability)
               VALUES (:p0, :p1, 'PUBLISHED_ROW_ORDER', 'Flow', 'Pressure', 42, 1.0)""",
            (site_id, rev_newer),
        )
        db.execute(
            "UPDATE dataset_revisions SET status='COMPLETED', imported_rows=2 WHERE site_id=:p0 AND import_id=:p1",
            (site_id, rev_newer),
        )

        status = sagd_import.dataset_status(db, site_id)
        assert status["historical"]["active_revision_id"] == rev_active
        assert status["historical"]["records"] == 1
        assert status["latest_import"]["import_id"] == rev_newer

        # Switch active pointer to rev_newer; pinned read on rev_active must still return rev_active
        db.execute(
            "UPDATE dataset_active SET active_import_id=:p0 WHERE site_id=:p1",
            (rev_newer, site_id),
        )
        pinned_ov = historical_analytics.overview(
            db, historical_analytics.Filter(site_id, revision_id=rev_active)
        )
        assert pinned_ov["totals"]["records"] == 1
        pinned_markov = historical_analytics.markov(db, site_id, revision_id=rev_active)
        assert pinned_markov["counts"]["Flow"]["Pressure"] == 7
        active_markov = historical_analytics.markov(db, site_id)
        assert active_markov["counts"]["Flow"]["Pressure"] == 42


def test_exclusive_upper_bound_includes_single_tied_last_and_adjacent_ranges(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'excl.db'}")
    monkeypatch.setenv("DRISHYA_ENV", "SIMULATION")
    monkeypatch.setenv("AUTH_SECRET", "test-secret-pr11-bounds-123456")
    import backend.core.database as db_mod

    db_mod.init_database()
    site_id = f"site-bnd-{uuid.uuid4().hex[:8]}"
    t0 = datetime(2026, 3, 1, 12, 0, 0)
    t_mid = t0 + timedelta(seconds=10)
    t_last = t0 + timedelta(seconds=20)
    t_now = datetime.now(timezone.utc)

    # 1. Single row
    rev1 = f"rev-single-{uuid.uuid4().hex[:6]}"
    with get_conn(site_id=site_id) as db:
        _seed_site(db, site_id)
        _insert_rev(
            db, site_id, rev1, "v1", "STAGING", (t_now - timedelta(hours=1)).isoformat()
        )
        _insert_obs(db, site_id, rev1, 1, t0.isoformat(sep=" "), "T-ONE")
        db.execute(
            "UPDATE dataset_revisions SET status='COMPLETED', imported_rows=1 WHERE site_id=:p0 AND import_id=:p1",
            (site_id, rev1),
        )
        db.execute(
            "INSERT INTO dataset_active (site_id, active_import_id) VALUES (:p0, :p1) ON CONFLICT(site_id) DO UPDATE SET active_import_id=excluded.active_import_id",
            (site_id, rev1),
        )
        st = sagd_import.dataset_status(db, site_id)
        excl = st["historical"]["coverage_end_exclusive"]
        assert excl is not None
        assert (
            historical_analytics.overview(
                db,
                historical_analytics.Filter(
                    site_id, start=t0.isoformat(sep=" "), end=excl, revision_id=rev1
                ),
            )["totals"]["records"]
            == 1
        )

    # 2. Tied rows at the last timestamp + adjacent ranges with zero double-counting
    rev2 = f"rev-tied-{uuid.uuid4().hex[:6]}"
    with get_conn(site_id=site_id) as db:
        _insert_rev(db, site_id, rev2, "v2", "STAGING", t_now.isoformat())
        _insert_obs(db, site_id, rev2, 1, t0.isoformat(sep=" "), "T-A")
        _insert_obs(db, site_id, rev2, 2, t_mid.isoformat(sep=" "), "T-B")
        _insert_obs(db, site_id, rev2, 3, t_last.isoformat(sep=" "), "T-C1")
        _insert_obs(db, site_id, rev2, 4, t_last.isoformat(sep=" "), "T-C2")
        _insert_obs(db, site_id, rev2, 5, t_last.isoformat(sep=" "), "T-C3")
        db.execute(
            "UPDATE dataset_revisions SET status='COMPLETED', imported_rows=5 WHERE site_id=:p0 AND import_id=:p1",
            (site_id, rev2),
        )
        db.execute(
            "UPDATE dataset_active SET active_import_id=:p0 WHERE site_id=:p1",
            (rev2, site_id),
        )
        st = sagd_import.dataset_status(db, site_id)
        excl = st["historical"]["coverage_end_exclusive"]
        # Inclusive preset [t0, excl) contains all 5 rows including all 3 tied at t_last
        all_rows = historical_analytics.overview(
            db,
            historical_analytics.Filter(
                site_id, start=t0.isoformat(sep=" "), end=excl, revision_id=rev2
            ),
        )["totals"]["records"]
        assert all_rows == 5
        # Adjacent half-open ranges [t0, t_last) and [t_last, excl) -> 2 + 3 = 5 (no double-counting!)
        first = historical_analytics.overview(
            db,
            historical_analytics.Filter(
                site_id,
                start=t0.isoformat(sep=" "),
                end=t_last.isoformat(sep=" "),
                revision_id=rev2,
            ),
        )["totals"]["records"]
        second = historical_analytics.overview(
            db,
            historical_analytics.Filter(
                site_id, start=t_last.isoformat(sep=" "), end=excl, revision_id=rev2
            ),
        )["totals"]["records"]
        assert (first, second) == (2, 3)
        assert first + second == 5
