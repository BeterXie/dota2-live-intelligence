from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import BaseModel, ConfigDict

from app.api.dependencies import get_replay_service
from app.domain.postmatch import PostmatchResult, ReplayDetail
from app.services.replay import ReplayService

router = APIRouter(prefix="/api/replay", tags=["replay"])
MatchId = Annotated[
    str, Path(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_-]+$")
]
MapNumber = Annotated[int, Path(ge=1, le=5)]


class ResultResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    result_id: int
    match_id: str
    map_number: int
    dota_match_id: int
    winner_side: Literal["radiant", "dire"]
    duration_seconds: int | None
    radiant_kills: int | None
    dire_kills: int | None
    observed_at: datetime


class EvaluationResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evaluation_id: int
    recommendation_correct: bool | None
    evaluated_at: datetime


class RecommendationResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    recommendation_id: int
    action: str
    recommended_side: Literal["radiant", "dire"] | None
    confidence: float
    risk_level: str
    reasons: list[str]
    warnings: list[str]
    decided_at: datetime
    evaluation: EvaluationResponse | None


class ReplayResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    result: ResultResponse
    recommendations: list[RecommendationResponse]


@router.get("", response_model=list[ResultResponse])
def list_replays(
    service: Annotated[ReplayService, Depends(get_replay_service)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[ResultResponse]:
    return [_result(value) for value in service.list(limit=limit, offset=offset)]


@router.get("/{match_id}/maps/{map_number}", response_model=ReplayResponse)
def get_replay(
    service: Annotated[ReplayService, Depends(get_replay_service)],
    match_id: MatchId,
    map_number: MapNumber,
) -> ReplayResponse:
    detail = service.detail(match_id, map_number)
    if detail is None:
        raise HTTPException(404, detail={"code": "replay.not_found"})
    return _detail(detail)


def _result(value: PostmatchResult) -> ResultResponse:
    if (
        value.result_id is None
        or value.dota_match_id is None
        or value.winner_side is None
    ):
        raise ValueError("replay.confirmed_result_invalid")
    return ResultResponse(
        result_id=value.result_id,
        match_id=value.raybet_match_id,
        map_number=value.map_number,
        dota_match_id=value.dota_match_id,
        winner_side=value.winner_side,
        duration_seconds=value.duration_seconds,
        radiant_kills=value.radiant_kills,
        dire_kills=value.dire_kills,
        observed_at=value.observed_at,
    )


def _detail(value: ReplayDetail) -> ReplayResponse:
    recommendations = []
    for item in value.recommendations:
        evaluation = item.evaluation
        recommendations.append(
            RecommendationResponse(
                recommendation_id=item.recommendation_id,
                action=item.action,
                recommended_side=item.recommended_side,
                confidence=item.confidence,
                risk_level=item.risk_level,
                reasons=list(item.reasons),
                warnings=list(item.warnings),
                decided_at=item.decided_at,
                evaluation=(
                    EvaluationResponse(
                        evaluation_id=evaluation.evaluation_id,
                        recommendation_correct=evaluation.recommendation_correct,
                        evaluated_at=evaluation.evaluated_at,
                    )
                    if evaluation is not None
                    else None
                ),
            )
        )
    return ReplayResponse(result=_result(value.result), recommendations=recommendations)
