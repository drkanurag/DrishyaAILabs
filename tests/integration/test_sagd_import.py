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
        assert case["first_shift_alarms"] == 368
        assert case["day_alarms"] == 772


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
        assert 0 <= floods["time_in_flood_percent"] <= 100

        chatter = client.get("/api/v1/historical/chattering").json()
        assert chatter["rule"]["min_repeats"] == 3
        assert chatter["case_rule"]["window_seconds"] == 60
        assert chatter["case_rule"]["min_occurrences"] == 3
        assert all(row["case_peak_per_minute"] >= 3 for row in chatter["case_tags"])
        assert all(item["occurrences"] >= 3 for item in chatter["tags"])
        assert all(
            row["operational_episodes"] == row["repeated_minutes"]
            and row["operational_peak_in_window"] == row["peak_per_minute"]
            for row in chatter["tags"]
        )

        markov = client.get("/api/v1/historical/markov").json()
        assert markov["available"] is True
        types = markov["types"]
        assert types == ["Others", "Level", "Flow", "Pressure", "Temperature"]
        for current in types:
            row = markov["probabilities"][current]
            assert abs(sum(row.values()) - 1.0) < 1e-6
            assert markov["most_likely_next"][current] == max(row, key=row.get)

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


def test_denied_uploads_do_not_create_temporary_files(tmp_path, monkeypatch):
    import tempfile

    def forbidden(*args, **kwargs):
        pytest.fail("Unauthorized request reached workbook spooling")

    with _client(tmp_path) as client:
        monkeypatch.setattr(tempfile, "NamedTemporaryFile", forbidden)
        assert (
            client.post(
                "/api/v1/datasets/imports",
                content=b"workbook",
                headers={"Content-Type": "application/octet-stream"},
            ).status_code
            == 401
        )
        _login(client, "engineer")
        assert (
            client.post(
                "/api/v1/datasets/imports",
                content=b"workbook",
                headers={"Content-Type": "application/octet-stream"},
            ).status_code
            == 403
        )


def test_invalid_query_always_removes_spooled_file(tmp_path, monkeypatch):
    import tempfile

    created = []
    original = tempfile.NamedTemporaryFile

    def track(*args, **kwargs):
        handle = original(*args, **kwargs)
        created.append(Path(handle.name))
        return handle

    with _client(tmp_path) as client:
        _login(client, "admin")
        monkeypatch.setattr(tempfile, "NamedTemporaryFile", track)
        assert (
            client.post(
                "/api/v1/datasets/imports?mode=invalid",
                content=b"workbook",
                headers={"Content-Type": "application/octet-stream"},
            ).status_code
            == 422
        )
        assert all(not path.exists() for path in created)


def test_replacement_and_rollback_preserve_original_rows(tmp_path, monkeypatch):
    from types import SimpleNamespace

    import pandas as pd

    from backend.core.database import get_conn
    from backend.services import sagd_import

    first_file = tmp_path / "first.xlsx"
    second_file = tmp_path / "second.xlsx"
    first_file.write_bytes(b"synthetic first revision")
    second_file.write_bytes(b"synthetic second revision")
    at = pd.Timestamp("2024-01-01")
    monkeypatch.setattr(
        sagd_import,
        "load_bundle",
        lambda path: SimpleNamespace(
            viz_df=pd.DataFrame({"Date Timestamp": [at], "tag": [path.stem]})
        ),
    )
    monkeypatch.setattr(
        sagd_import,
        "workbook_summary",
        lambda _bundle: {"sheets": {"historical_rows": 1}},
    )
    monkeypatch.setattr(
        sagd_import,
        "_valid_rows",
        lambda df: (
            [
                (
                    at.to_pydatetime(),
                    df["tag"][0],
                    1,
                    "Group",
                    "Level",
                    False,
                    False,
                    1,
                    "hash",
                )
            ],
            0,
            0,
        ),
    )
    monkeypatch.setattr(sagd_import, "_save_markov", lambda *_: None)

    with _client(tmp_path) as client:
        _login(client, "admin")
        with get_conn() as db:
            first = import_workbook(db, first_file, SITE, "admin")
        with get_conn() as db:
            second = import_workbook(db, second_file, SITE, "admin", replace=True)
            rows = db.execute(
                "SELECT COUNT(*) n FROM sagd_historical_alarm_records"
            ).fetchone()
            assert rows["n"] == 2
        assert (
            client.get("/api/v1/datasets/status").json()["active_import_id"]
            == second["import_id"]
        )
        assert (
            client.get("/api/v1/historical/overview").json()["totals"]["records"] == 1
        )
        assert (
            client.post(
                f"/api/v1/datasets/revisions/{first['import_id']}/activate", json={}
            ).status_code
            == 200
        )
        assert (
            client.get("/api/v1/datasets/status").json()["active_import_id"]
            == first["import_id"]
        )


def test_import_jobs_survive_restart_and_retain_failure_history(tmp_path, monkeypatch):
    import zipfile

    from backend.services import dataset_jobs

    workbook = tmp_path / "synthetic.xlsx"
    with zipfile.ZipFile(workbook, "w") as archive:
        archive.writestr("xl/workbook.xml", "<workbook/>")
        archive.writestr("xl/sharedStrings.xml", "<sst/>")

    def reject(*args, **kwargs):
        raise ValueError("invalid workbook")

    monkeypatch.setattr(dataset_jobs, "import_workbook", reject)
    with _client(tmp_path) as client:
        _login(client, "admin")
        response = client.post(
            "/api/v1/datasets/imports",
            content=workbook.read_bytes(),
            headers={"Content-Type": "application/octet-stream"},
        )
        assert response.status_code == 202
        job_id = response.json()["job_id"]
    with _client(tmp_path) as client:
        _login(client, "admin")
        dataset_jobs.sweep()
        job = client.get(f"/api/v1/datasets/imports/jobs/{job_id}").json()
        assert job["status"] == "FAILED"
        assert job["attempts"] == 1
        assert job["error_history"][0]["code"] == "WORKBOOK_REJECTED"
        _login(client, "engineer")
        assert client.get(f"/api/v1/datasets/imports/jobs/{job_id}").status_code == 403


def test_revision_migration_backfills_active_pointer_without_deleting_rows(tmp_path):
    from alembic import command
    from alembic.config import Config
    from sqlalchemy.exc import IntegrityError
    from backend.core.database import Database, database_engine

    engine = database_engine(f"sqlite:///{tmp_path / 'upgrade.db'}")
    cfg = Config()
    cfg.set_main_option("script_location", str(ROOT / "alembic"))
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "0010_industrial_governance")
        db = Database(conn)
        db.execute(
            "INSERT INTO sites(site_id,name,region,timezone,environment,created_at) "
            "VALUES('s','Synthetic','Region','UTC','SIMULATION','2026-01-01')"
        )
        db.execute(
            """INSERT INTO sagd_imports
               (import_id,site_id,dataset_name,dataset_version,file_sha256,status,
                imported_by,created_at,completed_at)
               VALUES('r','s','Test','v1','digest','COMPLETED','tester','2026-01-01','2026-01-01')"""
        )
        db.execute(
            """INSERT INTO sagd_historical_alarm_records
               (record_id,site_id,import_id,source_row_id,occurred_at,tag_name,
                severity,alarm_group,alarm_type,plant_area,source_order,row_hash)
               VALUES('row','s','r',1,'2026-01-01','A',1,'Group','Level','Area',1,'abc')"""
        )
        command.upgrade(cfg, "rev_sagd_revisions")
        assert dataset_status(db, "s")["active_import_id"] == "r"
        assert dataset_status(db, "s")["historical"]["records"] == 1
        for statement in (
            "UPDATE sagd_imports SET imported_rows=2 WHERE import_id='r'",
            "DELETE FROM sagd_historical_alarm_records WHERE import_id='r'",
        ):
            with pytest.raises(
                IntegrityError, match="Sealed dataset revisions are immutable"
            ):
                db.execute(statement)
    engine.dispose()


def test_flood_estimate_without_observation_period_is_unavailable(
    tmp_path: Path,
) -> None:
    with _client(tmp_path) as client:
        _login(client, "engineer")
        response = client.get("/api/v1/historical/floods")
        response.raise_for_status()
        data = response.json()
        assert data["observation_seconds"] == 0
        assert data["time_in_flood_percent"] is None
        assert (
            data["duplicate_sensitivity"]["time_in_flood_percent_without_exact_repeats"]
            is None
        )
        assert "timestamp envelope" in data["observation_basis"]
