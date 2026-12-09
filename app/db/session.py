from sqlalchemy import create_engine
from sqlalchemy.engine import Engine

from app.core.config import database_url


def make_engine(url: str | None = None) -> Engine:
    return create_engine(url or database_url(), pool_pre_ping=True)
