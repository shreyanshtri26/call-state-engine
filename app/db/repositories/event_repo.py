from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.db.models_orm import WebhookEvent
from app.domain.schemas import EventIn


def insert_if_new(session: Session, event: EventIn, payload_hash: str) -> bool:
    dialect_insert = pg_insert if session.bind.dialect.name == "postgresql" else sqlite_insert
    statement = dialect_insert(WebhookEvent).values(
        event_id=event.event_id,
        call_id=event.call_id,
        status=event.status,
        timestamp=event.timestamp,
        metadata_json=event.metadata,
        payload_hash=payload_hash,
    ).on_conflict_do_nothing(index_elements=[WebhookEvent.event_id]).returning(WebhookEvent.event_id)
    return session.execute(statement).scalar_one_or_none() is not None


def get_event(session: Session, event_id: str) -> WebhookEvent | None:
    return session.get(WebhookEvent, event_id)


def list_events(session: Session, call_id: str, limit: int, offset: int) -> list[WebhookEvent]:
    return list(session.scalars(
        select(WebhookEvent)
        .where(WebhookEvent.call_id == call_id)
        .order_by(WebhookEvent.timestamp.asc(), WebhookEvent.event_id.asc())
        .offset(offset)
        .limit(limit)
    ).all())
