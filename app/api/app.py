from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy.engine import Engine

from app.api.routers.matches import router as matches_router
from app.infrastructure.database import build_engine, create_session_factory
from app.infrastructure.database.repositories import (
    MatchRepository,
    OddsRepository,
    StreamRepository,
)
from app.infrastructure.database.schema_preflight import assert_runtime_schema
from app.services.matches import MatchService


def create_app(match_service: MatchService | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        database_engine: Engine | None = None
        if match_service is None:
            database_engine = build_engine()
            assert_runtime_schema(database_engine)
            factory = create_session_factory(database_engine)
            app.state.database_engine = database_engine
            app.state.match_service = MatchService(
                MatchRepository(factory),
                OddsRepository(factory),
                StreamRepository(factory),
            )
        yield
        if database_engine is not None:
            database_engine.dispose()

    app = FastAPI(title="Dota 2 Live Intelligence", lifespan=lifespan)
    if match_service is not None:
        app.state.match_service = match_service
    app.include_router(matches_router)
    return app
