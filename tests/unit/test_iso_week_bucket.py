"""Regression test for Finding 09: SQLite ISO 8601 week-year parity including week 53."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from backend.services.historical_analytics import _bucket


@pytest.mark.parametrize(
    "d",
    [
        "2020-12-31",  # ISO 2020-W53
        "2021-01-01",  # ISO 2020-W53
        "2021-01-03",  # ISO 2020-W53
        "2021-01-04",  # ISO 2021-W01
        "2024-12-29",  # ISO 2024-W52
        "2024-12-30",  # ISO 2025-W01
        "2025-01-01",  # ISO 2025-W01
        "2025-01-05",  # ISO 2025-W01
        "2025-01-06",  # ISO 2025-W02
    ],
)
def test_sqlite_week_bucket_matches_iso_calendar(d: str) -> None:
    expr = _bucket("ts", "week", pg=False)
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE t (ts TEXT)")
    conn.execute("INSERT INTO t VALUES (?)", (f"{d} 12:00:00",))
    got = conn.execute(f"SELECT {expr} FROM t").fetchone()[0]
    iso = date.fromisoformat(d).isocalendar()
    expected = f"{iso.year}-W{iso.week:02d}"
    assert got == expected, f"For {d}: expected {expected}, got {got}"
