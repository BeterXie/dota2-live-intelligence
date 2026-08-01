from __future__ import annotations

from typing import cast

from fastapi import Request

from app.services.matches import MatchService


def get_match_service(request: Request) -> MatchService:
    configured = getattr(request.app.state, "match_service", None)
    if configured is None:
        raise RuntimeError("match service was not initialized")
    return cast(MatchService, configured)
