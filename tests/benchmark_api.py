"""Small, repeatable in-process smoke benchmark. Never uses a configured deployment."""

import json
import os
import secrets
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter


def run():
    with TemporaryDirectory() as tmp:
        os.environ.update(
            DRISHYA_ENV="SIMULATION",
            DRISHYA_SEED_DEMO="1",
            DRISHYA_DEMO_PASSWORD=secrets.token_urlsafe(24),
            DATABASE_URL="sqlite:///" + str(Path(tmp) / "bench.db"),
            REDIS_URL="",
        )
        from fastapi.testclient import TestClient

        from backend.app.config import settings
        from backend.app.main import app
        from backend.core.database import database_engine

        results = {}
        with TestClient(app) as c:
            c.get("/api/v1/auth/csrf")
            c.post(
                "/api/v1/auth/login",
                json={"username": "admin", "password": settings.DEMO_PASSWORD},
                headers={"X-CSRF-Token": c.cookies["drishya_csrf"]},
            ).raise_for_status()
            results["rows"] = c.get("/api/v1/events").json()["total"]
            for path in ["metrics/overview?hours=24", "events?limit=50"]:
                times = []
                for _ in range(55):
                    start = perf_counter()
                    c.get("/api/v1/" + path).raise_for_status()
                    times.append((perf_counter() - start) * 1000)
                times = sorted(times[5:])
                results[path] = {
                    "median_ms": round(median(times), 2),
                    "p95_ms": round(times[47], 2),
                }
        database_engine(settings.DATABASE_URL).dispose()
        print(json.dumps(results))


if __name__ == "__main__":
    run()
