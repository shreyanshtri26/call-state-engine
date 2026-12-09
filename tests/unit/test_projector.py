from datetime import datetime, timezone
from itertools import permutations

from hypothesis import given, settings, strategies as st

from app.domain.projector import Projection, project


def event(event_id: str, status: str, minute: int) -> Projection:
    return Projection(
        status=status,  # type: ignore[arg-type]
        timestamp=datetime(2024, 1, 15, 10, minute, tzinfo=timezone.utc),
        event_id=event_id,
    )


def fold(events: tuple[Projection, ...]) -> Projection | None:
    state = None
    for item in events:
        state = project(state, item)
    return state


def test_projector_is_invariant_under_all_event_permutations():
    events = (
        event("evt_1", "initiated", 1),
        event("evt_2", "ringing", 2),
        event("evt_3", "in-progress", 3),
        event("evt_4", "completed", 4),
        event("evt_5", "failed", 5),
    )
    expected = max(events, key=lambda item: item.key)

    assert all(fold(order) == expected for order in permutations(events))
    assert fold(events + (events[0], events[3])) == expected


def test_terminal_status_tie_is_deterministic():
    completed = event("evt_b", "completed", 5)
    failed = event("evt_a", "failed", 5)

    assert project(completed, failed) == project(failed, completed)
    assert project(completed, failed) == completed


@settings(max_examples=100)
@given(
    st.lists(
        st.tuples(
            st.sampled_from(["initiated", "ringing", "in-progress", "completed", "failed"]),
            st.integers(min_value=0, max_value=59),
        ),
        max_size=20,
    )
)
def test_projector_converges_for_generated_orders_and_replays(items):
    events = tuple(event(f"evt_{index:02d}", status, minute) for index, (status, minute) in enumerate(items))
    expected = max(events, key=lambda item: item.key) if events else None

    assert fold(events) == expected
    assert fold(tuple(reversed(events))) == expected
    assert fold(events + events) == expected
