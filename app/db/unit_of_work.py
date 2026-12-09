from contextlib import contextmanager
from collections.abc import Iterator

from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session


@contextmanager
def unit_of_work(engine: Engine) -> Iterator[Session]:
    """One transaction boundary for event insert and projection update."""
    with Session(engine) as session, session.begin():
        yield session
