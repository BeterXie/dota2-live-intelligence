from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import AwareDatetime, BaseModel, ConfigDict

from app.api.dependencies import get_strategy_service, require_loopback
from app.domain.strategy import StrategyRecommendation
from app.services.live_context import ContextMatchNotFoundError
from app.services.strategy import StrategyService

router = APIRouter(
    prefix="/api/matches/{match_id}/maps/{map_number}/strategy",
    tags=["strategy"],
)
history_router = APIRouter(prefix="/api/strategy", tags=["strategy"])

MatchId = Annotated[
    str,
    Path(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_-]+$"),
]
MapNumber = Annotated[int, Path(ge=1, le=5)]


class InputReferenceResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    input_type: str
    identifier: str
    observed_at: datetime


class StrategyRecommendationResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    recommendation_id: int
    match_id: str
    map_number: int
    strategy_version: str
    action: Literal["no_action", "observe", "consider_bet", "avoid"]
    recommended_side: Literal["radiant", "dire"] | None
    market_type: str | None
    minimum_price: float | None
    observed_price: float | None
    model_probability: float | None
    market_probability: float | None
    edge: float | None
    confidence: float
    risk_level: Literal["low", "medium", "high"]
    reasons: tuple[str, ...]
    warnings: tuple[str, ...]
    context_references: tuple[InputReferenceResponse, ...]
    context_hash: str
    decided_at: datetime


def _response(
    recommendation: StrategyRecommendation,
) -> StrategyRecommendationResponse:
    if recommendation.recommendation_id is None:
        raise ValueError("strategy.persisted_recommendation_id_required")
    return StrategyRecommendationResponse(
        recommendation_id=recommendation.recommendation_id,
        match_id=recommendation.raybet_match_id,
        map_number=recommendation.map_number,
        strategy_version=recommendation.strategy_version,
        action=recommendation.action,
        recommended_side=recommendation.recommended_side,
        market_type=recommendation.market_type,
        minimum_price=recommendation.minimum_price,
        observed_price=recommendation.observed_price,
        model_probability=recommendation.model_probability,
        market_probability=recommendation.market_probability,
        edge=recommendation.edge,
        confidence=recommendation.confidence,
        risk_level=recommendation.risk_level,
        reasons=recommendation.reasons,
        warnings=recommendation.warnings,
        context_references=tuple(
            InputReferenceResponse(
                input_type=reference.input_type,
                identifier=reference.identifier,
                observed_at=reference.observed_at,
            )
            for reference in recommendation.context_references
        ),
        context_hash=recommendation.context_hash,
        decided_at=recommendation.decided_at,
    )


@history_router.get(
    "/history", response_model=tuple[StrategyRecommendationResponse, ...]
)
def all_strategy_history(
    service: Annotated[StrategyService, Depends(get_strategy_service)],
    as_of: Annotated[AwareDatetime | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
) -> tuple[StrategyRecommendationResponse, ...]:
    return tuple(
        _response(recommendation)
        for recommendation in service.list_history(
            as_of=as_of, limit=limit, offset=offset
        )
    )


@router.get("/latest", response_model=StrategyRecommendationResponse | None)
def latest_strategy(
    service: Annotated[StrategyService, Depends(get_strategy_service)],
    match_id: MatchId,
    map_number: MapNumber,
    as_of: Annotated[AwareDatetime | None, Query()] = None,
) -> StrategyRecommendationResponse | None:
    recommendation = service.latest(match_id, map_number, as_of=as_of)
    return _response(recommendation) if recommendation is not None else None


@router.get("/history", response_model=tuple[StrategyRecommendationResponse, ...])
def strategy_history(
    service: Annotated[StrategyService, Depends(get_strategy_service)],
    match_id: MatchId,
    map_number: MapNumber,
    as_of: Annotated[AwareDatetime | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> tuple[StrategyRecommendationResponse, ...]:
    return tuple(
        _response(recommendation)
        for recommendation in service.history(
            match_id, map_number, as_of=as_of, limit=limit
        )
    )


@router.post(
    "/evaluate",
    response_model=StrategyRecommendationResponse,
    dependencies=[Depends(require_loopback)],
)
def evaluate_strategy(
    service: Annotated[StrategyService, Depends(get_strategy_service)],
    match_id: MatchId,
    map_number: MapNumber,
    as_of: Annotated[AwareDatetime | None, Query()] = None,
) -> StrategyRecommendationResponse:
    try:
        return _response(service.evaluate(match_id, map_number, as_of=as_of))
    except ContextMatchNotFoundError as error:
        raise HTTPException(
            status_code=404, detail={"code": "match.not_found"}
        ) from error
    except ValueError as error:
        raise HTTPException(status_code=422, detail={"code": str(error)}) from error
