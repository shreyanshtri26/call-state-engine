from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import logging
import os
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from app.domain.status import Status, rank_for
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import DateTime, Integer, String, case, create_engine, func, select, text, tuple_
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.sqlite import JSON as SQLiteJSON
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

DATABASE_URL = "postgresql+psycopg://postgres:postgres@localhost:5432/call_state"
logger = logging.getLogger(__name__)


class Base(DeclarativeBase):
    pass


class WebhookEvent(Base):
    __tablename__ = "webhook_events"

    event_id: Mapped[str] = mapped_column(String(255), primary_key=True)
    call_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column("metadata", JSONB().with_variant(SQLiteJSON, "sqlite"), nullable=False, default=dict)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class CallState(Base):
    __tablename__ = "call_states"

    call_id: Mapped[str] = mapped_column(String(255), primary_key=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    event_id: Mapped[str] = mapped_column(String(255), nullable=False)
    status_rank: Mapped[int] = mapped_column(Integer, nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column("metadata", JSONB().with_variant(SQLiteJSON, "sqlite"), nullable=False, default=dict)
    event_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())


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


def make_engine(url: str) -> Engine:
    return create_engine(url, pool_pre_ping=True)


def create_app(engine: Engine | None = None, *, create_schema: bool = True) -> FastAPI:
    database = engine or make_engine(os.environ.get("DATABASE_URL", DATABASE_URL))
    if create_schema:
        Base.metadata.create_all(database)

    app = FastAPI(title="Call State API", version="1.0.0")
    app.state.engine = database

    @app.post("/webhooks/calls", response_model=EventOut, status_code=200)
    @app.post("/webhooks/call-status", response_model=EventOut, status_code=200)
    def ingest_event(event: EventIn) -> EventOut:
        payload = event.model_dump(mode="json")
        payload_hash = hashlib.sha256(
            json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        ).hexdigest()
        insert = pg_insert if database.dialect.name == "postgresql" else sqlite_insert
        incoming_rank = rank_for(event.status)

        with Session(database) as session, session.begin():
            event_insert = insert(WebhookEvent).values(
                event_id=event.event_id,
                call_id=event.call_id,
                status=event.status,
                timestamp=event.timestamp,
                metadata_json=event.metadata,
                payload_hash=payload_hash,
            ).on_conflict_do_nothing(index_elements=[WebhookEvent.event_id]).returning(WebhookEvent.event_id)
            inserted_id = session.execute(event_insert).scalar_one_or_none()
            if inserted_id is None:
                original = session.get(WebhookEvent, event.event_id)
                if original and original.payload_hash != payload_hash:
                    logger.warning("event_payload_conflict", extra={"event_id": event.event_id, "call_id": event.call_id})
                return EventOut(event_id=event.event_id, call_id=event.call_id, status=event.status, timestamp=event.timestamp, duplicate=True)

            candidate = insert(CallState).values(
                call_id=event.call_id,
                status=event.status,
                timestamp=event.timestamp,
                event_id=event.event_id,
                status_rank=incoming_rank,
                metadata_json=event.metadata,
                event_count=1,
                revision=1,
            )
            excluded = candidate.excluded
            wins = tuple_(excluded.status_rank, excluded.timestamp, excluded.event_id) > tuple_(
                CallState.status_rank, CallState.timestamp, CallState.event_id
            )
            state_upsert = candidate.on_conflict_do_update(
                index_elements=[CallState.call_id],
                set_={
                    "status": case((wins, excluded.status), else_=CallState.status),
                    "timestamp": case((wins, excluded.timestamp), else_=CallState.timestamp),
                    "event_id": case((wins, excluded.event_id), else_=CallState.event_id),
                    "status_rank": case((wins, excluded.status_rank), else_=CallState.status_rank),
                    "metadata": case((wins, excluded["metadata"]), else_=CallState.metadata_json),
                    "event_count": CallState.event_count + 1,
                    "revision": case((wins, CallState.revision + 1), else_=CallState.revision),
                    "updated_at": case((wins, func.now()), else_=CallState.updated_at),
                },
            )
            session.execute(state_upsert)

        return EventOut(event_id=event.event_id, call_id=event.call_id, status=event.status, timestamp=event.timestamp, duplicate=False)

    @app.get("/calls/{call_id}", response_model=StateOut)
    def get_call(call_id: str) -> StateOut:
        with Session(database) as session:
            state = session.get(CallState, call_id)
            if state is None:
                raise HTTPException(status_code=404, detail="call not found")
            return StateOut(call_id=state.call_id, status=state.status, timestamp=state.timestamp, event_id=state.event_id, metadata=state.metadata_json, event_count=state.event_count, revision=state.revision)

    @app.get("/calls/{call_id}/events", response_model=list[EventRecordOut])
    def get_call_events(
        call_id: str,
        limit: int = Query(default=100, ge=1, le=500),
        offset: int = Query(default=0, ge=0),
    ) -> list[EventRecordOut]:
        with Session(database) as session:
            rows = session.scalars(
                select(WebhookEvent)
                .where(WebhookEvent.call_id == call_id)
                .order_by(WebhookEvent.timestamp.asc(), WebhookEvent.event_id.asc())
                .offset(offset)
                .limit(limit)
            ).all()
            return [
                EventRecordOut(
                    event_id=row.event_id,
                    call_id=row.call_id,
                    status=row.status,
                    timestamp=row.timestamp,
                    metadata=row.metadata_json,
                    received_at=row.received_at,
                )
                for row in rows
            ]

    @app.get("/healthz")
    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz")
    def readiness() -> dict[str, str]:
        try:
            with Session(database) as session:
                session.execute(text("SELECT 1"))
        except SQLAlchemyError as exc:
            logger.error("database_readiness_failed", exc_info=exc)
            raise HTTPException(status_code=503, detail="database unavailable") from exc
        return {"status": "ready"}

    return app


app = create_app(create_schema=False)
