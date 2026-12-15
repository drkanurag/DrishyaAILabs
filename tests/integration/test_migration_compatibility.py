from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]


def _upgrade(connection, revision):
    config = Config()
    config.set_main_option("script_location", str(REPOSITORY_ROOT / "alembic"))
    config.attributes["connection"] = connection
    command.upgrade(config, revision)


def _preserve_site_through_upgrade(database_path, starting_revision):
    engine = create_engine(f"sqlite:///{database_path.as_posix()}")
    try:
        with engine.begin() as connection:
            _upgrade(connection, starting_revision)
            columns = {
                column["name"] for column in inspect(connection).get_columns("sites")
            }
            values = {
                "site_id": "migration-fixture",
                "name": "Preserved Site",
                "timezone": "UTC",
                "environment": "SIMULATION",
                "created_at": "2026-01-01T00:00:00+00:00",
                "flood_entry_threshold": 10,
                "flood_exit_threshold": 5,
                "chattering_min_repeats_30m": 3,
                "config": "{}",
            }
            insert_columns = [name for name in values if name in columns]
            parameters = {name: values[name] for name in insert_columns}
            connection.execute(
                text(
                    f"INSERT INTO sites ({', '.join(insert_columns)}) "
                    f"VALUES ({', '.join(':' + name for name in insert_columns)})"
                ),
                parameters,
            )
            _upgrade(connection, "head")
            site_name = connection.execute(
                text("SELECT name FROM sites WHERE site_id='migration-fixture'")
            ).scalar_one()
            revision_count = connection.execute(
                text("SELECT COUNT(*) FROM alembic_version")
            ).scalar_one()
    finally:
        engine.dispose()

    assert site_name == "Preserved Site"
    assert revision_count == 1


def test_main_schema_migrates_to_unified_history_without_data_loss(tmp_path):
    _preserve_site_through_upgrade(tmp_path / "main-schema.db", "0001_initial")


def test_verified_schema_migrates_to_unified_history_without_data_loss(tmp_path):
    _preserve_site_through_upgrade(
        tmp_path / "verified-schema.db", "0002_site_controls"
    )


def test_notification_payload_migration_backfills_and_flags_unrecoverable_rows(
    tmp_path,
):
    engine = create_engine(
        f"sqlite:///{(tmp_path / 'notification-payload.db').as_posix()}"
    )
    try:
        with engine.begin() as connection:
            _upgrade(connection, "0013_canonical_alarm_identity")
            connection.execute(
                text(
                    "INSERT INTO sites(site_id,name,created_at) VALUES('payload-site','Payload test','2026-01-01')"
                )
            )
            connection.execute(
                text(
                    """INSERT INTO notifications
                       (notification_id,site_id,category,priority,message,recipient_username,created_at)
                       VALUES('recoverable','payload-site','FLOOD','HIGH','Flood at P-1','u','2026-01-01')"""
                )
            )
            connection.execute(
                text(
                    """INSERT INTO notification_deliveries
                       (delivery_id,site_id,category,dedupe_key,recipient,status,attempts,created_at)
                       VALUES('recoverable','payload-site','FLOOD','old-key','u','PENDING',0,'2026-01-01'),
                             ('missing','payload-site','FLOOD','missing-key','u','PENDING',0,'2026-01-01')"""
                )
            )
            _upgrade(connection, "head")
            recovered = (
                connection.execute(
                    text(
                        "SELECT inbox_category,priority,message,needs_review,status FROM notification_deliveries WHERE delivery_id='recoverable'"
                    )
                )
                .mappings()
                .one()
            )
            missing = (
                connection.execute(
                    text(
                        "SELECT message,needs_review,status,last_error FROM notification_deliveries WHERE delivery_id='missing'"
                    )
                )
                .mappings()
                .one()
            )
            assert tuple(recovered.values()) == (
                "FLOOD",
                "HIGH",
                "Flood at P-1",
                0,
                "PENDING",
            )
            assert missing["message"] is None
            assert missing["needs_review"] == 1
            assert missing["status"] == "FAILED"
            assert "manual review required" in missing["last_error"]
            review_audit = connection.execute(
                text(
                    """SELECT COUNT(*) FROM audit_logs WHERE action='NOTIFICATION_REVIEW_REQUIRED'
                       AND resource_id='missing'"""
                )
            ).scalar_one()
            assert review_audit == 1
    finally:
        engine.dispose()
