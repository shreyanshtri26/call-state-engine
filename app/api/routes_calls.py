from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.engine import Engine

from app.api.deps import get_engine
from app.domain.schemas import EventRecordOut, StateOut
from app.services.query_service import get_call, get_events

router = APIRouter(prefix="/calls", tags=["calls"])


@router.get("/{call_id}", response_model=StateOut)
def read_call(call_id: str, engine: Engine = Depends(get_engine)) -> StateOut:
    state = get_call(engine, call_id)
    if state is None:
        raise HTTPException(status_code=404, detail="call not found")
    return state


@router.get("/{call_id}/events", response_model=list[EventRecordOut])
def read_call_events(
    call_id: str,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    engine: Engine = Depends(get_engine),
) -> list[EventRecordOut]:
    return get_events(engine, call_id, limit, offset)
