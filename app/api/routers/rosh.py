from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import AwareDatetime, BaseModel, ConfigDict

from app.api.dependencies import get_rosh_service, require_loopback
from app.domain.rosh import RoshAnalysis
from app.infrastructure.stratz import StratzRoshError
from app.services.rosh import (
    RoshAnalysisService,
    RoshDraftNotFoundError,
    RoshDraftUnlockedError,
    RoshNotConfiguredError,
)

router = APIRouter(
    prefix="/api/matches/{match_id}/maps/{map_number}/rosh",
    tags=["rosh"],
)

MatchId = Annotated[
    str,
    Path(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_-]+$"),
]
MapNumber = Annotated[int, Path(ge=1, le=5)]


class RoshAnalysisResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    analysis_id: int
    match_id: str
    map_number: int
    draft_version: int
    relative_advantage_score: float | None
    advantage_side: Literal["radiant", "dire", "even", "unknown"]
    confidence: float
    scoring_mode: Literal["pure", "player_adjusted"]
    player_coverage_count: int
    factors: tuple[str, ...]
    formula_version: str
    source_observed_at: datetime
    analyzed_at: datetime


def _response(analysis: RoshAnalysis) -> RoshAnalysisResponse:
    if analysis.analysis_id is None:
        raise ValueError("rosh.persisted_analysis_id_required")
    result = analysis.result
    return RoshAnalysisResponse(
        analysis_id=analysis.analysis_id,
        match_id=analysis.raybet_match_id,
        map_number=analysis.map_number,
        draft_version=analysis.draft_version,
        relative_advantage_score=result.relative_advantage_score,
        advantage_side=result.advantage_side,
        confidence=result.confidence,
        scoring_mode=result.scoring_mode,
        player_coverage_count=result.player_coverage_count,
        factors=result.factors,
        formula_version=result.formula_version,
        source_observed_at=result.source_observed_at,
        analyzed_at=analysis.analyzed_at,
    )


@router.get("", response_model=RoshAnalysisResponse | None)
def get_rosh_analysis(
    service: Annotated[RoshAnalysisService, Depends(get_rosh_service)],
    match_id: MatchId,
    map_number: MapNumber,
    as_of: Annotated[AwareDatetime | None, Query()] = None,
) -> RoshAnalysisResponse | None:
    analysis = service.latest(match_id, map_number, as_of=as_of)
    return _response(analysis) if analysis is not None else None


@router.post(
    "/run",
    response_model=RoshAnalysisResponse,
    dependencies=[Depends(require_loopback)],
)
def run_rosh_analysis(
    service: Annotated[RoshAnalysisService, Depends(get_rosh_service)],
    match_id: MatchId,
    map_number: MapNumber,
) -> RoshAnalysisResponse:
    try:
        return _response(service.run_for_match(match_id, map_number))
    except RoshDraftNotFoundError as error:
        raise HTTPException(
            status_code=404, detail={"code": "rosh.draft_not_found"}
        ) from error
    except RoshDraftUnlockedError as error:
        raise HTTPException(
            status_code=409, detail={"code": "rosh.locked_draft_required"}
        ) from error
    except RoshNotConfiguredError as error:
        raise HTTPException(
            status_code=503, detail={"code": "rosh.stratz_not_configured"}
        ) from error
    except StratzRoshError as error:
        raise HTTPException(
            status_code=502,
            detail={
                "code": "rosh.upstream_error",
                "category": error.category,
                "retryable": error.retryable,
            },
        ) from error
