from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy.engine import Engine

from app.api.routers.game_state import router as game_state_router
from app.api.routers.health import router as health_router
from app.api.routers.live_input import router as live_input_router
from app.api.routers.matches import router as matches_router
from app.api.routers.replay import router as replay_router
from app.api.routers.rosh import router as rosh_router
from app.api.routers.strategy import history_router as strategy_history_router
from app.api.routers.strategy import router as strategy_router
from app.api.routers.team_identities import router as team_identities_router
from app.infrastructure.database import build_engine, create_session_factory
from app.infrastructure.database.repositories import (
    DraftRepository,
    GameStateRepository,
    HealthRepository,
    HeroRepository,
    MatchRepository,
    OddsRepository,
    PostmatchRepository,
    PrematchOddsRepository,
    RoshAnalysisRepository,
    RosterRepository,
    StrategyRecommendationRepository,
    StreamRepository,
    TeamIdentityRepository,
    VisionObservationRepository,
)
from app.infrastructure.database.schema_preflight import assert_runtime_schema
from app.infrastructure.stratz import StratzRoshClient
from app.services.draft_context import DraftContextService
from app.services.drafts import DraftService
from app.services.game_states import GameStateService
from app.services.health import HealthService
from app.services.live_context import LiveMatchContextBuilder
from app.services.matches import MatchService
from app.services.replay import ReplayService
from app.services.rosh import RoshAnalysisService
from app.services.strategy import StrategyService
from app.services.strategy_engine import StrategyEngine
from app.services.team_identities import TeamIdentityService
from app.settings import Settings


def create_app(
    match_service: MatchService | None = None,
    draft_service: DraftService | None = None,
    game_state_service: GameStateService | None = None,
    rosh_service: RoshAnalysisService | None = None,
    strategy_service: StrategyService | None = None,
    replay_service: ReplayService | None = None,
    health_service: HealthService | None = None,
    team_identity_service: TeamIdentityService | None = None,
    draft_context_service: DraftContextService | None = None,
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        database_engine: Engine | None = None
        if match_service is None:
            settings = Settings.from_environment()
            database_engine = build_engine(settings.database_url)
            assert_runtime_schema(database_engine)
            factory = create_session_factory(database_engine)
            app.state.database_engine = database_engine
            match_repository = MatchRepository(factory)
            odds_repository = OddsRepository(factory)
            stream_repository = StreamRepository(factory)
            draft_repository = DraftRepository(factory)
            game_state_repository = GameStateRepository(factory)
            vision_repository = VisionObservationRepository(factory)
            rosh_repository = RoshAnalysisRepository(factory)
            team_identity_repository = TeamIdentityRepository(factory)
            app.state.match_service = MatchService(
                match_repository,
                odds_repository,
                stream_repository,
                PrematchOddsRepository(factory),
            )
            app.state.draft_service = draft_service or DraftService(draft_repository)
            app.state.draft_context_service = (
                draft_context_service
                or DraftContextService(
                    match_repository,
                    team_identity_repository,
                    RosterRepository(factory),
                    HeroRepository(factory),
                )
            )
            app.state.game_state_service = game_state_service or GameStateService(
                game_state_repository
            )
            stratz_client = (
                StratzRoshClient(
                    settings.stratz_api_token,
                    timeout_seconds=settings.stratz_request_timeout_seconds,
                )
                if settings.stratz_api_token is not None
                else None
            )
            app.state.rosh_service = rosh_service or RoshAnalysisService(
                stratz_client,
                rosh_repository,
                draft_repository,
            )
            app.state.strategy_service = strategy_service or StrategyService(
                LiveMatchContextBuilder(
                    match_repository,
                    odds_repository,
                    draft_repository,
                    game_state_repository,
                    vision_repository,
                    stream_repository,
                    team_identity_repository,
                    rosh_repository,
                ),
                StrategyEngine(),
                StrategyRecommendationRepository(factory),
            )
            app.state.replay_service = replay_service or ReplayService(
                PostmatchRepository(factory)
            )
            app.state.health_service = health_service or HealthService(
                HealthRepository(factory)
            )
            app.state.team_identity_service = (
                team_identity_service
                or TeamIdentityService(team_identity_repository)
            )
        yield
        if database_engine is not None:
            database_engine.dispose()

    app = FastAPI(title="Dota 2 Live Intelligence", lifespan=lifespan)
    if match_service is not None:
        app.state.match_service = match_service
    if draft_service is not None:
        app.state.draft_service = draft_service
    if draft_context_service is not None:
        app.state.draft_context_service = draft_context_service
    if game_state_service is not None:
        app.state.game_state_service = game_state_service
    if rosh_service is not None:
        app.state.rosh_service = rosh_service
    if strategy_service is not None:
        app.state.strategy_service = strategy_service
    if replay_service is not None:
        app.state.replay_service = replay_service
    if health_service is not None:
        app.state.health_service = health_service
    if team_identity_service is not None:
        app.state.team_identity_service = team_identity_service
    app.include_router(matches_router)
    app.include_router(live_input_router)
    app.include_router(game_state_router)
    app.include_router(rosh_router)
    app.include_router(strategy_router)
    app.include_router(strategy_history_router)
    app.include_router(replay_router)
    app.include_router(health_router)
    app.include_router(team_identities_router)
    return app
