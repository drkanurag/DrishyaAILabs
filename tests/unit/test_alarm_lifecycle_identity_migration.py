import importlib.util
import json
from pathlib import Path

import pytest
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine, text


ROOT = Path(__file__).resolve().parents[2]
MIGRATION_PATH = ROOT / "alembic" / "versions" / "0013_collision_safe_alarm_identity.py"


def test_migration_rekeys_existing_legacy_identities() -> None:
    spec = importlib.util.spec_from_file_location(
        "collision_safe_alarm_identity", MIGRATION_PATH
    )
    assert spec is not None and spec.loader is not None
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as conn:
        conn.execute(
            text(
                """CREATE TABLE alarm_instances (
                    instance_id TEXT NOT NULL,
                    site_id TEXT NOT NULL,
                    asset_id TEXT,
                    console_id TEXT,
                    tag_name TEXT NOT NULL,
                    alarm_type TEXT,
                    canonical_alarm_id VARCHAR(512) NOT NULL,
                    cleared_at TEXT,
                    PRIMARY KEY (site_id, instance_id)
                )"""
            )
        )
        conn.execute(
            text(
                """CREATE UNIQUE INDEX uq_alarm_instances_one_open
                   ON alarm_instances(site_id, canonical_alarm_id)
                   WHERE cleared_at IS NULL"""
            )
        )
        legacy = "site|A|B|C|T|Pressure"
        conn.execute(
            text(
                """INSERT INTO alarm_instances VALUES
                   ('one','site','A|B','C','T','Pressure',:legacy,'2020'),
                   ('two','site','A','B|C','T','Pressure',:legacy,NULL)"""
            ),
            {"legacy": legacy},
        )

        with Operations.context(MigrationContext.configure(conn)):
            migration.upgrade()

        rows = (
            conn.execute(
                text(
                    """SELECT instance_id, asset_id, console_id, canonical_alarm_id,
                          cleared_at
                   FROM alarm_instances ORDER BY instance_id"""
                )
            )
            .mappings()
            .all()
        )
        with Operations.context(MigrationContext.configure(conn)):
            with pytest.raises(RuntimeError, match="legacy separator"):
                migration.downgrade()

    assert rows[0]["canonical_alarm_id"] == json.dumps(
        ["site", "A|B", "C", "T", "Pressure"], ensure_ascii=False, separators=(",", ":")
    )
    assert rows[1]["canonical_alarm_id"] == json.dumps(
        ["site", "A", "B|C", "T", "Pressure"], ensure_ascii=False, separators=(",", ":")
    )
    assert rows[0]["canonical_alarm_id"] != rows[1]["canonical_alarm_id"]
    assert rows[0]["cleared_at"] == "2020"
    assert rows[1]["cleared_at"] is None


def test_migration_downgrade_restores_legacy_safe_identities() -> None:
    spec = importlib.util.spec_from_file_location(
        "collision_safe_alarm_identity", MIGRATION_PATH
    )
    assert spec is not None and spec.loader is not None
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as conn:
        conn.execute(
            text(
                """CREATE TABLE alarm_instances (
                    instance_id TEXT NOT NULL,
                    site_id TEXT NOT NULL,
                    asset_id TEXT,
                    console_id TEXT,
                    tag_name TEXT NOT NULL,
                    alarm_type TEXT,
                    canonical_alarm_id VARCHAR(512) NOT NULL,
                    cleared_at TEXT,
                    PRIMARY KEY (site_id, instance_id)
                )"""
            )
        )
        conn.execute(
            text(
                """INSERT INTO alarm_instances VALUES
                   ('one','site','A','B','C','Pressure','legacy',NULL)"""
            )
        )

        with Operations.context(MigrationContext.configure(conn)):
            migration.upgrade()
            migration.downgrade()

        identity = conn.execute(
            text(
                "SELECT canonical_alarm_id FROM alarm_instances WHERE instance_id='one'"
            )
        ).scalar_one()

    assert identity == "site|A|B|C|Pressure"
