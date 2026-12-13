"""Canonical Pydantic schemas for alarm events, auth, multi-site governance, incidents, predictions, and Copilot."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class AlarmEventInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_event_id: str = Field(..., min_length=1, max_length=128)
    site_id: str = Field(..., min_length=1, max_length=64)
    asset_id: str | None = Field(default=None, max_length=64)
    console_id: str | None = Field(default=None, max_length=64)
    tag_name: str = Field(..., min_length=1, max_length=128)
    alarm_type: str = Field(..., min_length=1, max_length=64)
    state: Literal["ACTIVE", "CLEARED", "ACKNOWLEDGED"]
    priority: str | None = Field(default="MEDIUM", max_length=32)
    message: str | None = Field(default=None, max_length=500)
    occurred_at: datetime
    raw_payload: dict[str, Any] = Field(default_factory=dict)

    @field_validator("occurred_at")
    @classmethod
    def validate_timestamp(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("Timezone-aware timestamps are required")
        return value.astimezone(timezone.utc)


class IncidentCreate(BaseModel):
    site_id: str = "sagd-demo-01"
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
    root_cause_status: Literal["HYPOTHESIS", "CONFIRMED", "RULED_OUT"] | None = None
    confirmed_root_cause: str | None = None


class InvestigationRequest(BaseModel):
    site_id: str = "sagd-demo-01"
    question: str = Field(..., min_length=3, max_length=1000)
    incident_id: str | None = None


class FeedbackCreate(BaseModel):
    site_id: str = "sagd-demo-01"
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
    site_id: str = "sagd-demo-01"
    tag_name: str = Field(..., min_length=1, max_length=128)
    asset_id: str = Field(..., min_length=1, max_length=64)
    console_id: str | None = None
    cutoff: datetime | None = None


class RationalizationCreate(BaseModel):
    site_id: str = "sagd-demo-01"
    tag_name: str = Field(..., min_length=1, max_length=128)
    current_priority: str = Field(..., min_length=1, max_length=32)
    proposed_priority: str = Field(..., min_length=1, max_length=32)
    justification: str = Field(..., min_length=5, max_length=2000)
    impact_analysis: str | None = None


class RationalizationReview(BaseModel):
    status: Literal["PENDING_REVIEW", "APPROVED", "REJECTED", "IMPLEMENTED_MANUALLY"]
    review_note: str | None = None


class WhatIfSimulationRequest(BaseModel):
    site_id: str = "sagd-demo-01"
    suppress_chattering_window_minutes: int = Field(default=5, ge=0, le=60)
    min_on_delay_seconds: int = Field(default=10, ge=0, le=300)
    exclude_tags: list[str] = Field(default_factory=list)
    group_by_asset: bool = False
    response_strategy: Literal["STANDARD", "SUPPRESS_LOW", "ESCALATE_CRITICAL"] = "STANDARD"
    hours: int = Field(default=24, ge=1, le=720)


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=128)
    password: str = Field(..., min_length=1, max_length=256)


class PasswordChangeRequest(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=256)
    new_password: str = Field(..., min_length=8, max_length=256)


class PasswordResetRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=128)


class PasswordResetConfirmRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=128)
    reset_token: str = Field(..., min_length=8, max_length=256)
    new_password: str = Field(..., min_length=8, max_length=256)


class UserCreateRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=128)
    full_name: str = Field(..., min_length=2, max_length=255)
    email: str | None = Field(default=None, max_length=255)
    role_name: Literal["operator", "engineer", "admin"] = "operator"
    password: str = Field(..., min_length=8, max_length=256)
    site_ids: list[str] = Field(default_factory=lambda: ["sagd-demo-01"])


class UserUpdateRequest(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=255)
    role_name: Literal["operator", "engineer", "admin"] | None = None
    is_active: bool | None = None
    site_ids: list[str] | None = None
    revoke_sessions: bool = False


class SiteConfigUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=255)
    flood_entry_threshold: int | None = Field(default=None, ge=3, le=100)
    flood_exit_threshold: int | None = Field(default=None, ge=1, le=50)
    chattering_min_repeats_30m: int | None = Field(default=None, ge=2, le=50)


class ShiftHandoverApproveRequest(BaseModel):
    report_id: str | None = None
    shift_name: str = "Day Shift (06:00-14:00)"
    hours: int = Field(default=8, ge=1, le=24)
    approval_note: str | None = None
