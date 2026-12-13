"""Rehearse the supplied PostgreSQL v1 upgrade in an isolated CI database."""

import os

from sqlalchemy.engine import make_url

if os.environ.get("DRISHYA_ENV") != "SIMULATION":
    raise RuntimeError("Use a disposable Compose simulation")

url = make_url(os.environ["DATABASE_URL"])
if url.host != "postgres" or url.database != "drishya":
    raise RuntimeError("Unexpected Compose configuration")
os.environ["DATABASE_URL"] = url.set(database="upgrade_test").render_as_string(
    hide_password=False
)
os.environ["DRISHYA_SEED_DEMO"] = "0"

from backend.core.database import get_conn, init_database

with get_conn() as db:
    db.execute("""INSERT INTO users(user_id,username,full_name,role_name,password_hash)
        VALUES(gen_random_uuid(),'migration-check','Migration Check','operator','disabled')""")
    db.execute("""INSERT INTO alarm_events(event_id,source_event_id,site_id,tag_name,alarm_type,state,occurred_at)
        VALUES(gen_random_uuid(),'legacy-1','sagd-demo-01','sample','Pressure','ACTIVE',TIMESTAMPTZ '2023-01-01 05:30:00+05:30')""")
init_database()
init_database()
with get_conn() as db:
    assert db.execute("SELECT count(*) AS n FROM assets").fetchone()["n"] == 5
    assert db.execute("SELECT count(*) AS n FROM memberships").fetchone()["n"] == 1
    assert db.execute("SELECT count(*) AS n FROM event_stream").fetchone()["n"] == 1
    assert (
        db.execute(
            "SELECT count(*) AS n FROM drishya_legacy_v1.alarm_events"
        ).fetchone()["n"]
        == 1
    )
    row = db.execute("SELECT occurred_at FROM alarm_events").fetchone()
    assert row["occurred_at"].startswith("2023-01-01T00:00:00")
print("Upgrade preserved original and normalized sample data on repeated startup")
