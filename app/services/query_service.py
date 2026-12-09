from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.db.models_orm import CallState
from app.db.repositories.event_repo import list_events
from app.domain.schemas import EventRecordOut, StateOut


def get_call(engine: Engine, call_id: str) -> StateOut | None:
    with Session(engine) as session:
        state = session.get(CallState, call_id)
        if state is None:
            return None
        return StateOut(
            call_id=state.call_id,
            status=state.status,
            timestamp=state.timestamp,
            event_id=state.event_id,
            metadata=state.metadata_json,
            event_count=state.event_count,
            revision=state.revision,
        )


def get_events(engine: Engine, call_id: str, limit: int, offset: int) -> list[EventRecordOut]:
    with Session(engine) as session:
        return [
            EventRecordOut(
                event_id=row.event_id,
                call_id=row.call_id,
                status=row.status,
                timestamp=row.timestamp,
                metadata=row.metadata_json,
                received_at=row.received_at,
            )
            for row in list_events(session, call_id, limit, offset)
        ]
