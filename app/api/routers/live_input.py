from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, PositiveInt

from app.api.dependencies import (
    get_draft_context_service,
    get_draft_service,
    require_loopback,
)
from app.domain.draft import DraftPreparation, DraftSlot, DraftVersion
from app.services.draft_context import DraftContextService
from app.services.drafts import DraftNotFoundError, DraftService

router = APIRouter(
    prefix="/api/matches/{match_id}/maps/{map_number}/draft",
    tags=["live-input"],
)

MatchId = Annotated[
    str,
    Path(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_-]+$"),
]
MapNumber = Annotated[int, Path(ge=1, le=10)]


class DraftSlotRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    canonical_team_id: PositiveInt
    side: Literal["radiant", "dire"]
    position: Annotated[int, Field(ge=1, le=5)]
    hero_id: PositiveInt
    player_id: PositiveInt | None = None


class SaveDraftRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    actor: Annotated[str, Field(min_length=1, max_length=100)]
    slots: Annotated[tuple[DraftSlotRequest, ...], Field(min_length=10, max_length=10)]


class LockDraftRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    actor: Annotated[str, Field(min_length=1, max_length=100)]


class DraftSlotResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    canonical_team_id: int
    side: Literal["radiant", "dire"]
    position: int
    hero_id: int
    player_id: int | None


class DraftVersionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    match_id: str
    map_number: int
    version: int
    slots: tuple[DraftSlotResponse, ...]
    source: Literal["manual", "manual_correction"]
    is_locked: bool
    created_by: str
    created_at: datetime


class DraftCandidatePlayerResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    player_id: int
    player_name: str | None
    position: int
    confidence: float
    position_source: str


class DraftContextTeamResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    match_side: Literal["team_one", "team_two"]
    canonical_team_id: int
    team_name: str | None
    roster_match_id: int | None
    players: tuple[DraftCandidatePlayerResponse, ...]


class DraftHeroResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hero_id: int
    localized_name: str | None
    primary_attr: str | None
    image_url: str | None


class DraftContextResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["ready", "unavailable"]
    reason: str
    source: Literal["provider_identity_crosswalk"]
    teams: tuple[DraftContextTeamResponse, ...]
    heroes: tuple[DraftHeroResponse, ...]
    as_of: datetime


HERO_IMAGE_BASE = (
    "https://cdn.cloudflare.steamstatic.com/apps/dota2/images/"
    "dota_react/heroes"
)


def _response(version: DraftVersion) -> DraftVersionResponse:
    return DraftVersionResponse(
        match_id=version.raybet_match_id,
        map_number=version.map_number,
        version=version.version,
        slots=tuple(
            DraftSlotResponse(
                canonical_team_id=slot.canonical_team_id,
                side=slot.side,
                position=slot.position,
                hero_id=slot.hero_id,
                player_id=slot.player_id,
            )
            for slot in version.slots
        ),
        source=version.source,
        is_locked=version.is_locked,
        created_by=version.created_by,
        created_at=version.created_at,
    )


def _context_response(context: DraftPreparation) -> DraftContextResponse:
    return DraftContextResponse(
        status=context.status,
        reason=context.reason,
        source=context.source,
        teams=tuple(
            DraftContextTeamResponse(
                match_side=team.match_side,
                canonical_team_id=team.canonical_team_id,
                team_name=team.team_name,
                roster_match_id=team.roster_match_id,
                players=tuple(
                    DraftCandidatePlayerResponse(
                        player_id=player.player_id,
                        player_name=player.player_name,
                        position=player.position,
                        confidence=player.confidence,
                        position_source=player.position_source,
                    )
                    for player in team.players
                ),
            )
            for team in context.teams
        ),
        heroes=tuple(
            DraftHeroResponse(
                hero_id=hero.hero_id,
                localized_name=hero.localized_name,
                primary_attr=hero.primary_attr,
                image_url=(
                    f"{HERO_IMAGE_BASE}/{hero.hero_key}.png"
                    if hero.hero_key
                    else None
                ),
            )
            for hero in context.heroes
        ),
        as_of=context.as_of,
    )


@router.get("/context", response_model=DraftContextResponse)
def get_draft_context(
    service: Annotated[DraftContextService, Depends(get_draft_context_service)],
    match_id: MatchId,
    map_number: MapNumber,
    as_of: Annotated[AwareDatetime | None, Query()] = None,
) -> DraftContextResponse:
    del map_number
    return _context_response(service.prepare(match_id, as_of=as_of))


@router.get("", response_model=DraftVersionResponse | None)
def get_draft(
    service: Annotated[DraftService, Depends(get_draft_service)],
    match_id: MatchId,
    map_number: MapNumber,
    as_of: Annotated[AwareDatetime | None, Query()] = None,
) -> DraftVersionResponse | None:
    version = service.latest(match_id, map_number, as_of=as_of)
    return _response(version) if version is not None else None


@router.post(
    "",
    response_model=DraftVersionResponse,
    dependencies=[Depends(require_loopback)],
)
def save_draft(
    request: SaveDraftRequest,
    service: Annotated[DraftService, Depends(get_draft_service)],
    match_id: MatchId,
    map_number: MapNumber,
) -> DraftVersionResponse:
    try:
        version = service.save_draft(
            match_id,
            map_number,
            actor=request.actor,
            slots=tuple(
                DraftSlot(
                    canonical_team_id=slot.canonical_team_id,
                    side=slot.side,
                    position=slot.position,
                    hero_id=slot.hero_id,
                    player_id=slot.player_id,
                )
                for slot in request.slots
            ),
        )
    except ValueError as error:
        raise HTTPException(
            status_code=422, detail={"code": str(error)}
        ) from error
    return _response(version)


@router.post(
    "/lock",
    response_model=DraftVersionResponse,
    dependencies=[Depends(require_loopback)],
)
def lock_draft(
    request: LockDraftRequest,
    service: Annotated[DraftService, Depends(get_draft_service)],
    match_id: MatchId,
    map_number: MapNumber,
) -> DraftVersionResponse:
    try:
        return _response(
            service.lock(
                match_id,
                map_number,
                actor=request.actor,
            )
        )
    except DraftNotFoundError as error:
        raise HTTPException(
            status_code=404, detail={"code": "draft.not_found"}
        ) from error
