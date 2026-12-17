"""Time dashboard endpoints with the authorized workbook in disposable SQLite.

Run from the repo root: PYTHONPATH=. python tests/benchmark_sagd_dashboard.py /path/to/workbook.xlsx
The script emits aggregate counts and timings only. It never touches a deployed database.
"""

import json
import os
import secrets
import sys
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter


def run(workbook: Path) -> None:
    with TemporaryDirectory() as tmp:
        os.environ.update(
            DRISHYA_ENV="SIMULATION",
            DRISHYA_SEED_DEMO="1",
            DRISHYA_DEMO_PASSWORD=secrets.token_urlsafe(24),
            DATABASE_URL=f"sqlite:///{tmp}/benchmark.db",
            REDIS_URL="",
            DRISHYA_EXTERNAL_WORKER="1",
        )
        from fastapi.testclient import TestClient
        from backend.app.config import settings
        from backend.app.main import app
        from backend.core.database import get_conn
        from backend.services.historical_analytics import Filter
        from backend.services.sagd_import import import_workbook

        startup = perf_counter()
        with TestClient(app) as client:
            app_startup_ms = (perf_counter() - startup) * 1000
            with get_conn(site_id="sagd-demo-01") as db:
                import_workbook(db, workbook, "sagd-demo-01", "admin")
                flood_filter = Filter("sagd-demo-01")
                active = db.execute(
                    "SELECT active_import_id FROM sagd_active_revisions WHERE site_id=:p0",
                    ("sagd-demo-01",),
                ).fetchone()
                if active and active["active_import_id"]:
                    flood_filter.pin_revision(active["active_import_id"])
                plan = db.execute(
                    "EXPLAIN QUERY PLAN SELECT occurred_at, import_id, row_hash "
                    "FROM sagd_historical_alarm_records WHERE "
                    + flood_filter.where
                    + " ORDER BY occurred_at",
                    tuple(flood_filter.params),
                ).fetchall()
                flood_indexes = db.execute(
                    "SELECT name, sql FROM sqlite_master WHERE type='index' "
                    "AND tbl_name='sagd_historical_alarm_records' ORDER BY name"
                ).fetchall()
            client.get("/api/v1/auth/csrf").raise_for_status()
            client.post(
                "/api/v1/auth/login",
                headers={"X-CSRF-Token": client.cookies["drishya_csrf"]},
                json={"username": "admin", "password": settings.DEMO_PASSWORD},
            ).raise_for_status()
            path = "/api/v1/historical/floods"
            now = perf_counter()
            cold_flood_result = client.get(path).raise_for_status().json()
            cold_flood = (perf_counter() - now) * 1000
            result = client.get("/api/v1/historical/overview").raise_for_status().json()
            counts = result["totals"]
            assert (counts["records"], counts["unique_tags"]) == (85_397, 701)
            results = {
                "historical_records": counts["records"],
                "tags": counts["unique_tags"],
                "first_flood_response_ms": round(cold_flood, 2),
                "flood_duplicate_sensitivity": cold_flood_result[
                    "duplicate_sensitivity"
                ],
                "app_startup_ms_excluding_workbook_import": round(app_startup_ms, 2),
                "flood_query_plan": [dict(row) for row in plan],
                "flood_indexes": [dict(row) for row in flood_indexes],
            }
            for path in [
                "/api/v1/historical/overview",
                "/api/v1/historical/floods",
                "/api/v1/metrics/overview?hours=24",
            ]:
                started = perf_counter()
                client.get(path).raise_for_status()
                first_ms = (perf_counter() - started) * 1000
                times = []
                for _ in range(25):
                    now = perf_counter()
                    client.get(path).raise_for_status()
                    times.append((perf_counter() - now) * 1000)
                times = sorted(times[5:])
                results[path] = {
                    "first_response_ms": round(first_ms, 2),
                    "median_ms": round(median(times), 2),
                    "p95_ms": round(times[18], 2),
                }
            print(json.dumps(results))


if __name__ == "__main__":
    run(Path(sys.argv[1]).resolve(strict=True))
