"""Canonical Pydantic schemas for alarm events, incidents, predictions, and governance."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator


class AlarmEventInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_event_id: str = Field(..., min_length=1, max_length=128)
    site_id: str = Field(..., min_length=1, max_length=64)
    asset_id: str | None = Field(default=None, max_length=64)
    console_id: str | None = Field(default=None, max_length=64)
    tag_name: str = Field(..., min_length=1, max_length=128)
    alarm_type: str = Field(..., min_length=1, max_length=64)
    state: Literal["ACTIVE", "CLEARED", "ACKNOWLEDGED"]
    priority: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"] = "MEDIUM"
    message: str | None = Field(default=None, max_length=500)
    occurred_at: datetime
    raw_payload: dict[str, Any] = Field(default_factory=dict)

    @field_validator("site_id", "asset_id", "console_id", "tag_name", "alarm_type")
    @classmethod
    def validate_identity_field(cls, value: str | None, info) -> str | None:
        if info.field_name in {"asset_id", "console_id"} and value is not None:
            if not value.strip():
                return None
        return value

    @field_validator("occurred_at")
    @classmethod
    def validate_timestamp(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("Timezone-aware timestamps are required")
        return value.astimezone(timezone.utc)


class IncidentCreate(BaseModel):
    site_id: str
    title: str = Field(..., min_length=3, max_length=200)
    summary: str | None = None
    severity: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"] = "MEDIUM"
    asset_id: str | None = None
    assigned_to: str | None = None
    event_ids: list[str] = Field(default_factory=list)


class IncidentUpdate(BaseModel):
    status: Literal["OPEN", "INVESTIGATING", "MITIGATED", "CLOSED"] | None = None
    assigned_to: str | None = None
    summary: str | None = None


class InvestigationContext(BaseModel):
    section: str | None = Field(default=None, max_length=64)
    revision_id: str | None = Field(default=None, max_length=64)
    date_start: str | None = Field(default=None, max_length=32)
    date_end: str | None = Field(default=None, max_length=32)
    alarm_type: str | None = Field(default=None, max_length=32)
    tag_name: str | None = Field(default=None, max_length=128)
    plant_area: str | None = Field(default=None, max_length=32)
    alarm_group: str | None = Field(default=None, max_length=64)


class InvestigationRequest(BaseModel):
    site_id: str
    question: str = Field(..., min_length=3, max_length=1000)
    context: InvestigationContext | None = None


class FeedbackCreate(BaseModel):
    site_id: str
    target_type: Literal["PREDICTION", "COPILOT", "FLOOD_ALERT", "BAD_ACTOR"]
    target_id: str = Field(..., min_length=1, max_length=128)
    feedback_category: Literal[
        "PREDICTION_CORRECT",
        "PREDICTION_INCORRECT",
        "FALSE_ALERT",
        "USEFUL_RECOMMENDATION",
        "IRRELEVANT_RECOMMENDATION",
        "MISSING_CONTEXT",
    ]
    notes: str | None = Field(default=None, max_length=1000)


class ChatteringPredictionRequest(BaseModel):
    site_id: str
    tag_name: str = Field(..., min_length=1, max_length=128)
    asset_id: str = Field(..., min_length=1, max_length=64)
    console_id: str | None = None
    cutoff: AwareDatetime | None = None


class RationalizationCreate(BaseModel):
    site_id: str
    tag_name: str = Field(..., min_length=1, max_length=128)
    canonical_alarm_id: str | None = Field(default=None, max_length=128)
    asset_id: str | None = Field(default=None, max_length=64)
    console_id: str | None = Field(default=None, max_length=64)
    alarm_type: str | None = Field(default=None, max_length=64)
    current_priority: str = Field(..., min_length=1, max_length=32)
    proposed_priority: str = Field(..., min_length=1, max_length=32)
    justification: str = Field(..., min_length=5, max_length=2000)
    impact_analysis: str | None = None


class RationalizationReview(BaseModel):
    status: Literal["PENDING_REVIEW", "APPROVED", "REJECTED", "IMPLEMENTED_MANUALLY"]
    review_note: str | None = None


class WhatIfSimulationRequest(BaseModel):
    site_id: str
    suppress_chattering_window_minutes: int = Field(default=5, ge=0, le=60)
    min_on_delay_seconds: int = Field(default=10, ge=0, le=300)
    exclude_tags: list[str] = Field(default_factory=list, max_length=500)
    group_seconds: int = Field(default=0, ge=0, le=600)
    baseline_seconds: int | None = Field(default=None, ge=1, le=3600)
    proposed_seconds: int | None = Field(default=None, ge=1, le=3600)
    end: AwareDatetime | None = None
    hours: int = Field(default=24, ge=1, le=720)


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)
