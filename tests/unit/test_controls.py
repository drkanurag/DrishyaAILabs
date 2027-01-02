import pandas as pd
import pytest

from backend.app.config import Settings
from backend.core.database import build_database_url
from backend.services.analytics import compute_chattering_tags, compute_flood_windows
from backend.services.prediction_service import get_model_registry
from src.evaluation.temporal_evaluation import select_threshold_on_validation
from src.features.chattering_features import build_point_in_time_matrix


def frame(minutes):
    return pd.DataFrame(
        dict(
            occurred_at_dt=[
                pd.Timestamp("2026-05-01", tz="UTC") + pd.Timedelta(minutes=i)
                for i in minutes
            ],
            state="ACTIVE",
            tag_name="T1",
            asset_id="A",
            console_id="C",
        )
    )


def test_windows():
    assert not compute_chattering_tags(frame([0, 1, 30.1]))
    assert compute_chattering_tags(frame([0, 1, 30]))[0]["peak_30m_repeats"] == 2
    f = frame([0, 1, 10, 30, 31, 34])
    result = compute_flood_windows(f, 3, 2, as_of=f.occurred_at_dt.max())
    assert (
        len(result) == 2 and result[0]["active"] and result[1]["duration_minutes"] == 1
    )
    f.loc[[1, 4], "console_id"] = "B"
    assert not compute_flood_windows(f, 3, 2)


def test_lifecycle_and_ties():
    f = frame([0, 1, 1, 2, 3]).rename(columns={"occurred_at_dt": "occurred_at"})
    f.loc[3, "state"] = "CLEARED"
    x = build_point_in_time_matrix(f)
    assert list(x.repeat_5m) == [0, 1, 1, 3, 3]
    assert list(x.active_alarm_duration) == [0, 1, 1, 2, 0]


@pytest.mark.parametrize("p", [[1, 1, 1], [0, 0, 0], [0.5, 0.5, 0.5]])
def test_reject_degenerate(p):
    with pytest.raises(ValueError):
        select_threshold_on_validation([0, 1, 1], p)


def test_registry_and_environment():
    assert (
        build_database_url("postgres://localhost/db")
        == "postgresql+psycopg://localhost/db"
    )
    cfg = Settings()
    cfg.ENVIRONMENT = "PRODUCTION"
    cfg.DATABASE_URL = "sqlite:///:memory:"
    with pytest.raises(RuntimeError):
        cfg.validate()
    data = get_model_registry()["models"]
    by_name = {m["model_name"]: m for m in data}
    assert not any(m["operational"] for m in data)
    for name in ("sagd_chattering_classifier", "chattering_early_warning"):
        assert by_name[name]["artifact_verified"], name
    assert by_name["alarm_type_classifier"]["deployment_status"] == "RETIRED"
    assert by_name["severity_classifier"]["deployment_status"] == "RETIRED"


def test_research_models_are_registered_verified_and_non_operational():
    data = get_model_registry()["models"]
    research = [m for m in data if m.get("deployment_status") == "RESEARCH_ONLY"]
    assert {m["model_name"] for m in research} == {
        f"sagd_research_{name}"
        for name in ("decision_tree", "logistic_regression", "random_forest", "xgboost")
    }
    assert all(m["artifact_verified"] and not m["operational"] for m in research)


def test_missing_or_wrong_sequence_schema(monkeypatch, tmp_path):
    from backend.services import prediction_service as service
    import json

    registry = service.get_model_registry()
    entries = [
        m for m in registry["models"] if m["model_name"] == "next_alarm_markov_sequence"
    ]
    assert len(entries) >= 2 and all(
        m["artifact_verified"] and m["dataset_verified"] for m in entries
    )
    entries[0]["artifact_path"] = "missing.json"
    entries[1]["feature_schema"] = ["wrong"]
    path = tmp_path / "registry.json"
    path.write_text(json.dumps({"models": entries}))
    monkeypatch.setattr(service, "REGISTRY_PATH", path)
    assert not any(
        m["artifact_verified"] for m in service.get_model_registry()["models"]
    )
