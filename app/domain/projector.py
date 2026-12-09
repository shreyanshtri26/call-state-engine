from dataclasses import dataclass
from datetime import datetime

from app.domain.status import Status, rank_for


@dataclass(frozen=True)
class Projection:
    status: Status
    timestamp: datetime
    event_id: str

    @property
    def key(self) -> tuple[int, datetime, str]:
        return (rank_for(self.status), self.timestamp, self.event_id)


def should_apply(current: Projection | None, incoming: Projection) -> bool:
    """Return whether incoming is the maximum under the lifecycle total order."""
    return current is None or incoming.key > current.key


def project(current: Projection | None, incoming: Projection) -> Projection:
    """Merge one event into a state; this operation is commutative/idempotent."""
    return incoming if should_apply(current, incoming) else current  # type: ignore[return-value]
