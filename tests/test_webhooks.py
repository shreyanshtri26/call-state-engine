from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db.models_orm import Base, WebhookEvent
from app.main import create_app
from app.core.config import SecuritySettings
from tests.auth_helpers import TEST_SECRETS, post_signed_event


def client():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return TestClient(create_app(
        engine,
        create_schema=False,
        security_settings=SecuritySettings(TEST_SECRETS),
    ))


def test_late_in_progress_does_not_regress_completed_state():
    api = client()
    completed = {
        "event_id": "evt_complete",
        "call_id": "call_1",
        "status": "completed",
        "timestamp": "2024-01-15T10:30:00Z",
        "metadata": {},
    }
    in_progress = {
        "event_id": "evt_progress",
        "call_id": "call_1",
        "status": "in-progress",
        "timestamp": "2024-01-15T10:20:00Z",
        "metadata": {},
    }

    assert post_signed_event(api, completed, path="/webhooks/call-status").status_code == 200
    assert post_signed_event(api, in_progress, path="/webhooks/call-status").status_code == 200
    state = api.get("/calls/call_1")

    assert state.status_code == 200
    assert state.json()["status"] == "completed"
    assert state.json()["event_id"] == "evt_complete"
    assert state.json()["revision"] == 1


def test_duplicate_event_is_idempotent_and_conflicting_id_keeps_first_payload():
    api = client()
    event = {
        "event_id": "evt_1",
        "call_id": "call_1",
        "status": "ringing",
        "timestamp": "2024-01-15T10:10:00Z",
        "metadata": {"provider": "test"},
    }

    first = post_signed_event(api, event, path="/webhooks/call-status")
    replay = post_signed_event(api, event, path="/webhooks/call-status")
    assert first.status_code == replay.status_code == 200
    assert first.json()["duplicate"] is False
    assert replay.json()["duplicate"] is True
    assert api.get("/calls/call_1").json()["revision"] == 1
    with Session(api.app.state.engine) as session:
        original_hash = session.get(WebhookEvent, "evt_1").payload_hash

    conflict = {**event, "status": "failed"}
    assert post_signed_event(api, conflict, path="/webhooks/call-status").status_code == 200
    assert post_signed_event(api, conflict, path="/webhooks/call-status").json()["duplicate"] is True
    assert api.get("/calls/call_1").json()["status"] == "ringing"
    with Session(api.app.state.engine) as session:
        assert session.get(WebhookEvent, "evt_1").payload_hash == original_hash


def test_status_rank_precedes_timestamp():
    api = client()
    completed = {
        "event_id": "evt_complete",
        "call_id": "call_2",
        "status": "completed",
        "timestamp": "2024-01-15T10:20:00Z",
        "metadata": {},
    }
    later_progress = {
        "event_id": "evt_progress",
        "call_id": "call_2",
        "status": "in-progress",
        "timestamp": "2024-01-15T10:30:00Z",
        "metadata": {},
    }

    assert post_signed_event(api, completed, path="/webhooks/call-status").status_code == 200
    assert post_signed_event(api, later_progress, path="/webhooks/call-status").status_code == 200
    assert api.get("/calls/call_2").json()["status"] == "completed"


def test_audit_log_contains_losing_events_and_state_counts_all_events():
    api = client()
    completed = {
        "event_id": "evt_done",
        "call_id": "call_audit",
        "status": "completed",
        "timestamp": "2024-01-15T10:30:00Z",
        "metadata": {"result": "ok"},
    }
    progress = {
        "event_id": "evt_progress",
        "call_id": "call_audit",
        "status": "in-progress",
        "timestamp": "2024-01-15T10:20:00Z",
        "metadata": {},
    }
    post_signed_event(api, completed)
    post_signed_event(api, progress)

    state = api.get("/calls/call_audit").json()
    events = api.get("/calls/call_audit/events").json()
    assert state["status"] == "completed"
    assert state["event_count"] == 2
    assert state["metadata"] == {"result": "ok"}
    assert [item["event_id"] for item in events] == ["evt_progress", "evt_done"]


def test_health_and_readiness_endpoints():
    api = client()
    assert api.get("/healthz").json() == {"status": "ok"}
    assert api.get("/readyz").json() == {"status": "ready"}


def test_invalid_status_and_naive_timestamp_are_rejected():
    api = client()
    payload = {
        "event_id": "evt_invalid",
        "call_id": "call_invalid",
        "status": "unknown",
        "timestamp": "2024-01-15T10:30:00",
        "metadata": {},
    }
    assert post_signed_event(api, payload).status_code == 422
