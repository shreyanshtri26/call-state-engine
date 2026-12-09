import json
import time

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from app.core.config import SecuritySettings
from app.db.models_orm import Base, WebhookEvent
from app.main import create_app
from tests.auth_helpers import TEST_SECRETS, sign_body


def client(*, body_limit: int = 1_048_576) -> TestClient:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    app = create_app(
        engine,
        create_schema=False,
        security_settings=SecuritySettings(TEST_SECRETS, max_webhook_body_bytes=body_limit),
    )
    return TestClient(app)


def event_body(event_id: str = "evt_secure") -> bytes:
    return json.dumps(
        {
            "event_id": event_id,
            "call_id": "call_secure",
            "status": "completed",
            "timestamp": "2024-01-15T10:30:00Z",
            "metadata": {"provider": "test"},
        },
        separators=(",", ":"),
    ).encode()


def post_body(api: TestClient, body: bytes, headers: dict[str, str]):
    return api.post(
        "/webhooks/calls",
        content=body,
        headers={"Content-Type": "application/json", **headers},
    )


def test_accepts_current_and_previous_rotation_keys():
    api = client()
    current = event_body("evt_current")
    previous = event_body("evt_previous")

    assert post_body(api, current, sign_body(current, key_id="k2")).status_code == 200
    old_key_response = post_body(api, previous, sign_body(previous, key_id="k1"))
    assert old_key_response.status_code == 200
    assert old_key_response.json()["duplicate"] is False


def test_missing_bad_stale_and_unknown_signatures_are_rejected(caplog):
    api = client()
    body = event_body()
    valid = sign_body(body)
    altered_digest = valid["X-Signature"].rsplit("=", 1)
    tampered = {**valid, "X-Signature": f"{altered_digest[0]}={'0' if altered_digest[1][0] != '0' else '1'}{altered_digest[1][1:]}"}
    malformed = {**valid, "X-Signature": "not-a-signature"}
    stale = sign_body(body, timestamp=int(time.time()) - 600)
    unknown_key = sign_body(body, key_id="k2")
    unknown_key["X-Key-Id"] = "retired-or-unknown"

    assert post_body(api, body, {}).status_code == 401
    assert post_body(api, body, tampered).status_code == 401
    assert post_body(api, body, malformed).status_code == 401
    assert post_body(api, body, stale).status_code == 401
    assert post_body(api, body, unknown_key).status_code == 401
    rejected = [record for record in caplog.records if record.message == "webhook_signature_rejected"]
    assert rejected
    assert rejected[-1].event_id == "evt_secure"
    assert api.get("/calls/call_secure").status_code == 404


def test_signature_is_checked_against_exact_raw_bytes(caplog):
    api = client()
    raw = (
        b'{ "metadata" : {"provider":"test"}, "timestamp":"2024-01-15T10:30:00Z", '
        b'"status":"completed", "call_id":"call_secure", "event_id":"evt_raw" }'
    )
    headers = sign_body(raw)
    accepted = post_body(api, raw, headers)
    assert accepted.status_code == 200

    reserialized = json.dumps(json.loads(raw), separators=(",", ":")).encode()
    rejected = post_body(api, reserialized, headers)
    assert rejected.status_code == 401
    assert api.get("/calls/call_secure").json()["event_id"] == "evt_raw"


def test_valid_signature_then_invalid_payload_returns_422_without_storage():
    api = client()
    raw = b'{"event_id":"evt_bad","call_id":"call_secure","status":"unknown","timestamp":"2024-01-15T10:30:00Z"}'

    assert post_body(api, raw, sign_body(raw)).status_code == 422
    assert api.get("/calls/call_secure").status_code == 404


def test_body_size_limit_is_applied_before_signature_validation():
    api = client(body_limit=64)
    body = b" " * 65

    assert post_body(api, body, {}).status_code == 413

