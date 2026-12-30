"""SAGD dataset import, historical analytics and upload-endpoint tests.

The workbook tests run only when the authorized workbook is present. Set
``DRISHYA_SAGD_DATASET_PATH`` or place ``IM009B-XLS-ENG.xlsx`` in ``data/``.

The workbook is copyrighted. No row of it is printed here or committed.
"""

from __future__ import annotations

import os
import secrets
from pathlib import Path

import pytest
import pandas as pd
from fastapi.testclient import TestClient

from backend.services import historical_analytics as analytics
from backend.services.sagd_import import dataset_status, import_workbook

PASSWORD = secrets.token_urlsafe(24)
ROOT = Path(__file__).resolve().parents[2]
CANDIDATES = [
    os.getenv("DRISHYA_SAGD_DATASET_PATH"),
    str(ROOT.parent / "IM009B-XLS-ENG (6).xlsx"),
    str(ROOT / "data" / "IM009B-XLS-ENG.xlsx"),
]
WORKBOOK = next((path for path in CANDIDATES if path and Path(path).is_file()), None)
SITE = "sagd-demo-01"


def _client(tmp_path: Path) -> TestClient:
    from backend.app.config import settings

    settings.DATABASE_URL = f"sqlite:///{tmp_path / 'sagd.db'}"
    settings.REDIS_URL = None
    settings.ENVIRONMENT = "SIMULATION"
    settings.ALLOW_EPHEMERAL_SECRET = True
    settings.SEED = True
    settings.DEMO_PASSWORD = PASSWORD
    from backend.app.main import app

    return TestClient(app)


def _login(client: TestClient, role: str) -> None:
    client.get("/api/v1/auth/csrf")
    client.headers["X-CSRF-Token"] = client.cookies["drishya_csrf"]
    response = client.post(
        "/api/v1/auth/login",
        json={"username": role, "password": PASSWORD},
    )
    assert response.status_code == 200
    client.headers["X-CSRF-Token"] = client.cookies["drishya_csrf"]


def _synthetic_workbook(path: Path) -> Path:
    """Create a small test-only workbook with duplicate historical observations."""

    def labeled_row(test: bool):
        row = {
            "SO": "EVAP-301",
            "ATD": 1.5,
            "CHB": 1,
            "M": 2,
            "Alarm Tag Type": "Others",
            "H": "0-6",
            "Week": "1st Week",
            "Flow": 0,
            "Level": 0,
            "Pressure": 0,
            "Temperature": 0,
            "Others": 1,
            "1st Week": 1,
            "2nd week": 0,
            "3rd week": 0,
            "4th week": 0,
        }
        row.update(
            {
                ("Hour " + band if test else "Hour:" + band): value
                for band, value in zip(
                    ("0-6", "7-12", "13-18", "19-24"),
                    (1, 0, 0, 0),
                )
            }
        )
        if test:
            row["D"] = row.pop("Week")
            row["2nd Week"] = row.pop("2nd week")
            row["3rd Week"] = row.pop("3rd week")
            row["4th Week"] = row.pop("4th week")
            row["S NO"] = 1
        return row

    duplicate = {
        "Date Timestamp": pd.Timestamp("2020-12-11 12:00:00"),
        "TagName": "EVAP-301",
        "Severity": 4,
        "Grouping of Alarms": "Evap 1",
        "Naming": "Level",
    }
    viz = pd.DataFrame(
        [dict(duplicate) for _ in range(3)]
        + [
            {
                **duplicate,
                "TagName": "@SUM(1,1)",
                "Naming": "Others",
            }
        ]
    )
    markov = pd.DataFrame([[None] * 7 for _ in range(30)])
    types = ["Others", "Level", "Flow", "Pressure", "Temperature"]
    markov.iloc[12, 2:7] = types
    for row_index, label in enumerate(types, start=13):
        markov.iloc[row_index, 1] = label
        markov.iloc[row_index, 2:7] = [1, 0, 0, 0, 0]
    for row_index, label in enumerate(types, start=25):
        markov.iloc[row_index, 1] = label
        markov.iloc[row_index, 2:7] = [1, 0, 0, 0, 0]
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        pd.DataFrame([labeled_row(False)]).to_excel(
            writer, sheet_name="Training Data 20000", index=False
        )
        pd.DataFrame([labeled_row(True)]).to_excel(
            writer, sheet_name="Test Data for LR and DT", index=False
        )
        viz.to_excel(writer, sheet_name="Data for Visualization", index=False)
        markov.to_excel(
            writer,
            sheet_name="Markov Matrix for next alarm ",
            header=False,
            index=False,
        )
    return path


def test_upload_rejects_a_file_that_is_not_a_workbook(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        _login(client, "admin")
        response = client.post(
            "/api/v1/datasets/imports?mode=dry_run",
            content=b"this is not a zip archive",
            headers={"Content-Type": "application/octet-stream"},
        )
        assert response.status_code == 422
        status = client.get("/api/v1/datasets/status").json()
        assert status["historical"]["records"] == 0


def test_upload_requires_an_administrator(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        _login(client, "engineer")
        response = client.post(
            "/api/v1/datasets/imports?mode=dry_run",
            content=b"PK\x05\x06" + b"\x00" * 18,
            headers={"Content-Type": "application/octet-stream"},
        )
        assert response.status_code == 403


def test_anonymous_status_is_rejected(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        assert client.get("/api/v1/datasets/status").status_code == 401
        assert client.get("/api/v1/historical/overview").status_code == 401
        assert client.get("/api/v1/historical/events").status_code == 401
        assert client.get("/api/v1/historical/events/export").status_code == 401


def test_empty_database_reports_zero_records(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        _login(client, "engineer")
        overview = client.get("/api/v1/historical/overview").json()
        assert overview["totals"]["records"] == 0
        timeline = client.get("/api/v1/historical/timeline?bucket=month").json()
        assert timeline["points"] == []
        markov = client.get("/api/v1/historical/markov").json()
        assert markov["available"] is False
        case = client.get("/api/v1/historical/case-study").json()
        assert case["available"] is False
        assert "No active" in case["reason"]
        floods = client.get("/api/v1/historical/floods").json()
        assert floods["time_in_flood_percent"] is None
        kpis = client.get("/api/v1/historical/kpis").json()["items"]
        next_alarm = next(
            item for item in kpis if item["id"] == "next-alarm-category-accuracy"
        )
        assert next_alarm["actual"] is None
        assert next_alarm["operational_prediction_enabled"] is False


@pytest.mark.skipif(WORKBOOK is None, reason="Authorized workbook is not available")
def test_import_and_historical_analytics(tmp_path: Path) -> None:
    from backend.core.database import get_conn

    with _client(tmp_path) as client:
        with get_conn() as db:
            first = import_workbook(db, WORKBOOK, SITE, "admin", version="v1")
        assert first["status"] == "IMPORTED"
        assert first["rejected_rows"] == 0
        assert first["imported_rows"] == first["stored_rows"]
        assert first["imported_rows"] > 80000
        assert first["duplicate_rows"] < first["imported_rows"]
        total = first["imported_rows"]

        with get_conn() as db:
            again = import_workbook(db, WORKBOOK, SITE, "admin", version="v1")
            status = dataset_status(db, SITE)
        assert again["status"] == "ALREADY_IMPORTED"
        assert status["historical"]["records"] == total

        _login(client, "engineer")
        overview = client.get("/api/v1/historical/overview").json()
        assert overview["totals"]["records"] == total
        assert overview["totals"]["unique_tags"] > 600
        assert sum(item["count"] for item in overview["severity"]) == total
        assert sum(item["count"] for item in overview["alarm_types"]) == total
        assert overview["range"]["first_at"] < overview["range"]["last_at"]

        months = client.get("/api/v1/historical/timeline?bucket=month").json()
        assert sum(point["count"] for point in months["points"]) == total
        shifts = client.get("/api/v1/historical/timeline?bucket=hour").json()
        assert sum(item["count"] for item in shifts["shift_totals"]) == total
        assert len(shifts["points"]) == 24

        tags = client.get("/api/v1/historical/tags?limit=5").json()
        assert len(tags["tags"]) == 5
        assert tags["tags"][0]["count"] >= tags["tags"][-1]["count"]

        filtered = client.get(
            "/api/v1/historical/overview?alarm_type=Level&severity=3"
        ).json()
        assert 0 < filtered["totals"]["records"] < total

        floods = client.get("/api/v1/historical/floods").json()
        assert floods["rule"]["threshold"] == 10
        assert floods["episode_count"] >= len(floods["episodes"]) > 0
        assert floods["time_in_flood_percent"] is None
        assert floods["status"] == "NOT_MEASURED_COVERAGE_UNKNOWN"

        chatter = client.get("/api/v1/historical/chattering").json()
        assert chatter["rule"]["min_repeats"] == 3
        assert chatter["confirmed_lifecycle_chattering"]["available"] is False
        assert chatter["case_proxy_count"] >= 0
        assert chatter["retrospective_chb"]["available"] is True
        assert (
            chatter["retrospective_chb"]["status"]
            == "RETROSPECTIVE_LABELS_NO_EVENT_TIMESTAMPS"
        )

        markov = client.get("/api/v1/historical/markov").json()
        assert markov["available"] is True
        types = markov["types"]
        assert types == ["Others", "Level", "Flow", "Pressure", "Temperature"]
        for current in types:
            row = markov["probabilities"][current]
            assert abs(sum(row.values()) - 1.0) < 1e-6
            assert markov["most_likely_next"][current] == max(row, key=row.get)
        chronological = markov["chronological_evaluation"]
        assert chronological["operational_predictions_enabled"] is False
        assert (
            chronological["holdout_transitions"]
            >= chronological["scored_holdout_transitions"]
        )
        if chronological["top1_accuracy"] is not None:
            assert 0 <= chronological["top1_accuracy"] <= 1
        if chronological["prediction_coverage"] is not None:
            assert 0 <= chronological["prediction_coverage"] <= 1
        assert chronological["release_eligible"] is (
            chronological["scored_holdout_transitions"] >= 100
            and chronological["top1_accuracy"] is not None
            and chronological["top1_accuracy"] >= 0.75
        )

        case = client.get("/api/v1/historical/case-study").json()
        assert case["available"] is True
        day = client.get(
            "/api/v1/historical/overview?start=2020-12-11%2000:00:00"
            "&end=2020-12-12%2000:00:00"
        ).json()["totals"]
        first_shift = client.get(
            "/api/v1/historical/overview?start=2020-12-11%2000:00:00"
            "&end=2020-12-12%2000:00:00&shift=Shift%201"
        ).json()["totals"]
        assert case["day_records"] == day["records"]
        assert case["day_unique_tag_names"] == day["unique_tags"]
        assert case["first_shift_records"] == first_shift["records"]
        assert (
            case["narrative_discrepancy"]["actual_workbook_tag_names"]
            == case["day_unique_tag_names"]
        )
        assert case["narrative_discrepancy"]["status"] in {
            "DIFFERS",
            "NUMERICALLY_EQUAL_NOT_RECONCILED",
        }
        quality = client.get("/api/v1/historical/data-quality").json()
        assert quality["available"] is True
        assert quality["revision"]["quality_report"]["audit"]["viz_rows"] == total

        other = client.get("/api/v1/historical/overview?site_id=other-site")
        assert other.status_code == 403


@pytest.mark.skipif(WORKBOOK is None, reason="Authorized workbook is not available")
def test_analytics_service_matches_sql_totals(tmp_path: Path) -> None:
    from backend.core.database import get_conn

    with _client(tmp_path):
        with get_conn() as db:
            import_workbook(db, WORKBOOK, SITE, "admin")
            filt = analytics.Filter(SITE)
            totals = analytics.overview(db, filt)["totals"]
            grouped = analytics.overview(db, analytics.Filter(SITE, severity=3))
            recent = analytics.timeline(db, filt, "month")["points"]
            first_tag = analytics.tags(db, filt, 1)["tags"][0]
        assert sum(point["count"] for point in recent) == totals["records"]
        assert grouped["totals"]["records"] < totals["records"]
        assert first_tag["count"] > 0


def test_synthetic_workbook_import_keeps_duplicate_source_rows(tmp_path: Path) -> None:
    from backend.core.database import get_conn

    workbook = _synthetic_workbook(tmp_path / "synthetic.xlsx")
    with _client(tmp_path) as client:
        with get_conn() as db:
            imported = import_workbook(db, workbook, SITE, "admin")
            observations = db.execute(
                """SELECT source_row_id, duplicate_fingerprint
                   FROM historical_alarm_observations
                   WHERE site_id=:p0 AND import_id=:p1
                   ORDER BY source_row_id""",
                (SITE, imported["import_id"]),
            ).fetchall()
            case = analytics.case_study(db, SITE)
            chatter = analytics.chattering(db, analytics.Filter(SITE))
            markov = analytics.markov(db, SITE)
        _login(client, "engineer")
        first_page = client.get("/api/v1/historical/events?limit=2").json()
        second_page = client.get("/api/v1/historical/events?limit=2&offset=2").json()
        export = client.get("/api/v1/historical/events/export")
        cross_site = client.get("/api/v1/historical/events?site_id=other-site")
        timezone_filter = client.get(
            "/api/v1/historical/overview?start=2020-12-11T00:00:00Z"
        )
        iso_start_filter = client.get(
            "/api/v1/historical/overview"
            "?start=2020-12-11T12:00:00&end=2020-12-11T12:00:01"
        )
        iso_end_filter = client.get(
            "/api/v1/historical/overview?end=2020-12-11T12:00:00"
        )
        reversed_filter = client.get(
            "/api/v1/historical/overview?start=2020-12-12&end=2020-12-11"
        )

    assert imported["status"] == "IMPORTED"
    assert imported["duplicate_rows"] == 2
    assert len(observations) == 4
    assert len({row["source_row_id"] for row in observations}) == 4
    assert len({row["duplicate_fingerprint"] for row in observations[:3]}) == 1
    assert case["day_records"] == 4
    assert case["day_unique_tag_names"] == 2
    assert case["first_shift_records"] == 4
    assert case["narrative_discrepancy"]["actual_workbook_tag_names"] == 2
    assert chatter["case_proxy_count"] == 1
    assert chatter["confirmed_lifecycle_chattering"]["available"] is False
    assert (
        markov["chronological_evaluation"]["status"]
        == "INSUFFICIENT_CHRONOLOGICAL_SUPPORT"
    )
    assert (
        markov["chronological_evaluation"]["operational_predictions_enabled"] is False
    )
    assert (
        markov["chronological_evaluation"]["ambiguous_timestamp_groups_excluded"] == 1
    )
    assert first_page["total"] == 4
    assert len(first_page["items"]) == 2
    assert len(second_page["items"]) == 2
    assert (
        first_page["items"][0]["source_row_id"]
        < first_page["items"][1]["source_row_id"]
    )
    assert "'@SUM(1,1)" in export.text
    assert cross_site.status_code == 403
    assert timezone_filter.status_code == 422
    assert iso_start_filter.json()["totals"]["records"] == 4
    assert iso_end_filter.json()["totals"]["records"] == 0
    assert reversed_filter.status_code == 422


def test_upload_creates_a_leased_import_job(tmp_path: Path, monkeypatch) -> None:
    from backend.core.database import get_conn
    from backend.services.dataset_jobs import process_next
    from backend.services import sagd_import

    workbook = _synthetic_workbook(tmp_path / "queued.xlsx")
    with _client(tmp_path) as client:
        _login(client, "admin")
        queued = client.post(
            "/api/v1/datasets/imports?mode=apply&version=queued-v1",
            content=workbook.read_bytes(),
            headers={"Content-Type": "application/octet-stream"},
        )
        assert queued.status_code == 202
        job_id = queued.json()["job_id"]
        assert queued.json()["status"] == "PENDING"
        observed = []
        original_load = sagd_import.load_bundle

        def observing_load(path, callback):
            def observe(percent):
                callback(percent)
                status = client.get(f"/api/v1/datasets/imports/{job_id}")
                assert status.status_code == 200
                observed.append(status.json()["progress"])

            return original_load(path, observe)
        
        monkeypatch.setattr(sagd_import, "load_bundle", observing_load)

        assert process_next(SITE, "test-worker") is True
        assert observed == [8, 10, 12, 14]
        status = client.get(f"/api/v1/datasets/imports/{job_id}")
        assert status.status_code == 200
        assert status.json()["status"] == "COMPLETED"
        assert status.json()["result"]["status"] == "IMPORTED"
        with get_conn() as db:
            active = db.execute(
                "SELECT active_import_id FROM dataset_active WHERE site_id=:p0",
                (SITE,),
            ).fetchone()
        assert active is not None

def test_parse_does_not_lock_sqlite_and_rechecks_revision(tmp_path, monkeypatch):
    import sqlite3
    from sqlalchemy import create_engine
    from sqlalchemy.engine import URL
    from backend.core.database import Database
    from backend.services import sagd_import

    db_path = tmp_path / "parse-lock.db"
    workbook = tmp_path / "stub.xlsx"
    workbook.write_bytes(b"stub")
    engine = create_engine(URL.create("sqlite", database=str(db_path)))
    with engine.begin() as conn:
        conn.exec_driver_sql("CREATE TABLE dataset_active (site_id TEXT PRIMARY KEY, active_import_id TEXT)")
        conn.exec_driver_sql(
            "CREATE TABLE dataset_revisions (site_id TEXT, file_sha256 TEXT, status TEXT, import_id TEXT, imported_rows INTEGER, coverage_start TEXT, coverage_end TEXT)"
        )
        conn.exec_driver_sql("INSERT INTO dataset_active VALUES ('site', 'old')")

    def parse(_path):
        with sqlite3.connect(db_path, timeout=0.1) as other:
            other.execute("UPDATE dataset_active SET active_import_id='new' WHERE site_id='site'")
        return None

    monkeypatch.setattr(sagd_import, "load_bundle", parse)
    with engine.begin() as conn:
        with pytest.raises(ValueError, match="Active dataset revision changed"):
            sagd_import.import_workbook(Database(conn), workbook, "site", "admin", expected_active_revision="old", check_active_revision=True)
    engine.dispose()

def test_parse_progress_is_fenced_by_claim(tmp_path: Path, monkeypatch) -> None:
    from backend.core.database import get_conn
    from backend.services.dataset_jobs import process_next
    from backend.services import sagd_import

    workbook = _synthetic_workbook(tmp_path / "lease-lost.xlsx")
    with _client(tmp_path) as client:
        _login(client, "admin")
        queued = client.post(
            "/api/v1/datasets/imports?mode=apply&version=lost-v1",
            content=workbook.read_bytes(),
            headers={"Content-Type": "application/octet-stream"},
        )
        assert queued.status_code == 202
        job_id = queued.json()["job_id"]

        def lose_claim(_path, callback):
            with get_conn(site_id=SITE) as db:
                db.execute(
                    "UPDATE dataset_import_jobs SET claim=:p0 WHERE site_id=:p1 AND job_id=:p2",
                    ("new-owner", SITE, job_id),
                )
            callback(8)
            pytest.fail("An old worker must stop after losing its claim")

        monkeypatch.setattr(sagd_import, "load_bundle", lose_claim)
        assert process_next(SITE, "old-worker") is True
        with get_conn(site_id=SITE) as db:
            job = db.execute(
                "SELECT status, claim, progress FROM dataset_import_jobs WHERE site_id=:p0 AND job_id=:p1",
                (SITE, job_id),
            ).fetchone()
            active = db.execute("SELECT active_import_id FROM dataset_active WHERE site_id=:p0", (SITE,)).fetchone()
        assert job["status"] == "RUNNING"
        assert job["claim"] == "new-owner"
        assert job["progress"] == 5
        assert active is None


def test_repeat_upload_skips_parsing_via_digest_check(tmp_path: Path, monkeypatch) -> None:
    from backend.core.database import get_conn
    from backend.services import sagd_import

    workbook = _synthetic_workbook(tmp_path / "repeat.xlsx")
    with _client(tmp_path):
        with get_conn(site_id=SITE) as db:
            first = import_workbook(db, workbook, SITE, "admin", version="rep-v1")
            assert first["status"] == "IMPORTED"

        def fail_if_parsed(*_args, **_kwargs):
            pytest.fail("Repeat upload with matching SHA-256 must not re-parse workbook")

        monkeypatch.setattr(sagd_import, "load_bundle", fail_if_parsed)
        with get_conn(site_id=SITE) as db:
            second = import_workbook(
                db,
                workbook,
                SITE,
                "admin",
                version="rep-v2",
                expected_active_revision=first["import_id"],
                check_active_revision=True,
            )
            assert second["status"] == "ALREADY_IMPORTED"
            assert second["import_id"] == first["import_id"]


def test_queued_import_records_real_filename_and_sheet_mapping(tmp_path: Path) -> None:
    import json

    from backend.core.database import get_conn
    from backend.services.dataset_jobs import process_next

    workbook = _synthetic_workbook(tmp_path / "queued.xlsx")
    with _client(tmp_path) as client:
        _login(client, "admin")
        queued = client.post(
            "/api/v1/datasets/imports?mode=apply&version=prov-v1"
            "&filename=Plant%20A%20..%2F..%2Fdata.xlsx",
            content=workbook.read_bytes(),
            headers={"Content-Type": "application/octet-stream"},
        )
        assert queued.status_code == 202
        assert process_next(SITE, "test-worker") is True
        with get_conn() as db:
            row = db.execute(
                "SELECT source_filename, source_metadata FROM dataset_revisions "
                "WHERE site_id=:p0 AND dataset_version=:p1",
                (SITE, "prov-v1"),
            ).fetchone()
    assert row["source_filename"] == "data.xlsx"
    meta = json.loads(row["source_metadata"])
    assert meta["sheet_names"]
    assert meta["sheet_mapping"]["Data for Visualization"]


def test_queued_import_without_filename_is_explicitly_unavailable(tmp_path: Path) -> None:
    from backend.core.database import get_conn
    from backend.services.dataset_jobs import process_next
    from backend.services.filenames import UNAVAILABLE

    workbook = _synthetic_workbook(tmp_path / "queued.xlsx")
    with _client(tmp_path) as client:
        _login(client, "admin")
        client.post(
            "/api/v1/datasets/imports?mode=apply&version=noname-v1",
            content=workbook.read_bytes(),
            headers={"Content-Type": "application/octet-stream"},
        )
        assert process_next(SITE, "test-worker") is True
        with get_conn() as db:
            row = db.execute(
                "SELECT source_filename FROM dataset_revisions WHERE dataset_version=:p0",
                ("noname-v1",),
            ).fetchone()
    assert row["source_filename"] == UNAVAILABLE


def test_variant_sheet_names_are_recorded_but_canonical_source_sheet_is_kept(
    tmp_path: Path,
) -> None:
    from openpyxl import load_workbook

    from backend.core.database import get_conn
    from backend.services.dataset_jobs import process_next

    path = _synthetic_workbook(tmp_path / "variant.xlsx")
    wb = load_workbook(path)
    # openpyxl appends "1" when renaming a sheet to the same case-insensitive name directly.
    targets = [ws.title.upper() for ws in wb.worksheets]
    for i, ws in enumerate(wb.worksheets):
        ws.title = f"__tmp_sheet_{i}"
    for ws, target in zip(wb.worksheets, targets):
        ws.title = target
    wb.save(path)
    with _client(tmp_path) as client:
        _login(client, "admin")
        client.post(
            "/api/v1/datasets/imports?mode=apply&version=variant-v1&filename=variant.xlsx",
            content=path.read_bytes(),
            headers={"Content-Type": "application/octet-stream"},
        )
        assert process_next(SITE, "test-worker") is True
        with get_conn() as db:
            sheets = {
                r["source_sheet"]
                for r in db.execute(
                    "SELECT DISTINCT source_sheet FROM historical_alarm_observations "
                    "WHERE site_id=:p0",
                    (SITE,),
                ).fetchall()
            }
    assert sheets == {"Data for Visualization"}
