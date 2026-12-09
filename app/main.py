from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import FastAPI, HTTPException
from app.domain.projector import Projection, should_apply
from app.domain.status import Status, rank_for
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import DateTime, Integer, String, create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.sqlite import JSON as SQLiteJSON
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

DATABASE_URL = "postgresql+psycopg://postgres:postgres@localhost:5432/call_state"


class Base(DeclarativeBase):
    pass


class WebhookEvent(Base):
    __tablename__ = "webhook_events"

    event_id: Mapped[str] = mapped_column(String(255), primary_key=True)
    call_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column("metadata", JSONB().with_variant(SQLiteJSON, "sqlite"), nullable=False, default=dict)


class CallState(Base):
    __tablename__ = "call_states"

    call_id: Mapped[str] = mapped_column(String(255), primary_key=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    event_id: Mapped[str] = mapped_column(String(255), nullable=False)
    status_rank: Mapped[int] = mapped_column(Integer, nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)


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
    revision: int


def make_engine(url: str) -> Engine:
    return create_engine(url, pool_pre_ping=True)


def create_app(engine: Engine | None = None, *, create_schema: bool = True) -> FastAPI:
    database = engine or make_engine(__import__("os").environ.get("DATABASE_URL", DATABASE_URL))
    if create_schema:
        Base.metadata.create_all(database)

    app = FastAPI(title="Call State API", version="1.0.0")
    app.state.engine = database

    @app.post("/webhooks/call-status", response_model=EventOut, status_code=202)
    def ingest_event(event: EventIn) -> EventOut:
        with Session(database) as session, session.begin():
            existing = session.get(WebhookEvent, event.event_id)
            if existing:
                if (existing.call_id, existing.status, existing.timestamp) != (event.call_id, event.status, event.timestamp):
                    raise HTTPException(status_code=409, detail="event_id was already used for a different event")
                return EventOut(event_id=event.event_id, call_id=event.call_id, status=event.status, timestamp=event.timestamp, duplicate=True)

            session.add(WebhookEvent(event_id=event.event_id, call_id=event.call_id, status=event.status, timestamp=event.timestamp, metadata_json=event.metadata))
            state = session.get(CallState, event.call_id)
            if state is None:
                session.add(CallState(call_id=event.call_id, status=event.status, timestamp=event.timestamp, event_id=event.event_id, status_rank=rank_for(event.status)))
            elif should_apply(
                Projection(state.status, state.timestamp, state.event_id),
                Projection(event.status, event.timestamp, event.event_id),
            ):
                state.status = event.status
                state.timestamp = event.timestamp
                state.event_id = event.event_id
                state.status_rank = rank_for(event.status)
                state.revision += 1

        return EventOut(event_id=event.event_id, call_id=event.call_id, status=event.status, timestamp=event.timestamp, duplicate=False)

    @app.get("/calls/{call_id}", response_model=StateOut)
    def get_call(call_id: str) -> StateOut:
        with Session(database) as session:
            state = session.get(CallState, call_id)
            if state is None:
                raise HTTPException(status_code=404, detail="call not found")
            return StateOut(call_id=state.call_id, status=state.status, timestamp=state.timestamp, event_id=state.event_id, revision=state.revision)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app(create_schema=False)
