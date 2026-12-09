from fastapi import FastAPI
from sqlalchemy.engine import Engine

from app.api.routes_calls import router as calls_router
from app.api.routes_health import router as health_router
from app.api.routes_webhooks import router as webhooks_router
from app.db.models_orm import Base
from app.db.session import make_engine
from app.core.config import SecuritySettings, load_security_settings


def create_app(
    engine: Engine | None = None,
    *,
    create_schema: bool = True,
    security_settings: SecuritySettings | None = None,
) -> FastAPI:
    database = engine or make_engine()
    if create_schema:
        Base.metadata.create_all(database)

    app = FastAPI(title="Call State Engine", version="1.0.0")
    app.state.engine = database
    app.state.security_settings = security_settings or load_security_settings()
    app.include_router(webhooks_router)
    app.include_router(calls_router)
    app.include_router(health_router)
    return app


app = create_app(create_schema=False)
