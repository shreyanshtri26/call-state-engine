from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from app.db.models_orm import Base
from app.main import create_app


def client():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return TestClient(create_app(engine, create_schema=False))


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

    assert api.post("/webhooks/call-status", json=completed).status_code == 200
    assert api.post("/webhooks/call-status", json=in_progress).status_code == 200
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

    first = api.post("/webhooks/call-status", json=event)
    replay = api.post("/webhooks/call-status", json=event)
    assert first.status_code == replay.status_code == 200
    assert first.json()["duplicate"] is False
    assert replay.json()["duplicate"] is True
    assert api.get("/calls/call_1").json()["revision"] == 1

    conflict = {**event, "status": "failed"}
    assert api.post("/webhooks/call-status", json=conflict).status_code == 200
    assert api.post("/webhooks/call-status", json=conflict).json()["duplicate"] is True
    assert api.get("/calls/call_1").json()["status"] == "ringing"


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

    assert api.post("/webhooks/call-status", json=completed).status_code == 200
    assert api.post("/webhooks/call-status", json=later_progress).status_code == 200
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
    api.post("/webhooks/calls", json=completed)
    api.post("/webhooks/calls", json=progress)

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
    assert api.post("/webhooks/calls", json=payload).status_code == 422
