"""Integration regressions for canonical graph IDs, Markov empty rows, data quality,
import idempotency/fencing, rationalization identity, and drift status."""

from __future__ import annotations

import io
import zipfile
from datetime import datetime, timezone

import pytest
from fastapi import HTTPException

from backend.api.routes import datasets as dataset_routes
from backend.app.config import settings
from backend.core.database import current_site, database_engine, get_conn, init_database
from backend.services import dataset_jobs, historical_analytics, prediction_service
from backend.services.alarm_lifecycle import canonical_alarm_id


def _setup_db(monkeypatch, tmp_path):
    db_path = tmp_path / "regressions.db"
    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite:///{db_path.as_posix()}")
    monkeypatch.setattr(settings, "SEED", False)
    monkeypatch.setattr(settings, "ENVIRONMENT", "TEST")
    database_engine.cache_clear()
    init_database()
    now = datetime.now(timezone.utc).isoformat()
    with get_conn() as db:
        db.execute(
            "INSERT INTO sites (site_id, name, environment, created_at) VALUES ('site-a','Site A','SIMULATION',:p0)",
            (now,),
        )
        db.execute(
            "INSERT INTO sites (site_id, name, environment, created_at) VALUES ('site-b','Site B','SIMULATION',:p0)",
            (now,),
        )
        db.execute(
            """INSERT INTO users (user_id, username, full_name, role_name, password_hash, token_version, is_active, created_at)
               VALUES ('u-admin','admin','Admin','admin','unused',1,1,:p0)""",
            (now,),
        )
        db.execute(
            "INSERT INTO memberships (user_id, site_id, role_name) VALUES ('u-admin','site-a','admin')"
        )
        db.execute(
            "INSERT INTO assets (asset_id, site_id, unit_id, name, asset_type, criticality) VALUES ('P-1','site-a',NULL,'Pump 1','pump','HIGH')"
        )
        db.execute(
            "INSERT INTO assets (asset_id, site_id, unit_id, name, asset_type, criticality) VALUES ('P-2','site-a',NULL,'Pump 2','pump','HIGH')"
        )
    return now


def _mini_xlsx(*, duplicate_entry: bool = False) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("xl/workbook.xml", "<workbook/>")
        zf.writestr("xl/worksheets/sheet1.xml", "<worksheet/>")
        if duplicate_entry:
            zf.writestr("xl/worksheets/sheet1.xml", "<worksheet/>")
    return buf.getvalue()


def test_canonical_graph_tag_ids_do_not_collide(monkeypatch, tmp_path) -> None:
    from backend.api.routes.assets import get_plant_memory_graph

    _setup_db(monkeypatch, tmp_path)
    cid1 = canonical_alarm_id("site-a", "P-1", "C1", "TI-101", "HI")
    cid2 = canonical_alarm_id("site-a", "P-2", "C1", "TI-101", "HI")
    with get_conn(site_id="site-a") as db:
        db.execute(
            """INSERT INTO alarm_tags (canonical_alarm_id, site_id, tag_name, asset_id, console_id, alarm_type, default_priority)
               VALUES (:p0,'site-a','TI-101','P-1','C1','HI','HIGH')""",
            (cid1,),
        )
        db.execute(
            """INSERT INTO alarm_tags (canonical_alarm_id, site_id, tag_name, asset_id, console_id, alarm_type, default_priority)
               VALUES (:p0,'site-a','TI-101','P-2','C1','HI','HIGH')""",
            (cid2,),
        )
    tok = current_site.set("site-a")
    try:
        graph = get_plant_memory_graph("site-a")
    finally:
        current_site.reset(tok)
    tag_nodes = [n for n in graph["nodes"] if n["type"] == "tag"]
    assert len(tag_nodes) == 2
    assert len({n["id"] for n in tag_nodes}) == 2
    node_ids = {n["id"] for n in graph["nodes"]}
    assert all(
        e["source"] in node_ids and e["target"] in node_ids for e in graph["edges"]
    )
    database_engine.cache_clear()


def test_markov_zero_evidence_and_ties(monkeypatch, tmp_path) -> None:
    now = _setup_db(monkeypatch, tmp_path)
    with get_conn(site_id="site-a") as db:
        db.execute(
            """INSERT INTO dataset_revisions
               (import_id, site_id, dataset_name, dataset_version, revision_version,
                source_filename, file_sha256, parser_version, status, source_rows,
                imported_rows, rejected_rows, duplicate_rows, source_metadata,
                quality_report, imported_by, created_at)
               VALUES ('rev-m','site-a','Test','v1','1','s.xlsx','abc','1','STAGING',4,4,0,0,'{}','{}','admin',:p0)""",
            (now,),
        )
        # 'Others', 'Level', 'Flow' have 0 transitions; 'Pressure' ties between 'Level' and 'Flow'.
        rows = [
            ("site-a", "rev-m", "PUBLISHED_ROW_ORDER", "Pressure", "Level", 1, 0.5),
            ("site-a", "rev-m", "PUBLISHED_ROW_ORDER", "Pressure", "Flow", 1, 0.5),
        ]
        db.executemany(
            """INSERT INTO historical_markov_matrices
               (site_id, import_id, matrix_kind, current_type, next_type, alarm_count, probability)
               VALUES (:p0,:p1,:p2,:p3,:p4,:p5,:p6)""",
            rows,
        )
        db.execute(
            "UPDATE dataset_revisions SET status='COMPLETED', completed_at=:p0 WHERE import_id='rev-m'",
            (now,),
        )
        db.execute(
            "INSERT INTO dataset_active (site_id, active_import_id) VALUES ('site-a','rev-m')"
        )
    with get_conn(site_id="site-a") as db:
        result = historical_analytics.markov(db, "site-a", revision_id="rev-m")
    assert result["most_likely_next"]["Others"] is None
    assert result["row_transition_counts"]["Others"] == 0
    assert result["ties"]["Others"] == []
    assert result["row_transition_counts"]["Pressure"] == 2
    assert set(result["ties"]["Pressure"]) == {"Level", "Flow"}
    database_engine.cache_clear()


def test_data_quality_separates_active_and_latest(monkeypatch, tmp_path) -> None:
    from backend.api.routes.historical import data_quality

    _setup_db(monkeypatch, tmp_path)
    with get_conn(site_id="site-a") as db:
        db.execute(
            """INSERT INTO dataset_revisions
               (import_id, site_id, dataset_name, dataset_version, revision_version,
                source_filename, file_sha256, parser_version, status, source_rows,
                imported_rows, rejected_rows, duplicate_rows, source_metadata,
                quality_report, imported_by, created_at)
               VALUES ('rev-active','site-a','Test','v1','1','a.xlsx','sha1','1','COMPLETED',10,10,0,0,'{}','{}','admin','2026-01-01T00:00:00+00:00')"""
        )
        db.execute(
            """INSERT INTO dataset_revisions
               (import_id, site_id, dataset_name, dataset_version, revision_version,
                source_filename, file_sha256, parser_version, status, source_rows,
                imported_rows, rejected_rows, duplicate_rows, source_metadata,
                quality_report, imported_by, created_at)
               VALUES ('rev-newer','site-a','Test','v2','1','b.xlsx','sha2','1','STAGING',12,12,0,0,'{}','{}','admin','2026-02-01T00:00:00+00:00')"""
        )
        db.execute(
            "INSERT INTO dataset_active (site_id, active_import_id) VALUES ('site-a','rev-active')"
        )
    tok = current_site.set("site-a")
    try:
        dq = data_quality(revision_id=None, actor={"site_id": "site-a"})
    finally:
        current_site.reset(tok)
    assert dq["active_revision"]["import_id"] == "rev-active"
    assert dq["latest_import"]["import_id"] == "rev-newer"
    assert dq["revision"]["import_id"] == "rev-active"
    database_engine.cache_clear()


def test_import_idempotency_and_duplicate_zip_check(monkeypatch, tmp_path) -> None:
    _setup_db(monkeypatch, tmp_path)
    actor = {
        "site_id": "site-a",
        "user_id": "u-admin",
        "username": "admin",
        "role": "admin",
    }
    payload = _mini_xlsx()

    first = dataset_routes.queue_import(
        actor, "dry_run", "v1", False, payload, "good.xlsx", "req-key-1"
    )
    replay = dataset_routes.queue_import(
        actor, "dry_run", "v1", False, payload, "good.xlsx", "req-key-1"
    )
    assert replay["job_id"] == first["job_id"]
    assert replay["idempotent_replay"] is True

    with get_conn(site_id="site-a") as db:
        audits = db.execute(
            "SELECT COUNT(*) AS n FROM audit_logs WHERE action='QUEUE_SAGD_DATASET_IMPORT' AND resource_id=:p0",
            (first["job_id"],),
        ).fetchone()["n"]
    assert audits == 1

    with pytest.raises(HTTPException) as conflict:
        dataset_routes.queue_import(
            actor, "apply", "v1", False, payload, "good.xlsx", "req-key-1"
        )
    assert conflict.value.status_code == 409

    bad_zip = tmp_path / "dup.xlsx"
    bad_zip.write_bytes(_mini_xlsx(duplicate_entry=True))
    with pytest.raises(HTTPException) as dup_err:
        dataset_routes._check_archive(str(bad_zip))
    assert dup_err.value.status_code == 422
    database_engine.cache_clear()


def test_fail_job_does_not_write_error_or_audit_when_claim_lost(
    monkeypatch, tmp_path
) -> None:
    _setup_db(monkeypatch, tmp_path)
    with get_conn(site_id="site-a") as db:
        queued = dataset_jobs.enqueue(
            db,
            site_id="site-a",
            user_id="u-admin",
            mode="dry_run",
            version="v1",
            replace_existing=False,
            payload=_mini_xlsx(),
            source_filename="a.xlsx",
        )
        db.execute(
            "UPDATE dataset_import_jobs SET status='RUNNING', claim='worker-b:live', attempts=3 WHERE job_id=:p0",
            (queued["job_id"],),
        )

    # Stale worker-a tries to fail a job now owned by worker-b
    dataset_jobs._fail_job(
        "site-a",
        {"job_id": queued["job_id"], "claim": "worker-a:stale", "attempts": 3},
        "RuntimeError",
        permanent=True,
        audit_action="REJECT_SAGD_DATASET_IMPORT_UNAUTHORIZED",
    )
    with get_conn(site_id="site-a") as db:
        errs = db.execute(
            "SELECT COUNT(*) AS n FROM dataset_import_errors WHERE job_id=:p0",
            (queued["job_id"],),
        ).fetchone()["n"]
        audits = db.execute(
            "SELECT COUNT(*) AS n FROM audit_logs WHERE resource_id=:p0",
            (queued["job_id"],),
        ).fetchone()["n"]
        status = db.execute(
            "SELECT status, claim FROM dataset_import_jobs WHERE job_id=:p0",
            (queued["job_id"],),
        ).fetchone()
    assert errs == 0
    assert audits == 0
    assert status["status"] == "RUNNING"
    assert status["claim"] == "worker-b:live"
    database_engine.cache_clear()


def test_rationalization_canonical_and_ambiguous_identity(
    monkeypatch, tmp_path
) -> None:
    from backend.api.routes.reports import create_rationalization_request
    from backend.schemas.alarm import RationalizationCreate

    _setup_db(monkeypatch, tmp_path)
    cid1 = canonical_alarm_id("site-a", "P-1", "C1", "PI-200", "HI")
    cid2 = canonical_alarm_id("site-a", "P-2", "C1", "PI-200", "HI")
    with get_conn(site_id="site-a") as db:
        db.execute(
            """INSERT INTO alarm_tags (canonical_alarm_id, site_id, tag_name, asset_id, console_id, alarm_type, default_priority)
               VALUES (:p0,'site-a','PI-200','P-1','C1','HI','CRITICAL')""",
            (cid1,),
        )
        db.execute(
            """INSERT INTO alarm_tags (canonical_alarm_id, site_id, tag_name, asset_id, console_id, alarm_type, default_priority)
               VALUES (:p0,'site-a','PI-200','P-2','C1','HI','LOW')""",
            (cid2,),
        )
    actor = {"site_id": "site-a", "username": "admin", "role": "admin"}
    tok = current_site.set("site-a")
    try:
        ambiguous = create_rationalization_request(
            RationalizationCreate(
                site_id="site-a",
                tag_name="PI-200",
                current_priority="MEDIUM",
                proposed_priority="HIGH",
                justification="Tag only proposal test.",
            ),
            actor=actor,
        )
        canonical = create_rationalization_request(
            RationalizationCreate(
                site_id="site-a",
                tag_name="PI-200",
                canonical_alarm_id=cid1,
                current_priority="MEDIUM",
                proposed_priority="HIGH",
                justification="Canonical alarm proposal test.",
            ),
            actor=actor,
        )
        with pytest.raises(HTTPException) as missing:
            create_rationalization_request(
                RationalizationCreate(
                    site_id="site-a",
                    tag_name="PI-200",
                    canonical_alarm_id="nonexistent-cid",
                    current_priority="MEDIUM",
                    proposed_priority="HIGH",
                    justification="Missing canonical id test.",
                ),
                actor=actor,
            )
    finally:
        current_site.reset(tok)
    assert ambiguous["identity_status"] == "AMBIGUOUS_TAG"
    assert canonical["identity_status"] == "CANONICAL"
    assert canonical["canonical_alarm_id"] == cid1
    assert missing.value.status_code == 404
    with get_conn(site_id="site-a") as db:
        row = db.execute(
            "SELECT current_priority, asset_id FROM rationalization_requests WHERE request_id=:p0",
            (canonical["request_id"],),
        ).fetchone()
    assert row["current_priority"] == "CRITICAL"
    assert row["asset_id"] == "P-1"
    database_engine.cache_clear()


def test_drift_status_reports_model_disabled_when_not_operational(
    monkeypatch, tmp_path
) -> None:
    _setup_db(monkeypatch, tmp_path)
    with get_conn(site_id="site-a"):
        res = prediction_service.get_drift_status("site-a")
    assert res["drift_status"] == "MODEL_DISABLED"
    assert res["feedback_is_drift_evidence"] is False
    database_engine.cache_clear()
