from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field, field_serializer


class AlarmEventResponse(BaseModel):
    event_id: str
    source_event_id: str
    site_id: str
    asset_id: str | None
    console_id: str | None
    tag_name: str
    alarm_type: str
    state: str
    priority: str | None
    message: str | None
    acknowledged_by: str | None
    acknowledged_at: datetime | None
    occurred_at: datetime
    received_at: datetime
    provenance: str

    @field_serializer("acknowledged_at", when_used="json")
    def serialize_acknowledged_at(self, value: datetime | None) -> str | None:
        return value.isoformat() if value is not None else None

    @field_serializer("occurred_at", "received_at", when_used="json")
    def serialize_event_times(self, value: datetime) -> str:
        return value.isoformat()


class EventPage(BaseModel):
    total: int = Field(ge=0)
    limit: int = Field(ge=1)
    offset: int = Field(ge=0)
    next_cursor_time: str | None = None
    next_cursor_id: str | None = None
    items: list[AlarmEventResponse]
