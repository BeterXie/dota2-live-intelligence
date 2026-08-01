from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from app.api.dependencies import get_game_state_service, require_loopback
from app.domain.live_state import GameStateSnapshot
from app.services.game_states import GameStateService

router = APIRouter(
    prefix="/api/matches/{match_id}/maps/{map_number}/game-state",
    tags=["live-input"],
)


class CorrectionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    actor: Annotated[str, Field(min_length=1, max_length=100)]
    game_time_seconds: Annotated[int, Field(ge=0, le=21600)]
    radiant_networth: Annotated[int, Field(ge=0)]
    dire_networth: Annotated[int, Field(ge=0)]
    radiant_kills: Annotated[int | None, Field(ge=0)] = None
    dire_kills: Annotated[int | None, Field(ge=0)] = None


class GameStateResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    snapshot_id: int | None
    match_id: str
    map_number: int
    game_time_seconds: int
    radiant_networth: int
    dire_networth: int
    networth_lead: int
    radiant_kills: int | None
    dire_kills: int | None
    source: Literal["manual_correction", "vision"]
    confidence: float
    captured_at: datetime
    created_by: str | None


def response(value: GameStateSnapshot) -> GameStateResponse:
    return GameStateResponse(
        snapshot_id=value.snapshot_id,
        match_id=value.raybet_match_id,
        map_number=value.map_number,
        game_time_seconds=value.game_time_seconds,
        radiant_networth=value.radiant_networth,
        dire_networth=value.dire_networth,
        networth_lead=value.networth_lead,
        radiant_kills=value.radiant_kills,
        dire_kills=value.dire_kills,
        source=value.source,
        confidence=value.confidence,
        captured_at=value.captured_at,
        created_by=value.created_by,
    )


@router.get("", response_model=GameStateResponse | None)
def get_state(
    service: Annotated[GameStateService, Depends(get_game_state_service)],
    match_id: Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]+$", max_length=100)],
    map_number: Annotated[int, Path(ge=1, le=5)],
    as_of: Annotated[AwareDatetime | None, Query()] = None,
) -> GameStateResponse | None:
    value = service.latest(match_id, map_number, as_of=as_of)
    return response(value) if value is not None else None


@router.post(
    "/corrections",
    response_model=GameStateResponse,
    dependencies=[Depends(require_loopback)],
)
def correct_state(
    request: CorrectionRequest,
    service: Annotated[GameStateService, Depends(get_game_state_service)],
    match_id: Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]+$", max_length=100)],
    map_number: Annotated[int, Path(ge=1, le=5)],
) -> GameStateResponse:
    try:
        return response(
            service.correct(
                match_id,
                map_number,
                game_time_seconds=request.game_time_seconds,
                radiant_networth=request.radiant_networth,
                dire_networth=request.dire_networth,
                radiant_kills=request.radiant_kills,
                dire_kills=request.dire_kills,
                actor=request.actor,
            )
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail={"code": str(error)}) from error
