from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import AwareDatetime, BaseModel, ConfigDict

from app.api.dependencies import get_match_service
from app.services.matches import MatchListPage, MatchService

router = APIRouter(prefix="/api/matches", tags=["matches"])


class OddsOutcomeResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    side: str | None
    outcome_key: str
    price: float
    status: str | None


class LatestOddsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    odds_group_id: str
    market_type: str
    period: str
    observed_at: datetime
    source: Literal["raybet"]
    freshness_seconds: int
    outcomes: tuple[OddsOutcomeResponse, ...]


class ReadinessResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    match: Literal["ready", "blocked"]
    odds: Literal["ready", "missing", "stale"]
    blockers: tuple[str, ...]


class MatchResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    match_id: str
    tournament: str | None
    team_one: str | None
    team_two: str | None
    scheduled_at: datetime | None
    best_of: int | None
    status: str | None
    updated_at: datetime
    source: Literal["raybet"]
    latest_odds: LatestOddsResponse | None
    readiness: ReadinessResponse


class MatchListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: tuple[MatchResponse, ...]
    total: int
    limit: int
    offset: int
    as_of: datetime


def _response(page: MatchListPage) -> MatchListResponse:
    items = []
    for item in page.items:
        latest_odds = None
        if item.latest_odds is not None:
            group = item.latest_odds.group
            latest_odds = LatestOddsResponse(
                odds_group_id=group.odds_group_id,
                market_type=group.market_type,
                period=group.period,
                observed_at=group.observed_at,
                source="raybet",
                freshness_seconds=item.latest_odds.freshness_seconds,
                outcomes=tuple(
                    OddsOutcomeResponse(
                        side=outcome.side,
                        outcome_key=outcome.outcome_key,
                        price=outcome.price,
                        status=outcome.status,
                    )
                    for outcome in group.outcomes
                ),
            )
        match = item.match
        items.append(
            MatchResponse(
                match_id=match.raybet_match_id,
                tournament=match.tournament,
                team_one=match.team_one,
                team_two=match.team_two,
                scheduled_at=match.scheduled_at,
                best_of=match.best_of,
                status=match.status,
                updated_at=match.updated_at,
                source="raybet",
                latest_odds=latest_odds,
                readiness=ReadinessResponse(
                    match=item.readiness.match,
                    odds=item.readiness.odds,
                    blockers=item.readiness.blockers,
                ),
            )
        )
    return MatchListResponse(
        items=tuple(items),
        total=page.total,
        limit=page.limit,
        offset=page.offset,
        as_of=page.as_of,
    )


@router.get("", response_model=MatchListResponse)
def list_matches(
    service: Annotated[MatchService, Depends(get_match_service)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
    status: Annotated[
        str | None,
        Query(min_length=1, max_length=32, pattern=r"^[a-z][a-z0-9_-]*$"),
    ] = None,
    as_of: Annotated[AwareDatetime | None, Query()] = None,
) -> MatchListResponse:
    return _response(
        service.list_matches(
            limit=limit,
            offset=offset,
            status=status,
            as_of=as_of,
        )
    )
