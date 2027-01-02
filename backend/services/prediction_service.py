"""Model registry, point-in-time chattering prediction, Markov next-alarm, and drift monitoring."""

from __future__ import annotations

import copy
import hashlib
import json
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

import pandas as pd

from backend.core.database import get_conn
from src.features.chattering_features import build_chattering_features
from src.sequence.sequence_service import SequenceModelService

ROOT_DIR = Path(__file__).resolve().parents[2]
REGISTRY_PATH = ROOT_DIR / "models" / "registry" / "registry.json"
CHATTERING_MODEL_PATH = ROOT_DIR / "models" / "registry" / "chattering_pit_v2.joblib"


@lru_cache(maxsize=128)
def _cached_digest(path_str: str, size: int, mtime_ns: int, as_text: bool) -> str:
    """Hash a file once per (path, size, mtime) so registry checks stay cheap."""
    digest = hashlib.sha256()
    if as_text:
        digest.update(Path(path_str).read_text(encoding="utf8").encode())
    else:
        with Path(path_str).open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
    return digest.hexdigest()


def file_digest(path: Path, *, as_text: bool | None = None) -> str:
    """Return a cached SHA-256 digest; JSON artifacts keep the text convention."""
    stat = path.stat()
    if as_text is None:
        as_text = path.suffix == ".json"
    return _cached_digest(str(path.resolve()), stat.st_size, stat.st_mtime_ns, as_text)


def _digest_matches(
    path: Path, expected: str | None, *, as_text: bool | None = None
) -> bool:
    try:
        return file_digest(path, as_text=as_text) == expected
    except OSError:
        return False


@lru_cache(maxsize=32)
def read_json_cached(path_str: str, size: int, mtime_ns: int) -> dict[str, Any]:
    return json.loads(Path(path_str).read_text(encoding="utf-8"))


def read_json(path: Path) -> dict[str, Any]:
    stat = path.stat()
    return copy.deepcopy(
        read_json_cached(str(path.resolve()), stat.st_size, stat.st_mtime_ns)
    )


def get_model_registry() -> dict[str, Any]:
    if REGISTRY_PATH.exists():
        data = read_json(REGISTRY_PATH)
        for m in data["models"]:
            path = ROOT_DIR / m["artifact_path"]
            m["artifact_verified"] = path.is_file() and _digest_matches(
                path, m.get("artifact_sha256")
            )
            dataset_path = ROOT_DIR / m["training_dataset"]
            m["dataset_available"] = dataset_path.is_file()
            m["dataset_verified"] = m["dataset_available"] and _digest_matches(
                dataset_path, m.get("dataset_sha256"), as_text=True
            )
            if (
                m["model_name"] == "next_alarm_markov_sequence"
                and m["artifact_verified"]
            ):
                try:
                    obj = read_json(path)
                    m["artifact_verified"] = (
                        m["feature_schema"] == ["alarm_type", "asset_id", "occurred_at"]
                        and obj["model_version"] == m["model_version"]
                        and all(
                            set(row) == set(obj["states"])
                            and all(0 <= p <= 1 for p in row.values())
                            and abs(sum(row.values()) - 1) < 1e-6
                            for row in obj["plant_probability_matrix"].values()
                        )
                    )
                except (KeyError, ValueError, TypeError, AttributeError):
                    m["artifact_verified"] = False
            m["operational"] = False
        return data
    return {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "models": [],
        "warning": "Model registry not yet populated; run src.models.train_v2.",
    }


def predict_chattering_for_tag(
    site_id: str,
    tag_name: str,
    asset_id: str,
    console_id: str | None = None,
    cutoff: datetime | None = None,
) -> dict[str, Any]:
    cutoff_ts = pd.Timestamp(cutoff or datetime.now(timezone.utc))
    cutoff_ts = pd.to_datetime(cutoff_ts, utc=True)

    with get_conn() as conn:
        rows = conn.execute(
            """SELECT event_id, site_id, asset_id, console_id, tag_name, alarm_type, state, priority, occurred_at, received_at
               FROM alarm_events
               WHERE site_id = :p0 AND occurred_at>=:p1 AND occurred_at<:p2
                 AND received_at<=:p2
               ORDER BY occurred_at ASC, received_at ASC, event_id ASC""",
            (
                site_id,
                (cutoff_ts - timedelta(hours=24)).isoformat(),
                cutoff_ts.isoformat(),
            ),
        ).fetchall()

    events_df = (
        pd.DataFrame([dict(r) for r in rows])
        if rows
        else pd.DataFrame(
            columns=[
                "event_id",
                "site_id",
                "asset_id",
                "console_id",
                "tag_name",
                "alarm_type",
                "state",
                "priority",
                "occurred_at",
                "received_at",
            ]
        )
    )

    feats = build_chattering_features(
        events_df,
        cutoff=cutoff_ts,
        tag_name=tag_name,
        asset_id=asset_id,
        console_id=console_id,
    )

    # Data freshness is measured against the analysis cutoff and the selected
    # tag scope, never against wall-clock time.
    freshness_minutes: float | None = None
    scoped = events_df[
        (events_df["tag_name"] == tag_name) & (events_df["asset_id"] == asset_id)
    ]
    if console_id is not None:
        scoped = scoped[scoped["console_id"] == console_id]
    if not scoped.empty:
        latest_ts = pd.to_datetime(
            scoped["occurred_at"], errors="coerce", utc=True, format="mixed"
        ).max()
        if pd.notna(latest_ts):
            freshness_minutes = round(
                max(
                    (
                        cutoff_ts.to_pydatetime() - latest_ts.to_pydatetime()
                    ).total_seconds()
                    / 60.0,
                    0.0,
                ),
                2,
            )

    # No eligible forecasting artifact. Return only the observable cadence rule.
    is_chattering_predicted = feats["repeat_30m"] >= 3
    model_version = "observed-cadence-v1"
    # Report directly relevant evidence without claiming feature attribution.
    contributing = [
        {"feature": key, "value": feats[key]}
        for key in (
            "repeat_1m",
            "repeat_5m",
            "repeat_10m",
            "repeat_30m",
            "repeat_60m",
            "minutes_since_previous",
        )
    ]
    return {
        "tag_name": tag_name,
        "asset_id": asset_id,
        "prediction": "CHATTERING_OBSERVED"
        if is_chattering_predicted
        else "INSUFFICIENT_REPEATS",
        "is_chattering_predicted": is_chattering_predicted,
        "confidence": None,
        "operational": False,
        "threshold": 3,
        "prediction_horizon": "Previous 30 minutes",
        "contributing_features": contributing,
        "historical_evidence": {
            "repeat_10m": feats.get("repeat_10m", 0),
            "repeat_30m": feats.get("repeat_30m", 0),
            "repeat_60m": feats.get("repeat_60m", 0),
            "minutes_since_previous": round(
                float(feats.get("minutes_since_previous", 0.0)), 2
            ),
        },
        "model_version": model_version,
        "data_freshness_minutes": freshness_minutes,
        "limitations": "Historical rule only. Three activations in 30 minutes. No validated forecast or probability.",
    }


def sequence_history(site):
    with get_conn() as db:
        return [
            dict(r)
            for r in db.execute(
                """SELECT c.id,c.actor,c.reason,c.created_at,m.version FROM model_choices c
        LEFT JOIN model_registry m ON m.model_id=c.model_id AND m.site_id=c.site_id
        WHERE c.site_id=:p0 ORDER BY c.id DESC LIMIT 50""",
                (site,),
            )
        ]


def selected_version(site):
    from backend.app.config import settings

    if settings.ENVIRONMENT != "SIMULATION":
        return None
    history = sequence_history(site)
    return history[0]["version"] if history else "2.0.0"


def predict_next_alarm(
    current_alarm_type: str, asset_id: str | None = None, top_k: int = 3
) -> dict[str, Any]:
    from fastapi import HTTPException

    from backend.core.database import current_site

    version = selected_version(current_site.get())
    if not version:
        raise HTTPException(
            409, "Experimental sequence estimates disabled for this site"
        )
    record = next(
        (
            m
            for m in get_model_registry()["models"]
            if m["model_name"] == "next_alarm_markov_sequence"
            and m["model_version"] == version
            and m["deployment_status"] == "EXPERIMENTAL"
        ),
        None,
    )
    if not record or not record["artifact_verified"] or not record["dataset_verified"]:
        raise HTTPException(503, "Sequence artifact unavailable or unverified")
    svc = SequenceModelService(ROOT_DIR / record["artifact_path"])
    # Legacy pressure category maps directly to the dataset's Pressure_Alarm label.
    category = (
        "Pressure_Alarm" if current_alarm_type == "Pressure" else current_alarm_type
    )
    result = svc.predict_next(
        current_alarm_type=category, asset_id=asset_id, top_k=top_k
    )

    result["requested_alarm_type"] = current_alarm_type
    if not result["support_sufficient"]:
        raise ValueError("Insufficient transition support")
    return result


MINIMUM_VERIFIED_OUTCOMES = 5


def model_status(
    *,
    enabled: bool,
    available: bool,
    verified_samples: int,
    minimum_samples: int,
    degradation: bool | None,
) -> str:
    """Classify model health from verified outcomes, not raw operator feedback."""
    if not enabled:
        return "MODEL_DISABLED"
    if not available:
        return "MODEL_UNAVAILABLE"
    if verified_samples < minimum_samples:
        return "INSUFFICIENT_VERIFIED_DATA"
    if degradation is None:
        return "NOT_EVALUATED"
    return "PERFORMANCE_DEGRADATION" if degradation else "NO_MEASURED_DEGRADATION"


def get_drift_status(site_id: str) -> dict[str, Any]:
    """Report model health. Unverified operator feedback is not drift evidence."""
    with get_conn() as conn:
        fb_rows = conn.execute(
            "SELECT feedback_category, COUNT(*) as cnt FROM operator_feedback WHERE site_id = :p0 AND target_type='PREDICTION' GROUP BY feedback_category",
            (site_id,),
        ).fetchall()
        latest_ev = conn.execute(
            "SELECT MAX(occurred_at) as max_ts, COUNT(*) as cnt FROM alarm_events WHERE site_id = :p0",
            (site_id,),
        ).fetchone()
        verified = conn.execute(
            "SELECT COUNT(*) AS cnt FROM operator_feedback WHERE site_id = :p0 AND target_type='PREDICTION' AND verified_outcome IS TRUE",
            (site_id,),
        ).fetchone()

    fb_counts = {r["feedback_category"]: int(r["cnt"]) for r in fb_rows}
    total_fb = sum(fb_counts.values())
    neg_fb = fb_counts.get("PREDICTION_INCORRECT", 0) + fb_counts.get("FALSE_ALERT", 0)
    false_alert_ratio = round(neg_fb / total_fb, 3) if total_fb > 0 else None
    verified_samples = int(verified["cnt"]) if verified else 0

    registry = get_model_registry()
    chattering_enabled = any(
        m.get("model_name") in {"chattering_pit", "chattering_pit_v2"}
        and bool(m.get("operational"))
        for m in registry.get("models", [])
    )
    return {
        "site_id": site_id,
        "latest_event_at": latest_ev["max_ts"] if latest_ev else None,
        "total_events_stored": int(latest_ev["cnt"]) if latest_ev else 0,
        "operator_feedback_counts": fb_counts,
        "false_alert_feedback_ratio": false_alert_ratio,
        "feedback_is_drift_evidence": False,
        "verified_outcome_samples": verified_samples,
        "minimum_verified_samples": MINIMUM_VERIFIED_OUTCOMES,
        "drift_status": model_status(
            enabled=chattering_enabled,
            available=CHATTERING_MODEL_PATH.is_file(),
            verified_samples=verified_samples,
            minimum_samples=MINIMUM_VERIFIED_OUTCOMES,
            degradation=None,
        ),
        "retraining_policy": "Automatic retraining on unverified feedback is disabled; requires verified outcome review.",
    }
