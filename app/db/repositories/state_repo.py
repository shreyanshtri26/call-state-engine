from sqlalchemy import case, func, tuple_
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.db.models_orm import CallState
from app.domain.schemas import EventIn
from app.domain.status import rank_for


def upsert_state(session: Session, event: EventIn) -> None:
    dialect_insert = pg_insert if session.bind.dialect.name == "postgresql" else sqlite_insert
    candidate = dialect_insert(CallState).values(
        call_id=event.call_id,
        status=event.status,
        timestamp=event.timestamp,
        event_id=event.event_id,
        status_rank=rank_for(event.status),
        metadata_json=event.metadata,
        event_count=1,
        revision=1,
    )
    excluded = candidate.excluded
    wins = tuple_(excluded.status_rank, excluded.timestamp, excluded.event_id) > tuple_(
        CallState.status_rank, CallState.timestamp, CallState.event_id
    )
    statement = candidate.on_conflict_do_update(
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
    session.execute(statement)
