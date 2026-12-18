"""Repeatable full-SAGD HTTP benchmark using an isolated temporary database.

Measures clean startup separately from workbook import, verifies HTTP status
and response shape before timing, and reports first-request, warm median, and
warm p95 latencies without printing secrets or raw workbook rows.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import secrets
import sqlite3
import subprocess
import sys
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter


def _git_sha() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    except Exception:
        return "unknown"


def _p95(sorted_samples: list[float]) -> float:
    if not sorted_samples:
        return 0.0
    idx = min(len(sorted_samples) - 1, int(0.95 * len(sorted_samples)))
    return sorted_samples[idx]


def run(workbook_path: Path, warmups: int, samples: int) -> dict:
    if not workbook_path.is_file():
        raise FileNotFoundError("Authorized workbook path not found.")

    digest = hashlib.sha256(workbook_path.read_bytes()).hexdigest()[:12]

    with TemporaryDirectory(prefix="drishya-sagd-bench-") as tmp:
        db_path = Path(tmp) / "bench.db"
        os.environ.update(
            DRISHYA_ENV="SIMULATION",
            DRISHYA_SEED_DEMO="1",
            DRISHYA_DEMO_PASSWORD=secrets.token_urlsafe(24),
            AUTH_SECRET=secrets.token_urlsafe(32),
            DATABASE_URL=f"sqlite:///{db_path}",
            REDIS_URL="",
        )
        from fastapi.testclient import TestClient

        from backend.app.config import settings
        from backend.app.main import app
        from backend.core.database import database_engine, get_conn
        from backend.services.sagd_import import import_workbook

        t_startup = perf_counter()
        client_cm = TestClient(app)
        c = client_cm.__enter__()
        try:
            c.get("/api/v1/auth/csrf").raise_for_status()
            login = c.post(
                "/api/v1/auth/login",
                json={"username": "admin", "password": settings.DEMO_PASSWORD},
                headers={"X-CSRF-Token": c.cookies["drishya_csrf"]},
            )
            login.raise_for_status()
            site_id = login.json()["user"]["site_id"]
            startup_ms = (perf_counter() - t_startup) * 1000

            t_import = perf_counter()
            with get_conn(site_id=site_id) as db:
                summary = import_workbook(
                    db,
                    workbook_path,
                    site_id,
                    "admin",
                    version="bench-v1",
                    replace=True,
                    dry_run=False,
                )
            import_s = perf_counter() - t_import
            rev_id = summary["import_id"]

            endpoints = [
                (
                    "operational_overview",
                    f"/api/v1/metrics/overview?site_id={site_id}&hours=24",
                    ("kpis", "priority_distribution"),
                ),
                (
                    "datasets_status",
                    f"/api/v1/datasets/status?site_id={site_id}",
                    ("historical", "operational"),
                ),
                (
                    "historical_overview",
                    f"/api/v1/historical/overview?site_id={site_id}&revision_id={rev_id}",
                    ("totals", "range"),
                ),
                (
                    "historical_floods",
                    f"/api/v1/historical/floods?site_id={site_id}&revision_id={rev_id}",
                    ("episodes", "episode_count"),
                ),
                (
                    "historical_events_p1",
                    f"/api/v1/historical/events?site_id={site_id}&revision_id={rev_id}&limit=50&offset=0&sort_by=occurred_at&order=asc",
                    ("items", "total"),
                ),
            ]

            timings: dict[str, dict] = {}
            failures: dict[str, str] = {}

            for name, url, required_keys in endpoints:
                t0 = perf_counter()
                r0 = c.get(url)
                first_ms = (perf_counter() - t0) * 1000
                if r0.status_code != 200:
                    failures[name] = f"HTTP {r0.status_code}"
                    continue
                body = r0.json()
                missing = [k for k in required_keys if k not in body]
                if missing:
                    failures[name] = f"Missing keys: {missing}"
                    continue

                for _ in range(warmups):
                    rw = c.get(url)
                    if rw.status_code != 200:
                        failures[name] = f"Warmup HTTP {rw.status_code}"
                        break
                if name in failures:
                    continue

                measured: list[float] = []
                for _ in range(samples):
                    ts = perf_counter()
                    rs = c.get(url)
                    elapsed_ms = (perf_counter() - ts) * 1000
                    if rs.status_code != 200:
                        failures[name] = f"Sample HTTP {rs.status_code}"
                        break
                    measured.append(elapsed_ms)
                if name in failures:
                    continue
                measured.sort()
                timings[name] = {
                    "first_ms": round(first_ms, 2),
                    "warm_median_ms": round(median(measured), 2),
                    "warm_p95_ms": round(_p95(measured), 2),
                    "warmups": warmups,
                    "samples": samples,
                }

            status_body = c.get(f"/api/v1/datasets/status?site_id={site_id}").json()
            result = {
                "commit": _git_sha(),
                "hardware": {
                    "platform": platform.platform(),
                    "processor": platform.processor(),
                    "cpu_count": os.cpu_count(),
                    "python": platform.python_version(),
                },
                "database": {
                    "dialect": "sqlite",
                    "sqlite_version": sqlite3.sqlite_version,
                },
                "dataset": {
                    "workbook_sha256_prefix": digest,
                    "records": status_body["historical"]["records"],
                    "unique_tags": status_body["historical"]["unique_tags"],
                    "active_revision_id_matches": status_body["historical"][
                        "active_revision_id"
                    ]
                    == rev_id,
                    "filters": "none (full active revision)",
                },
                "startup_ms": round(startup_ms, 2),
                "import_seconds": round(import_s, 2),
                "initial_browser_historical_requests": [
                    "GET /api/v1/datasets/status",
                    "GET /api/v1/historical/overview",
                    "GET /api/v1/historical/timeline?bucket=month",
                    "GET /api/v1/historical/timeline?bucket=hour",
                    "GET /api/v1/historical/tags?limit=10",
                    "GET /api/v1/historical/events?limit=50&offset=0",
                ],
                "lazy_on_demand_historical_requests": [
                    "GET /api/v1/historical/floods",
                    "GET /api/v1/historical/chattering",
                    "GET /api/v1/historical/markov",
                ],
                "timings": timings,
                "failures": failures,
            }
            return result
        finally:
            client_cm.__exit__(None, None, None)
            database_engine(settings.DATABASE_URL).dispose()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--workbook",
        default=os.environ.get("DRISHYA_SAGD_DATASET_PATH", ""),
        help="Path to the authorized local SAGD XLSX workbook.",
    )
    parser.add_argument("--warmups", type=int, default=2)
    parser.add_argument("--samples", type=int, default=7)
    args = parser.parse_args()
    if not args.workbook:
        print("Set --workbook or DRISHYA_SAGD_DATASET_PATH.", file=sys.stderr)
        return 2
    output = run(Path(args.workbook), args.warmups, args.samples)
    print(json.dumps(output, indent=2))
    return 1 if output["failures"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
