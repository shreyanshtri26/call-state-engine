from typing import Final, Literal

Status = Literal["initiated", "ringing", "in-progress", "completed", "failed"]

RANK: Final[dict[Status, int]] = {
    "initiated": 10,
    "ringing": 20,
    "in-progress": 30,
    "completed": 40,
    "failed": 40,
}


def rank_for(status: Status) -> int:
    return RANK[status]
