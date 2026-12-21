"""Regression tests covering P0/P1 ML validity, security, and SQL safety improvements."""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.core import security
from backend.services.historical_analytics import Filter
from src.alarm_pipeline import (
    clean_alarm_data_with_report,
    generate_bursty_synthetic_alarm_data,
)
from src.evaluation.model_comparison import (
    assert_beats_baselines,
    compute_chattering_baselines,
)
from src.features.chattering_features import label_forward_chattering
from src.model_loader import load_verified_joblib, sha256_file
from src.models.train_v2 import HIERARCHY_PROVENANCE, load_canonical_training_frame
from src.sequence.sequence_evaluator import evaluate_future_sequence


def test_label_forward_chattering_uses_event_order_not_random_counter() -> None:
    events = pd.DataFrame(
        [
            {"site_id": "s1", "tag_name": "T1", "state": "ACTIVE", "occurred_at": "2026-01-01T00:00:00Z"},
            {"site_id": "s1", "tag_name": "T1", "state": "CLEARED", "occurred_at": "2026-01-01T00:05:00Z"},
            {"site_id": "s1", "tag_name": "T1", "state": "ACTIVE", "occurred_at": "2026-01-01T00:10:00Z"},
            {"site_id": "s1", "tag_name": "T1", "state": "ACTIVE", "occurred_at": "2026-01-01T00:25:00Z"},
            {"site_id": "s1", "tag_name": "T1", "state": "ACTIVE", "occurred_at": "2026-01-01T02:00:00Z"},
            {"site_id": "s1", "tag_name": "T2", "state": "ACTIVE", "occurred_at": "2026-01-01T00:00:00Z"},
        ]
    )
    labels = label_forward_chattering(events, horizon_minutes=30, min_activations=3)
    assert labels.tolist() == [1, 0, 0, 0, 0, 0]


def test_bursty_simulator_produces_genuine_forward_bursts() -> None:
    df = generate_bursty_synthetic_alarm_data(n_tags=6, hours=24, seed=7)
    labels = label_forward_chattering(df, horizon_minutes=30, min_activations=3)
    assert int(labels.sum()) > 0
    assert int((labels == 0).sum()) > 0


def test_assert_beats_baselines_blocks_weak_or_tied_models() -> None:
    train_df = pd.DataFrame(
        {
            "tag_name": ["A", "A", "B", "B"],
            "repeat_30m": [4, 1, 0, 1],
            "target": [1, 0, 0, 1],
        }
    )
    test_df = pd.DataFrame(
        {
            "tag_name": ["A", "A", "B", "B"],
            "repeat_30m": [4, 3, 0, 1],
            "target": [1, 1, 0, 0],
        }
    )
    baselines = compute_chattering_baselines(
        train_df, test_df, target_col="target", group_col="tag_name"
    )
    assert {"always_positive", "majority_class", "persistence_rule", "tag_frequency_rule"} <= set(baselines)
    with pytest.raises(ValueError, match="Promotion blocked"):
        assert_beats_baselines({"pr_auc": 0.50}, baselines)
    assert_beats_baselines({"pr_auc": 1.0001}, baselines)


def test_load_canonical_training_frame_warns_about_proxy_hierarchy(tmp_path: Path) -> None:
    csv_path = tmp_path / "mini.csv"
    pd.DataFrame(
        [
            {
                "Alarm_ID": "ALM-1",
                "Device_ID": "D001",
                "Department": "Ops",
                "Alarm_Type": "Pressure_Alarm",
                "Severity": "High",
                "Timestamp": "2025-01-01T00:00:00Z",
                "Repeated_Alarm_Flag": 0,
            }
        ]
    ).to_csv(csv_path, index=False)
    with pytest.warns(UserWarning, match="PROXY_HIERARCHY"):
        frame = load_canonical_training_frame(csv_path)
    assert frame.loc[0, "tag_name"] == "D001-PRE"
    assert frame.loc[0, "console_id"] == "Ops"
    assert "PROXY_HIERARCHY" in HIERARCHY_PROVENANCE


def test_markov_evaluator_reports_mcnemar_significance() -> None:
    from src.sequence.markov_engine import fit_hierarchical_markov_artifact

    ts = pd.date_range("2026-01-01", periods=6, freq="1min", tz="UTC")
    # Sequence alternates A -> B -> A -> B -> A -> B (persistence always misses, Markov always hits)
    future = pd.DataFrame(
        {
            "occurred_at": ts,
            "alarm_type": ["A", "B", "A", "B", "A", "B"],
            "asset_id": ["U1"] * 6,
        }
    )
    train = pd.DataFrame(
        {
            "occurred_at": pd.date_range("2025-12-01", periods=20, freq="1min", tz="UTC"),
            "alarm_type": ["A", "B"] * 10,
            "asset_id": ["U1"] * 20,
        }
    )
    artifact = fit_hierarchical_markov_artifact(
        train, min_asset_transitions=5, min_row_samples=1
    )
    res = evaluate_future_sequence(future, artifact)
    assert res["discordant_markov_only"] == 5
    assert res["discordant_persistence_only"] == 0
    assert res["difference_vs_persistence"] == pytest.approx(1.0)
    assert res["mcnemar_exact_p_value"] == pytest.approx(0.0625)
    assert res["statistically_significant_at_05"] is False


def test_clean_alarm_data_with_report_logs_real_changes() -> None:
    dirty = pd.DataFrame(
        [
            {
                "Timestamp": "2025-01-01 00:00:00",
                "Alarm_Type": " Pressure_Alarm ",
                "Location": "Plant_A",
                "Device_ID": "D001",
                "Severity": "high",
                "Status": "Open",
                "Root_Cause": np.nan,
                "Department": "Ops",
                "Duration_Minutes": "15",
                "Response_Time_Minutes": "not-a-num",
                "Frequency": 2,
                "Previous_Alarm_Count": np.nan,
            },
            {
                "Timestamp": "2025-01-01 00:00:00",
                "Alarm_Type": " Pressure_Alarm ",
                "Location": "Plant_A",
                "Device_ID": "D001",
                "Severity": "high",
                "Status": "Open",
                "Root_Cause": np.nan,
                "Department": "Ops",
                "Duration_Minutes": "15",
                "Response_Time_Minutes": "not-a-num",
                "Frequency": 2,
                "Previous_Alarm_Count": np.nan,
            },
            {
                "Timestamp": "not-a-timestamp",
                "Alarm_Type": "Valve_Open",
                "Location": "Plant_B",
                "Device_ID": "D002",
                "Severity": "low",
                "Status": "Closed",
                "Root_Cause": "Process",
                "Department": "Maint",
                "Duration_Minutes": "30",
                "Response_Time_Minutes": "5",
                "Frequency": 1,
                "Previous_Alarm_Count": 1,
            },
        ]
    )
    cleaned, report = clean_alarm_data_with_report(dirty)
    assert report["rows_before"] == 3
    assert report["rows_after"] == 2
    assert report["duplicates_dropped"] == 1
    assert report["invalid_timestamps_coerced_to_nat"] == 1
    assert report["whitespace_cells_trimmed"] >= 1
    assert report["missing_categoricals_set_unknown"] == 1
    assert report["numeric_values_imputed"]["Response_Time_Minutes"] == 1
    assert report["numeric_values_imputed"]["Previous_Alarm_Count"] == 1
    assert report["changed"] is True
    assert cleaned.loc[0, "Severity"] == "High"


def test_clean_alarm_data_handles_nullable_string_dtype() -> None:
    df = pd.DataFrame(
        {
            "Timestamp": ["2025-01-01 00:00:00", "2025-01-01 00:01:00"],
            "Alarm_Type": pd.Series([" Pressure_Alarm ", pd.NA], dtype="string"),
            "Location": pd.Series(["Plant_A", "Plant_A"], dtype="string"),
            "Device_ID": pd.Series(["D001", "D001"], dtype="string"),
            "Severity": pd.Series(["high", "low"], dtype="string"),
            "Status": pd.Series(["Open", "Closed"], dtype="string"),
            "Root_Cause": pd.Series([pd.NA, "Process"], dtype="string"),
            "Department": pd.Series(["Ops", "Ops"], dtype="string"),
            "Duration_Minutes": [10, 20],
            "Response_Time_Minutes": [2, 3],
            "Frequency": [1, 2],
            "Previous_Alarm_Count": [0, 1],
        }
    )
    cleaned, report = clean_alarm_data_with_report(df)
    assert report["missing_categoricals_set_unknown"] == 2
    assert cleaned.loc[1, "Alarm_Type"] == "Unknown"
    assert cleaned.loc[0, "Root_Cause"] == "Unknown"


def test_backend_dockerfile_installs_pinned_runtime_with_openpyxl() -> None:
    repo = Path(__file__).resolve().parents[2]
    dockerfile = (repo / "docker" / "Dockerfile.backend").read_text(encoding="utf-8")
    assert "requirements-runtime.txt" in dockerfile
    runtime = (repo / "requirements-runtime.txt").read_text(encoding="utf-8")
    docker_runtime = (repo / "docker" / "runtime.txt").read_text(encoding="utf-8")
    for pkg in ("pandas==", "openpyxl=="):
        assert pkg in runtime
        assert pkg in docker_runtime


def test_load_verified_joblib_enforces_containment_and_sha256(tmp_path: Path) -> None:
    registry_dir = tmp_path / "models" / "registry"
    registry_dir.mkdir(parents=True)
    good = registry_dir / "toy.joblib"
    joblib.dump({"ok": True}, good)
    digest = sha256_file(good)

    outside = tmp_path / "models" / "outside.joblib"
    joblib.dump({"ok": False}, outside)

    manifest = registry_dir / "registry.json"
    manifest.write_text(
        json.dumps(
            {
                "models": [
                    {
                        "artifact_path": "models/registry/toy.joblib",
                        "artifact_sha256": digest,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    assert load_verified_joblib(
        good, registry_path=manifest, allowed_dir=registry_dir, root_dir=tmp_path
    ) == {"ok": True}

    with pytest.raises(ValueError, match="outside"):
        load_verified_joblib(
            outside, registry_path=manifest, allowed_dir=registry_dir, root_dir=tmp_path
        )

    unregistered = registry_dir / "unreg.joblib"
    joblib.dump({"ok": False}, unregistered)
    with pytest.raises(ValueError, match="not registered"):
        load_verified_joblib(
            unregistered, registry_path=manifest, allowed_dir=registry_dir, root_dir=tmp_path
        )

    joblib.dump({"tampered": True}, good)
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        load_verified_joblib(
            good, registry_path=manifest, allowed_dir=registry_dir, root_dir=tmp_path
        )


def test_legacy_services_fail_closed_without_token(monkeypatch: pytest.MonkeyPatch) -> None:
    from services.alarm_type_service.main import app as alarm_type_app
    from services.gateway.main import app as gateway_app
    from services.sequence_service.main import app as seq_app
    from services.severity_service.main import app as sev_app

    monkeypatch.delenv("DRISHYA_LEGACY_SERVICES_TOKEN", raising=False)
    for app_obj, path in [
        (gateway_app, "/v1/next-alarm/predictions"),
        (alarm_type_app, "/v1/alarm-types/predictions"),
        (sev_app, "/v1/severity/predictions"),
        (seq_app, "/v1/next-alarm/predictions"),
    ]:
        client = TestClient(app_obj)
        resp = client.post(path, json={})
        assert resp.status_code == 503

    monkeypatch.setenv("DRISHYA_LEGACY_SERVICES_TOKEN", "expected-token")
    client = TestClient(gateway_app)
    assert client.post("/v1/next-alarm/predictions", json={}).status_code == 401
    assert (
        client.post(
            "/v1/next-alarm/predictions",
            json={},
            headers={"X-Service-Token": "wrong-token"},
        ).status_code
        == 401
    )


def test_settings_validate_requires_auth_secret_outside_test(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AUTH_SECRET", raising=False)
    s = Settings()
    s.ENVIRONMENT = "DEVELOPMENT"
    s.AUTH_SECRET_EXPLICIT = False
    s.ALLOW_EPHEMERAL_SECRET = False
    s.SEED = False
    with pytest.raises(RuntimeError, match="AUTH_SECRET"):
        s.validate()

    s.ALLOW_EPHEMERAL_SECRET = True
    s.validate()

    s.ALLOW_EPHEMERAL_SECRET = False
    s.ENVIRONMENT = "TEST"
    s.validate()


def test_legacy_pbkdf2_increments_deprecation_counter(caplog: pytest.LogCaptureFixture) -> None:
    before = security.LEGACY_PBKDF2_VERIFICATIONS
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", b"pw", salt, 100000)
    stored = "$".join(base64.b64encode(v).decode() for v in (salt, digest))
    with caplog.at_level("WARNING"):
        assert security.verify_password("pw", stored) is True
    assert security.LEGACY_PBKDF2_VERIFICATIONS == before + 1
    assert "scheduled removal=" in caplog.text


def test_historical_filter_binds_sql_injection_payloads() -> None:
    payload = "X' OR 1=1; DROP TABLE historical_alarm_observations; --"
    flt = Filter(
        site_id="s1",
        tag=payload,
        alarm_group=payload,
        alarm_type=payload,
        plant_area=payload,
        revision_id=payload,
    )
    assert payload not in flt.where
    assert payload in flt.params
    with pytest.raises(ValueError, match="Unknown shift"):
        Filter(site_id="s1", shift="Shift 1' OR '1'='1")
