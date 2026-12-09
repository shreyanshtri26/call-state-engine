from fastapi import APIRouter, Depends
from sqlalchemy.engine import Engine

from app.api.deps import get_engine
from app.domain.schemas import EventIn, EventOut
from app.services.ingest_service import ingest

router = APIRouter(tags=["webhooks"])


@router.post("/webhooks/calls", response_model=EventOut, status_code=200)
@router.post("/webhooks/call-status", response_model=EventOut, status_code=200, include_in_schema=False)
def receive_event(event: EventIn, engine: Engine = Depends(get_engine)) -> EventOut:
    duplicate = ingest(engine, event)
    return EventOut(
        event_id=event.event_id,
        call_id=event.call_id,
        status=event.status,
        timestamp=event.timestamp,
        duplicate=duplicate,
    )
