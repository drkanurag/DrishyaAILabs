import os

import pytest
from sqlalchemy import create_engine, text

from backend.services.historical_analytics import _bucket

URL = os.getenv("DRISHYA_TEST_POSTGRES_URL")
pytestmark = pytest.mark.skipif(not URL, reason="needs DRISHYA_TEST_POSTGRES_URL")


@pytest.mark.parametrize(
    "day,label",
    [
        ("2020-12-31", "2020-W53"),
        ("2021-01-03", "2020-W53"),
        ("2024-12-30", "2025-W01"),
        ("2026-12-31", "2026-W53"),
        ("2027-01-03", "2026-W53"),
    ],
)
def test_postgres_iso_week_label(day: str, label: str) -> None:
    assert URL is not None
    expr = _bucket("CAST(:d AS timestamp)", "week", True)
    engine = create_engine(URL)
    try:
        with engine.connect() as conn:
            assert conn.execute(text(f"SELECT {expr}"), {"d": day}).scalar() == label
    finally:
        engine.dispose()
