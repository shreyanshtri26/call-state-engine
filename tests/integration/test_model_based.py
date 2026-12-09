import asyncio
import json
import os
import string
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest
from hypothesis import given, settings, strategies as st
from httpx import ASGITransport, AsyncClient

from app.db.session import make_engine
from app.core.config import SecuritySettings
from app.main import create_app
from tests.auth_helpers import TEST_SECRETS, sign_body
from tests.reference_model import dedup_by_event_id, expected_event_count, expected_state

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = [
    pytest.mark.slow,
    pytest.mark.skipif(not TEST_DATABASE_URL, reason="TEST_DATABASE_URL is not configured"),
]

FIXED_NOW = datetime(2024, 6, 1, 12, 0, tzinfo=timezone.utc)
OFFSET_530 = timezone(timedelta(hours=5, minutes=30))
TIMESTAMP_ZONE = st.one_of(
    st.datetimes(
        min_value=datetime(1990, 1, 1),
        max_value=datetime(9998, 12, 31),
        timezones=st.sampled_from([timezone.utc, OFFSET_530]),
    ),
    st.just(FIXED_NOW),
    st.just(datetime(2099, 12, 31, 23, 59, tzinfo=timezone.utc)),
)
METADATA = st.dictionaries(
    st.text(alphabet=string.printable, max_size=5),
    st.one_of(st.integers(), st.text(alphabet=string.printable, max_size=20), st.booleans()),
    max_size=3,
)


@dataclass(frozen=True)
class EventOp:
    call_id: str
    body: dict[str, Any]


@st.composite
def event_op(draw: st.DrawFn) -> EventOp:
    call_id = draw(st.sampled_from(["c1", "c2", "c3"]))
    # Event IDs are globally unique across calls but replay within a call.
    event_id = draw(st.sampled_from([f"{call_id}_evt_{index}" for index in range(6)]))
    timestamp = draw(TIMESTAMP_ZONE)
    return EventOp(
        call_id=call_id,
        body={
            "event_id": event_id,
            "call_id": call_id,
            "status": draw(st.sampled_from(["initiated", "ringing", "in-progress", "completed", "failed"])),
            "timestamp": timestamp.isoformat(),
            "metadata": draw(METADATA),
        },
    )


@settings(max_examples=50, deadline=None, derandomize=False)
@given(ops=st.lists(event_op(), min_size=1, max_size=25))
def test_api_projection_matches_independent_model_after_every_write(ops: list[EventOp]) -> None:
    assert TEST_DATABASE_URL is not None
    engine = make_engine(TEST_DATABASE_URL)
    app = create_app(engine, create_schema=False, security_settings=SecuritySettings(TEST_SECRETS))
    namespace = uuid.uuid4().hex
    sent: dict[str, list[dict[str, Any]]] = {}

    async def exercise() -> None:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            for op in ops:
                call_id = f"{namespace}_{op.call_id}"
                body = {**op.body, "call_id": call_id, "event_id": f"{namespace}_{op.body['event_id']}"}
                duplicate = any(item["event_id"] == body["event_id"] for item in sent.get(call_id, []))
                sent.setdefault(call_id, []).append(body)

                raw_body = json.dumps(body, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
                response = await client.post(
                    "/webhooks/calls",
                    content=raw_body,
                    headers={"Content-Type": "application/json", **sign_body(raw_body)},
                )
                assert response.status_code == 200, (op, response.text)
                assert response.json()["duplicate"] is duplicate

                current = await client.get(f"/calls/{call_id}")
                assert current.status_code == 200, current.text
                actual = current.json()
                expected = expected_state(dedup_by_event_id(sent[call_id]))
                assert expected is not None
                assert (actual["call_id"], actual["status"], actual["event_id"]) == (
                    expected["call_id"],
                    expected["status"],
                    expected["event_id"],
                )
                assert actual["metadata"] == expected["metadata"]
                assert actual["event_count"] == expected_event_count(sent[call_id])

    try:
        asyncio.run(exercise())
    finally:
        engine.dispose()
