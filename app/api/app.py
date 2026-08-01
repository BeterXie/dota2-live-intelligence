from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy.engine import Engine

from app.api.routers.game_state import router as game_state_router
from app.api.routers.live_input import router as live_input_router
from app.api.routers.matches import router as matches_router
from app.infrastructure.database import build_engine, create_session_factory
from app.infrastructure.database.repositories import (
    DraftRepository,
    GameStateRepository,
    MatchRepository,
    OddsRepository,
    StreamRepository,
)
from app.infrastructure.database.schema_preflight import assert_runtime_schema
from app.services.drafts import DraftService
from app.services.game_states import GameStateService
from app.services.matches import MatchService


def create_app(
    match_service: MatchService | None = None,
    draft_service: DraftService | None = None,
    game_state_service: GameStateService | None = None,
) -> FastAPI:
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
            app.state.draft_service = draft_service or DraftService(
                DraftRepository(factory)
            )
            app.state.game_state_service = game_state_service or GameStateService(
                GameStateRepository(factory)
            )
        yield
        if database_engine is not None:
            database_engine.dispose()

    app = FastAPI(title="Dota 2 Live Intelligence", lifespan=lifespan)
    if match_service is not None:
        app.state.match_service = match_service
    if draft_service is not None:
        app.state.draft_service = draft_service
    if game_state_service is not None:
        app.state.game_state_service = game_state_service
    app.include_router(matches_router)
    app.include_router(live_input_router)
    app.include_router(game_state_router)
    return app
