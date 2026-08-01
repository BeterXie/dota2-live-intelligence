from __future__ import annotations

import ipaddress
from typing import cast

from fastapi import HTTPException, Request

from app.services.draft_context import DraftContextService
from app.services.drafts import DraftService
from app.services.game_states import GameStateService
from app.services.health import HealthService
from app.services.matches import MatchService
from app.services.replay import ReplayService
from app.services.rosh import RoshAnalysisService
from app.services.strategy import StrategyService
from app.services.team_identities import TeamIdentityService


def get_match_service(request: Request) -> MatchService:
    configured = getattr(request.app.state, "match_service", None)
    if configured is None:
        raise RuntimeError("match service was not initialized")
    return cast(MatchService, configured)


def get_draft_service(request: Request) -> DraftService:
    configured = getattr(request.app.state, "draft_service", None)
    if configured is None:
        raise RuntimeError("draft service was not initialized")
    return cast(DraftService, configured)


def get_draft_context_service(request: Request) -> DraftContextService:
    configured = getattr(request.app.state, "draft_context_service", None)
    if configured is None:
        raise RuntimeError("draft context service was not initialized")
    return cast(DraftContextService, configured)


def get_game_state_service(request: Request) -> GameStateService:
    configured = getattr(request.app.state, "game_state_service", None)
    if configured is None:
        raise RuntimeError("game state service was not initialized")
    return cast(GameStateService, configured)


def get_health_service(request: Request) -> HealthService:
    configured = getattr(request.app.state, "health_service", None)
    if configured is None:
        raise RuntimeError("health service was not initialized")
    return cast(HealthService, configured)


def get_rosh_service(request: Request) -> RoshAnalysisService:
    configured = getattr(request.app.state, "rosh_service", None)
    if configured is None:
        raise RuntimeError("R.O.S.H. service was not initialized")
    return cast(RoshAnalysisService, configured)


def get_strategy_service(request: Request) -> StrategyService:
    configured = getattr(request.app.state, "strategy_service", None)
    if configured is None:
        raise RuntimeError("strategy service was not initialized")
    return cast(StrategyService, configured)


def get_replay_service(request: Request) -> ReplayService:
    configured = getattr(request.app.state, "replay_service", None)
    if configured is None:
        raise RuntimeError("replay service was not initialized")
    return cast(ReplayService, configured)


def get_team_identity_service(request: Request) -> TeamIdentityService:
    configured = getattr(request.app.state, "team_identity_service", None)
    if configured is None:
        raise RuntimeError("team identity service was not initialized")
    return cast(TeamIdentityService, configured)


def require_loopback(request: Request) -> None:
    host = request.client.host if request.client is not None else ""
    try:
        is_loopback = ipaddress.ip_address(host).is_loopback
    except ValueError:
        is_loopback = False
    if not is_loopback:
        raise HTTPException(
            status_code=403,
            detail={"code": "write.loopback_required"},
        )
