import hashlib
import json
import logging

from sqlalchemy.engine import Engine

from app.db.repositories import event_repo, state_repo
from app.db.unit_of_work import unit_of_work
from app.domain.schemas import EventIn

logger = logging.getLogger(__name__)


def ingest(engine: Engine, event: EventIn) -> bool:
    """Store one event and merge it into call state atomically; return duplicate flag."""
    payload = event.model_dump(mode="json")
    payload_hash = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    ).hexdigest()

    with unit_of_work(engine) as session:
        if not event_repo.insert_if_new(session, event, payload_hash):
            existing = event_repo.get_event(session, event.event_id)
            if existing and existing.payload_hash != payload_hash:
                logger.warning("event_payload_conflict", extra={"event_id": event.event_id, "call_id": event.call_id})
            return True
        state_repo.upsert_state(session, event)
    return False
