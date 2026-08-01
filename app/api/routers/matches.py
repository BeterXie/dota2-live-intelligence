from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import AwareDatetime, BaseModel, ConfigDict

from app.api.dependencies import get_match_service
from app.services.matches import (
    MatchDetailView,
    MatchListItem,
    MatchListPage,
    MatchMapNotFoundError,
    MatchNotFoundError,
    MatchService,
)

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
    phase: Literal["prematch", "live"]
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
    phase: Literal["prematch", "live"]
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


class StreamStatusResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    available: bool
    source: Literal["raybet"]
    observed_at: datetime
    freshness_seconds: int
    error_code: str | None


class MatchDetailReadinessResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    match: Literal["ready", "blocked"]
    odds: Literal["ready", "missing", "stale"]
    stream: Literal["ready", "missing", "stale", "blocked"]
    blockers: tuple[str, ...]


class MatchDetailResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    match: MatchResponse
    current_map: int | None
    selected_map: int | None
    maps: tuple[int, ...]
    stream_status: StreamStatusResponse | None
    readiness: MatchDetailReadinessResponse
    as_of: datetime


def _item_response(item: MatchListItem) -> MatchResponse:
    latest_odds = None
    if item.latest_odds is not None:
        group = item.latest_odds.group
        latest_odds = LatestOddsResponse(
            odds_group_id=group.odds_group_id,
            market_type=group.market_type,
            period=group.period,
            observed_at=group.observed_at,
            source="raybet",
            phase=item.latest_odds.phase,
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
    return MatchResponse(
        match_id=match.raybet_match_id,
        tournament=match.tournament,
        team_one=match.team_one,
        team_two=match.team_two,
        scheduled_at=match.scheduled_at,
        best_of=match.best_of,
        status=match.status,
        phase=match.phase,
        updated_at=match.updated_at,
        source="raybet",
        latest_odds=latest_odds,
        readiness=ReadinessResponse(
            match=item.readiness.match,
            odds=item.readiness.odds,
            blockers=item.readiness.blockers,
        ),
    )


def _response(page: MatchListPage) -> MatchListResponse:
    return MatchListResponse(
        items=tuple(_item_response(item) for item in page.items),
        total=page.total,
        limit=page.limit,
        offset=page.offset,
        as_of=page.as_of,
    )


def _detail_response(detail: MatchDetailView) -> MatchDetailResponse:
    stream_status = None
    if detail.stream_status is not None:
        stream_status = StreamStatusResponse(
            available=detail.stream_status.available,
            source="raybet",
            observed_at=detail.stream_status.observed_at,
            freshness_seconds=detail.stream_status.freshness_seconds,
            error_code=detail.stream_status.error_code,
        )
    return MatchDetailResponse(
        match=_item_response(detail.item),
        current_map=detail.current_map,
        selected_map=detail.selected_map,
        maps=detail.maps,
        stream_status=stream_status,
        readiness=MatchDetailReadinessResponse(
            match=detail.item.readiness.match,
            odds=detail.item.readiness.odds,
            stream=detail.stream_readiness,
            blockers=detail.blockers,
        ),
        as_of=detail.as_of,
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


def _get_detail(
    service: MatchService,
    match_id: str,
    map_number: int | None,
    as_of: datetime | None,
) -> MatchDetailResponse:
    try:
        detail = service.get_match(
            match_id, map_number=map_number, as_of=as_of
        )
    except MatchNotFoundError as error:
        raise HTTPException(
            status_code=404, detail={"code": "match.not_found"}
        ) from error
    except MatchMapNotFoundError as error:
        raise HTTPException(
            status_code=404, detail={"code": "match.map_not_found"}
        ) from error
    return _detail_response(detail)


@router.get("/{match_id}", response_model=MatchDetailResponse)
def get_match(
    service: Annotated[MatchService, Depends(get_match_service)],
    match_id: Annotated[
        str,
        Path(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_-]+$"),
    ],
    as_of: Annotated[AwareDatetime | None, Query()] = None,
) -> MatchDetailResponse:
    return _get_detail(service, match_id, None, as_of)


@router.get("/{match_id}/maps/{map_number}", response_model=MatchDetailResponse)
def get_match_map(
    service: Annotated[MatchService, Depends(get_match_service)],
    match_id: Annotated[
        str,
        Path(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_-]+$"),
    ],
    map_number: Annotated[int, Path(ge=1, le=10)],
    as_of: Annotated[AwareDatetime | None, Query()] = None,
) -> MatchDetailResponse:
    return _get_detail(service, match_id, map_number, as_of)
