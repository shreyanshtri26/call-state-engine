from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.domain.status import Status


class EventIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: str
    call_id: str
    status: Status
    timestamp: datetime
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("event_id", "call_id")
    @classmethod
    def identifiers_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be blank")
        return value

    @field_validator("timestamp")
    @classmethod
    def timestamp_must_be_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("timestamp must include a timezone")
        return value.astimezone(timezone.utc)


class EventOut(BaseModel):
    event_id: str
    call_id: str
    status: str
    timestamp: datetime
    duplicate: bool


class StateOut(BaseModel):
    call_id: str
    status: str
    timestamp: datetime
    event_id: str
    metadata: dict[str, Any]
    event_count: int
    revision: int


class EventRecordOut(BaseModel):
    event_id: str
    call_id: str
    status: str
    timestamp: datetime
    metadata: dict[str, Any]
    received_at: datetime
