from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, PositiveInt

from app.api.dependencies import get_team_identity_service, require_loopback
from app.domain.teams import ProviderTeamIdentity
from app.services.team_identities import TeamIdentityService

router = APIRouter(prefix="/api/team-identities", tags=["team-identities"])


class TeamIdentityRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    canonical_team_id: PositiveInt
    raybet_team_id: PositiveInt | None = None
    opendota_team_id: PositiveInt | None = None
    stratz_team_id: PositiveInt | None = None
    actor: Annotated[str, Field(min_length=1, max_length=100)]


class TeamIdentityResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mapping_id: int
    canonical_team_id: int
    raybet_team_id: int | None
    opendota_team_id: int | None
    stratz_team_id: int | None
    source: Literal["manual"]
    observed_at: datetime


def _response(identity: ProviderTeamIdentity) -> TeamIdentityResponse:
    if identity.mapping_id is None:
        raise RuntimeError("team identity was not persisted")
    return TeamIdentityResponse(
        mapping_id=identity.mapping_id,
        canonical_team_id=identity.canonical_team_id,
        raybet_team_id=identity.raybet_team_id,
        opendota_team_id=identity.opendota_team_id,
        stratz_team_id=identity.stratz_team_id,
        source="manual",
        observed_at=identity.observed_at,
    )


@router.post(
    "",
    response_model=TeamIdentityResponse,
    dependencies=[Depends(require_loopback)],
)
def record_team_identity(
    request: TeamIdentityRequest,
    service: Annotated[TeamIdentityService, Depends(get_team_identity_service)],
) -> TeamIdentityResponse:
    try:
        return _response(
            service.record_manual(
                canonical_team_id=request.canonical_team_id,
                raybet_team_id=request.raybet_team_id,
                opendota_team_id=request.opendota_team_id,
                stratz_team_id=request.stratz_team_id,
                actor=request.actor,
            )
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail={"code": str(error)}) from error
