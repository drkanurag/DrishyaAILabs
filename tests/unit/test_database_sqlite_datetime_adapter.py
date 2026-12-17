from datetime import datetime, timezone
import warnings

from sqlalchemy import create_engine

from backend.core.database import Database


def test_sqlite_datetime_parameters_use_explicit_isoformat_without_adapter_warning():
    engine = create_engine("sqlite://")
    value = datetime(2026, 12, 15, 12, 30, tzinfo=timezone.utc)
    try:
        with engine.begin() as connection:
            db = Database(connection)
            db.execute("CREATE TABLE timestamps (value TEXT NOT NULL)")
            with warnings.catch_warnings(record=True) as captured:
                warnings.simplefilter("always", DeprecationWarning)
                db.execute("INSERT INTO timestamps(value) VALUES (:p0)", (value,))
            assert not any(
                "default datetime adapter is deprecated" in str(item.message)
                for item in captured
            )
            stored = db.execute("SELECT value FROM timestamps").fetchone()["value"]
            assert stored == value.isoformat(sep=" ")
    finally:
        engine.dispose()
