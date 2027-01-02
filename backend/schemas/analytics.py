from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field, field_serializer


class PriorityMetric(BaseModel):
    count: int = Field(ge=0)
    pct: float = Field(ge=0, le=100)


class OverviewKPIs(BaseModel):
    active_alarms: int = Field(ge=0)
    critical_alarms: int = Field(ge=0)
    unacknowledged_alarms: int = Field(default=0, ge=0)
    flood_windows: int = Field(ge=0)
    chattering_tags: int = Field(ge=0)
    open_incidents: int = Field(ge=0)


class HourlyMetric(BaseModel):
    time: datetime
    total: int = Field(ge=0)
    high: int = Field(ge=0)
    medium: int = Field(ge=0)
    low: int = Field(ge=0)

    @field_serializer("time", when_used="json")
    def serialize_time(self, value: datetime) -> str:
        return value.isoformat()


class ConsoleWorkload(BaseModel):
    console_id: str
    total_alarms: int = Field(ge=0)
    alarms_per_hour: float = Field(ge=0)
    isa18_status: str


class UnresolvedAlarm(BaseModel):
    instance_id: str
    event_id: str
    asset_id: str | None
    console_id: str | None
    tag_name: str
    priority: str | None
    message: str | None
    state: str
    occurred_at: datetime
    provenance: str
    acknowledged_at: datetime | None


class OverviewResponse(BaseModel):
    site_id: str
    environment: str
    last_updated: datetime
    kpis: OverviewKPIs
    priority_distribution: dict[str, PriorityMetric]
    timeline: list[HourlyMetric]
    console_workload: list[ConsoleWorkload]
    plant_risk_score: int = Field(ge=0, le=100)
    risk_contributions: dict[str, int]
    previous_activations: int = Field(ge=0)
    activations: int = Field(ge=0)
    risk_explanation: str
    plant_risk_level: str
    is_simulation: bool
    unresolved_unack_total: int = Field(default=0, ge=0)
    unresolved_unack: list[UnresolvedAlarm] = Field(default_factory=list)

    @field_serializer("last_updated", when_used="json")
    def serialize_last_updated(self, value: datetime) -> str:
        return value.isoformat()


class OperatorQueuePage(BaseModel):
    total: int = Field(ge=0)
    limit: int = Field(ge=1)
    offset: int = Field(ge=0)
    items: list[UnresolvedAlarm] = Field(default_factory=list)


class FloodWindow(BaseModel):
    console_id: str
    start_time: datetime
    window_start: datetime
    end_time: datetime
    active: bool
    duration_minutes: float = Field(ge=0)
    alarm_count: int = Field(ge=0)
    peak_10m_rate: int = Field(ge=0)
    entry: int = Field(ge=1)
    exit_count: int = Field(ge=0)
    episode: int = Field(ge=1)
    affected_tags: list[str]
    affected_assets: list[str]
    priorities: dict[str, int]
    repeated_alarm_contribution_pct: float = Field(ge=0, le=100)

    @field_serializer("start_time", "window_start", "end_time", when_used="json")
    def serialize_times(self, value: datetime) -> str:
        return value.isoformat()


class FloodsResponse(BaseModel):
    site_id: str
    isa18_threshold_per_10m: int = Field(ge=1)
    flood_windows: list[FloodWindow]
    total_floods: int = Field(ge=0)


class ChatteringTag(BaseModel):
    tag_name: str
    asset_id: str | None
    console_id: str | None
    total_events: int = Field(ge=0)
    peak_30m_repeats: int = Field(ge=0)
    repeated_occurrences: int = Field(ge=0)
    avg_interval_minutes: float = Field(ge=0)


class ChatteringResponse(BaseModel):
    site_id: str
    chattering_tags: list[ChatteringTag]
    count: int = Field(ge=0)


class BadActor(BaseModel):
    tag_name: str
    asset_id: str | None
    console_id: str | None
    alarm_type: str
    occurrences: int = Field(ge=0)
    repeats: int = Field(ge=0)
    repeat_ratio: float = Field(ge=0, le=1)
    priorities: dict[str, int]
    volume_pct: float = Field(ge=0, le=100)
    cumulative_pct: float = Field(ge=0, le=100)
    recurrence_rate_per_hour: float = Field(ge=0)
    avg_recurrence_interval_min: float = Field(ge=0)
    flood_contributor: bool
    previous: int = Field(ge=0)
    closed_minutes: float | None
    since_implementation: int | None
    high_priority_count: int = Field(ge=0)


class BadActorsResponse(BaseModel):
    site_id: str
    bad_actors: list[BadActor]
