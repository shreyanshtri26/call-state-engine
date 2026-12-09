from datetime import datetime, timezone
from typing import Any

from app.domain.status import RANK


def _timestamp(value: datetime | str) -> datetime:
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("reference model expects timezone-aware timestamps")
    return value.astimezone(timezone.utc)


def dedup_by_event_id(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keep the first immutable payload for each globally unique event ID."""
    first_seen: dict[str, dict[str, Any]] = {}
    for event in events:
        first_seen.setdefault(event["event_id"], event)
    return list(first_seen.values())


def expected_state(events: list[dict[str, Any]]) -> dict[str, Any] | None:
    unique_events = dedup_by_event_id(events)
    if not unique_events:
        return None
    winner = max(
        unique_events,
        key=lambda event: (
            RANK[event["status"]],
            _timestamp(event["timestamp"]),
            event["event_id"],
        ),
    )
    return {
        "call_id": winner["call_id"],
        "status": winner["status"],
        "event_id": winner["event_id"],
        "metadata": winner["metadata"],
    }


def expected_event_count(events: list[dict[str, Any]]) -> int:
    return len({event["event_id"] for event in events})
