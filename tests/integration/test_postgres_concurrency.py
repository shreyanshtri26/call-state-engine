import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import delete, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.db.models_orm import Base, CallState, WebhookEvent
from app.db.session import make_engine
from app.domain.schemas import EventIn
from app.services.ingest_service import ingest

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not TEST_DATABASE_URL, reason="TEST_DATABASE_URL is not configured")


def test_concurrent_delivery_converges_and_counts_only_unique_events():
    url = make_url(TEST_DATABASE_URL)
    assert url.get_backend_name() == "postgresql", "concurrency integration test requires PostgreSQL"
    engine = make_engine(TEST_DATABASE_URL)
    call_id = "concurrency-test-call"
    Base.metadata.create_all(engine)
    with Session(engine) as session, session.begin():
        session.execute(delete(WebhookEvent).where(WebhookEvent.call_id == call_id))
        session.execute(delete(CallState).where(CallState.call_id == call_id))

    base = datetime(2024, 1, 15, 10, 0, tzinfo=timezone.utc)
    events = [
        EventIn(
            event_id=f"evt_{index:02d}",
            call_id=call_id,
            status=status,
            timestamp=base + timedelta(seconds=index),
            metadata={"index": index},
        )
        for index, status in enumerate(
            ["initiated", "ringing", "in-progress", "failed", "completed"] * 4
        )
    ]
    shuffled = list(reversed(events)) + events[::2]
    with ThreadPoolExecutor(max_workers=12) as executor:
        list(executor.map(lambda event: ingest(engine, event), shuffled))

    with Session(engine) as session:
        state = session.get(CallState, call_id)
        event_count = len(session.scalars(select(WebhookEvent.event_id).where(WebhookEvent.call_id == call_id)).all())
        assert state is not None
        assert state.status == "completed"
        assert state.event_id == "evt_19"
        assert state.event_count == len(events)
        assert event_count == len(events)

    with Session(engine) as session, session.begin():
        session.execute(delete(CallState).where(CallState.call_id == call_id))
        session.execute(delete(WebhookEvent).where(WebhookEvent.call_id == call_id))
    engine.dispose()
