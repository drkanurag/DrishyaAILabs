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
        assert all(item["occurrences"] >= 3 for item in chatter["tags"])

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
