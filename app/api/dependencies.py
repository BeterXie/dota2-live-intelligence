from __future__ import annotations

import ipaddress
from typing import cast

from fastapi import HTTPException, Request

from app.services.drafts import DraftService
from app.services.game_states import GameStateService
from app.services.matches import MatchService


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


def get_game_state_service(request: Request) -> GameStateService:
    configured = getattr(request.app.state, "game_state_service", None)
    if configured is None:
        raise RuntimeError("game state service was not initialized")
    return cast(GameStateService, configured)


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
