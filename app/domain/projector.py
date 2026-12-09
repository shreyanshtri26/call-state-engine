from dataclasses import dataclass
from datetime import datetime, timezone

from app.domain.status import Status, rank_for


@dataclass(frozen=True)
class Projection:
    status: Status
    timestamp: datetime
    event_id: str

    @property
    def key(self) -> tuple[int, datetime, str]:
        # SQLite may return a naive datetime for a TIMESTAMP WITH TIME ZONE column.
        timestamp = self.timestamp
        if timestamp.tzinfo is None or timestamp.utcoffset() is None:
            timestamp = timestamp.replace(tzinfo=timezone.utc)
        else:
            timestamp = timestamp.astimezone(timezone.utc)
        return (rank_for(self.status), timestamp, self.event_id)


def should_apply(current: Projection | None, incoming: Projection) -> bool:
    """Return whether incoming is the maximum under the lifecycle total order."""
    return current is None or incoming.key > current.key


def project(current: Projection | None, incoming: Projection) -> Projection:
    """Merge one event into a state; this operation is commutative/idempotent."""
    return incoming if should_apply(current, incoming) else current  # type: ignore[return-value]
