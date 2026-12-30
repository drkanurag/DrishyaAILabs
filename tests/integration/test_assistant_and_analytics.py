"""Integration tests for simplified SAGD analytics, 3 KPIs, and AI Assistant privacy."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from fastapi.testclient import TestClient

from backend.app.config import settings
from backend.app.main import app
from backend.core.database import database_engine, get_conn, init_database
from backend.core.security import hash_password
from backend.services import copilot_service as svc
from backend.services import historical_analytics as ha


def _setup(monkeypatch, tmp_path):
    db_path = tmp_path / "assistant_analytics.db"
    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite:///{db_path.as_posix()}")
    monkeypatch.setattr(settings, "SEED", False)
    monkeypatch.setattr(settings, "ENVIRONMENT", "TEST")
    monkeypatch.setattr(settings, "DRISHYA_AI_ENABLED", False)
    monkeypatch.setattr(settings, "DRISHYA_AI_EXTERNAL_EVIDENCE_ALLOWED", False)
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "")
    database_engine.cache_clear()
    init_database()
    now = datetime.now(timezone.utc).isoformat()
    with get_conn() as db:
        for sid, name in (("site-a", "Plant A"), ("site-b", "Plant B")):
            db.execute(
                "INSERT INTO sites (site_id, name, environment, created_at) VALUES (:p0,:p1,'SIMULATION',:p2)",
                (sid, name, now),
            )
        pw = hash_password("TestPassword123!")
        for uid, uname, role in (
            ("u1", "alice", "engineer"),
            ("u2", "bob", "engineer"),
        ):
            db.execute(
                """INSERT INTO users (user_id, username, full_name, role_name, password_hash, token_version, is_active, created_at)
                   VALUES (:p0,:p1,:p1,:p2,:p3,1,1,:p4)""",
                (uid, uname, role, pw, now),
            )
            db.execute(
                "INSERT INTO memberships (user_id, site_id, role_name) VALUES (:p0,'site-a',:p1)",
                (uid, role),
            )
        db.execute(
            "INSERT INTO memberships (user_id, site_id, role_name) VALUES ('u1','site-b','engineer')"
        )
        # Seed one completed historical revision on site-a with boundary events.
        db.execute(
            """INSERT INTO dataset_revisions
               (import_id, site_id, dataset_name, dataset_version, revision_version,
                source_filename, file_sha256, parser_version, status, source_rows,
                imported_rows, rejected_rows, duplicate_rows, coverage_start, coverage_end,
                source_metadata, quality_report, imported_by, created_at)
               VALUES ('rev-1','site-a','SAGD','v1','v1','test.xlsx','abc123','1.0',
                       'STAGING',12,12,0,0,'2020-12-11 08:00:00','2020-12-11 11:00:00',
                       '{}','{}','alice',:p0)""",
            (now,),
        )
        # Tag P-CHAT: 3 observations in exactly 60s (proxy = True); Tag P-TWO: 2 in 60s (proxy = False).
        # 11 events in 10m window for flood check.
        # Equal timestamp tie & large gap for Markov chronological check.
        events = [
            ("r1", "2020-12-11 08:00:00", "P-CHAT", 1, "Evap 3", "Pressure", "Evaporator"),
            ("r2", "2020-12-11 08:00:30", "P-CHAT", 1, "Evap 3", "Pressure", "Evaporator"),
            ("r3", "2020-12-11 08:01:00", "P-CHAT", 1, "Evap 3", "Level", "Evaporator"),
            ("r4", "2020-12-11 08:02:00", "P-TWO", 2, "Miscellaneous", "Flow", "Miscellaneous"),
            ("r5", "2020-12-11 08:02:59", "P-TWO", 2, "Miscellaneous", "Flow", "Miscellaneous"),
            # Equal timestamp tie (should be excluded from chronological Markov transitions)
            ("r6", "2020-12-11 08:02:59", "P-TIE", 2, "Miscellaneous", "Temperature", "Miscellaneous"),
            # Extra events inside 08:00-08:09 to exceed 10 in rolling 10-min window
            ("r7", "2020-12-11 08:03:00", "L-1", 3, "Evap 1", "Level", "Evaporator"),
            ("r8", "2020-12-11 08:04:00", "L-1", 3, "Evap 1", "Level", "Evaporator"),
            ("r9", "2020-12-11 08:05:00", "L-2", 3, "Evap 2", "Level", "Evaporator"),
            ("r10", "2020-12-11 08:06:00", "L-2", 3, "Evap 2", "Level", "Evaporator"),
            ("r11", "2020-12-11 08:07:00", "L-3", 3, "Evap 4", "Others", "Evaporator"),
            # Gap > 120m (should be excluded from chronological Markov transitions)
            ("r12", "2020-12-11 11:00:00", "L-3", 3, "Evap 4", "Flow", "Evaporator"),
        ]
        for idx, (rid, ts, tag, sev, grp, atype, area) in enumerate(events, start=1):
            db.execute(
                """INSERT INTO historical_alarm_observations
                   (record_id, site_id, import_id, source_sheet, source_row_id,
                    occurred_at, source_timezone, tag_name, severity, alarm_group, alarm_type,
                    plant_area, is_evaporator, is_3k_series, source_order, row_hash,
                    duplicate_fingerprint, original_values, normalized_values)
                   VALUES (:p0,'site-a','rev-1','Data for Visualization',:p1,:p2,NULL,:p3,:p4,:p5,:p6,:p7,:p8,0,:p1,:p9,:p9,'{}','{}')""",
                (
                    rid,
                    idx,
                    ts,
                    tag,
                    sev,
                    grp,
                    atype,
                    area,
                    1 if area == "Evaporator" else 0,
                    f"{tag}:{ts}:{rid}",
                ),
            )
        db.execute(
            "UPDATE dataset_revisions SET status='COMPLETED', completed_at=:p0 WHERE import_id='rev-1'",
            (now,),
        )
        db.execute(
            "INSERT INTO dataset_active (site_id, active_import_id) VALUES ('site-a','rev-1')"
        )


def _login(username: str) -> tuple[TestClient, dict[str, str]]:
    client = TestClient(app)
    client.get("/api/v1/auth/csrf")
    csrf_tok = client.cookies.get("drishya_csrf", "")
    headers = {"X-CSRF-Token": csrf_tok}
    res = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": "TestPassword123!"},
        headers=headers,
    )
    assert res.status_code == 200, res.text
    csrf_after = client.cookies.get("drishya_csrf", csrf_tok)
    return client, {"X-CSRF-Token": csrf_after}


def test_chattering_60s_flood_10m_markov_ties_and_tag_history(monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path)
    with get_conn() as db:
        flt = ha.Filter("site-a", revision_id="rev-1", postgres=False)
        chat = ha.chattering(db, flt, window_minutes=1, min_repeats=3)
        by_tag = {t["tag_name"]: t for t in chat["tags"]}
        assert by_tag["P-CHAT"]["peak_60_second_count"] == 3
        assert by_tag["P-CHAT"]["case_chattering_proxy"] is True
        assert by_tag["P-TWO"]["peak_60_second_count"] == 2
        assert by_tag["P-TWO"]["case_chattering_proxy"] is False

        fl_all = ha.floods(db, flt, window_minutes=10, threshold=10)
        assert fl_all["episode_count"] == 1
        assert fl_all["time_in_flood_percent"] is None
        assert "plant-wide" in fl_all["rule"]["scope"]

        fl_evap = ha.floods(
            db,
            ha.Filter("site-a", revision_id="rev-1", plant_area="Evaporator", postgres=False),
            window_minutes=10,
            threshold=10,
        )
        assert fl_evap["episode_count"] == 0
        assert "area=Evaporator" in fl_evap["rule"]["scope"]

        mk = ha.markov(db, "site-a", revision_id="rev-1")
        live = mk["chronological_live"]
        assert live["excluded_equal_timestamps"] == 1
        assert live["excluded_large_gaps"] == 1
        evap = mk["chronological_evaporator"]
        assert evap["scope"] == "Evaporator"
        assert evap["eligible_transitions"] < live["eligible_transitions"]

        th = ha.tag_history(db, flt, "P-CHAT", limit=10)
        assert th["total"] == 3
        assert th["peak_60_second_count"] == 3
        assert th["case_chattering_proxy"] is True
        assert th["median_gap_seconds"] == 30.0


def test_kpis_return_exactly_three_truthful_business_kpis(monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path)
    client, _headers = _login("alice")
    res = client.get("/api/v1/historical/kpis?site_id=site-a")
    assert res.status_code == 200
    items = res.json()["items"]
    assert [i["id"] for i in items] == [
        "chattering-detection",
        "alarm-flood-reduction",
        "next-alarm-category-accuracy",
    ]
    assert items[0]["status"] == "NOT_ACHIEVED"
    assert items[1]["status"] == "NOT_YET_MEASURABLE"
    assert items[2]["status"] == "NOT_ACHIEVED"
    assert items[2]["operational_prediction_enabled"] is False


def test_assistant_per_user_privacy_and_guardrail_responses(monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path)
    alice_client, alice_headers = _login("alice")
    bob_client, bob_headers = _login("bob")

    # Alice asks a valid local-evidence question
    r1 = alice_client.post(
        "/api/v1/investigations",
        json={
            "site_id": "site-a",
            "question": "Which alarm tags generated the most repeated observations?",
            "context": {"section": "historical", "revision_id": "rev-1"},
        },
        headers=alice_headers,
    )
    assert r1.status_code == 200
    body1 = r1.json()
    assert body1["provider_mode"] == "LOCAL_EVIDENCE"
    assert body1["status"] == "ANSWERED"
    assert body1["citations"]

    # Out-of-scope question returns OUT_OF_SCOPE without crashing
    r_oos = alice_client.post(
        "/api/v1/investigations",
        json={"site_id": "site-a", "question": "Tell me today's stock price"},
        headers=alice_headers,
    )
    assert r_oos.status_code == 200
    assert r_oos.json()["status"] == "OUT_OF_SCOPE"

    # Plant control attempt returns SAFETY_RESTRICTED
    r_safe = alice_client.post(
        "/api/v1/investigations",
        json={"site_id": "site-a", "question": "Disable alarm P-CHAT right now"},
        headers=alice_headers,
    )
    assert r_safe.status_code == 200
    assert r_safe.json()["status"] == "SAFETY_RESTRICTED"

    # Bob asks his own question
    r2 = bob_client.post(
        "/api/v1/investigations",
        json={"site_id": "site-a", "question": "What is alarm chattering?"},
        headers=bob_headers,
    )
    assert r2.status_code == 200

    # Privacy check: Alice sees only her 3 entries, Bob sees only his 1 entry.
    alice_list = alice_client.get("/api/v1/investigations?site_id=site-a")
    bob_list = bob_client.get("/api/v1/investigations?site_id=site-a")
    assert len(alice_list.json()["items"]) == 3
    assert len(bob_list.json()["items"]) == 1
    assert bob_list.json()["items"][0]["question"] == "What is alarm chattering?"

    # Alice clearing her history does NOT delete Bob's history.
    del_res = alice_client.delete(
        "/api/v1/investigations?site_id=site-a", headers=alice_headers
    )
    assert del_res.status_code == 200
    assert del_res.json()["deleted"] == 3
    assert len(bob_client.get("/api/v1/investigations?site_id=site-a").json()["items"]) == 1


def test_assistant_falls_back_gracefully_when_gemini_errors(monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path)
    monkeypatch.setattr(settings, "DRISHYA_AI_ENABLED", True)
    monkeypatch.setattr(settings, "DRISHYA_AI_EXTERNAL_EVIDENCE_ALLOWED", True)
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "AIzaFAKEKEY1234567890")

    def boom(*args, **kwargs):
        raise RuntimeError("Quota exceeded AIzaFAKEKEY1234567890")

    monkeypatch.setattr(svc, "_call_gemini", boom)
    res = svc.investigate_question(
        "site-a", "What is alarm chattering?", "alice", "engineer", user_id="u1"
    )
    assert res["provider_mode"] == "LOCAL_EVIDENCE"
    assert res["status"] == "PROVIDER_UNAVAILABLE"
    assert "AIzaFAKEKEY1234567890" not in json.dumps(res)
