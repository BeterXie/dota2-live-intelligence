"""Application service for the operator-facing match list."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal, Protocol

from app.domain.matches import MatchSummary, StoredMatchDetail
from app.domain.odds import OddsGroup
from app.domain.streams import StreamStatus

ODDS_FRESHNESS_SECONDS = 120
STREAM_FRESHNESS_SECONDS = 120


class MatchReader(Protocol):
    def count(self, *, status: str | None, as_of: datetime) -> int: ...

    def list(
        self,
        *,
        limit: int,
        offset: int,
        status: str | None,
        as_of: datetime,
    ) -> tuple[MatchSummary, ...]: ...

    def get_detail(
        self, match_id: str, *, as_of: datetime
    ) -> StoredMatchDetail | None: ...


class OddsReader(Protocol):
    def latest_complete_groups(
        self,
        match_ids: tuple[str, ...],
        *,
        as_of: datetime,
    ) -> dict[str, OddsGroup]: ...

    def latest_complete_group_for_period(
        self,
        match_id: str,
        *,
        period: str,
        as_of: datetime,
    ) -> OddsGroup | None: ...


class StreamReader(Protocol):
    def latest(self, match_id: str, *, as_of: datetime) -> StreamStatus | None: ...


class PrematchOddsReader(Protocol):
    def latest_complete_group_for_period(
        self, match_id: str, *, period: str, as_of: datetime
    ) -> OddsGroup | None: ...


@dataclass(frozen=True, slots=True)
class Readiness:
    match: str
    odds: str
    blockers: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class LatestOdds:
    group: OddsGroup
    source: str
    phase: Literal["prematch", "live"]
    freshness_seconds: int


@dataclass(frozen=True, slots=True)
class MatchListItem:
    match: MatchSummary
    source: str
    latest_odds: LatestOdds | None
    readiness: Readiness


@dataclass(frozen=True, slots=True)
class MatchListPage:
    items: tuple[MatchListItem, ...]
    total: int
    limit: int
    offset: int
    as_of: datetime


@dataclass(frozen=True, slots=True)
class StreamStatusView:
    available: bool
    source: str
    observed_at: datetime
    freshness_seconds: int
    error_code: str | None


@dataclass(frozen=True, slots=True)
class MatchDetailView:
    item: MatchListItem
    current_map: int | None
    selected_map: int | None
    maps: tuple[int, ...]
    stream_status: StreamStatusView | None
    stream_readiness: str
    blockers: tuple[str, ...]
    as_of: datetime


class MatchNotFoundError(LookupError):
    pass


class MatchMapNotFoundError(LookupError):
    pass


class MatchService:
    def __init__(
        self,
        matches: MatchReader,
        odds: OddsReader,
        streams: StreamReader | None = None,
        prematch_odds: PrematchOddsReader | None = None,
    ) -> None:
        self._matches = matches
        self._odds = odds
        self._streams = streams
        self._prematch_odds = prematch_odds

    def list_matches(
        self,
        *,
        limit: int,
        offset: int,
        status: str | None,
        as_of: datetime | None,
    ) -> MatchListPage:
        effective_as_of = as_of or datetime.now(UTC)
        if effective_as_of.utcoffset() is None:
            raise ValueError("as_of must be timezone-aware")
        effective_as_of = effective_as_of.astimezone(UTC)
        matches = self._matches.list(
            limit=limit,
            offset=offset,
            status=status,
            as_of=effective_as_of,
        )
        live_odds_by_match = self._odds.latest_complete_groups(
            tuple(
                match.raybet_match_id
                for match in matches
                if match.phase == "live"
            ),
            as_of=effective_as_of,
        )
        items = tuple(
            self._build_item(
                match,
                (
                    self._prematch_odds.latest_complete_group_for_period(
                        match.raybet_match_id,
                        period="map_1",
                        as_of=effective_as_of,
                    )
                    if match.phase == "prematch"
                    and self._prematch_odds is not None
                    else live_odds_by_match.get(match.raybet_match_id)
                ),
                effective_as_of,
            )
            for match in matches
        )
        return MatchListPage(
            items=items,
            total=self._matches.count(status=status, as_of=effective_as_of),
            limit=limit,
            offset=offset,
            as_of=effective_as_of,
        )

    def get_match(
        self,
        match_id: str,
        *,
        map_number: int | None,
        as_of: datetime | None,
    ) -> MatchDetailView:
        effective_as_of = as_of or datetime.now(UTC)
        if effective_as_of.utcoffset() is None:
            raise ValueError("as_of must be timezone-aware")
        effective_as_of = effective_as_of.astimezone(UTC)
        stored = self._matches.get_detail(match_id, as_of=effective_as_of)
        if stored is None:
            raise MatchNotFoundError(match_id)
        best_of = stored.match.best_of
        maps = (
            tuple(range(1, best_of + 1))
            if best_of is not None and 1 <= best_of <= 10
            else ()
        )
        if map_number is not None and map_number not in maps:
            raise MatchMapNotFoundError(f"{match_id}:{map_number}")
        selected_map = map_number or stored.current_map or (maps[0] if maps else None)
        if selected_map is None:
            odds = self._odds.latest_complete_groups(
                (match_id,), as_of=effective_as_of
            ).get(match_id)
        else:
            repository = (
                self._prematch_odds
                if stored.match.phase == "prematch"
                and self._prematch_odds is not None
                else self._odds
            )
            odds = repository.latest_complete_group_for_period(
                match_id, period=f"map_{selected_map}", as_of=effective_as_of
            )
        item = self._build_item(stored.match, odds, effective_as_of)
        status = (
            self._streams.latest(match_id, as_of=effective_as_of)
            if self._streams is not None
            else None
        )
        stream_view = None
        blockers = list(item.readiness.blockers)
        if status is None:
            stream_readiness = "missing"
            blockers.append("stream.status_missing")
        else:
            freshness = max(
                0, int((effective_as_of - status.observed_at).total_seconds())
            )
            stream_view = StreamStatusView(
                available=status.available,
                source=status.source,
                observed_at=status.observed_at,
                freshness_seconds=freshness,
                error_code=status.error_code,
            )
            if not status.available:
                stream_readiness = "blocked"
                blockers.append("stream.unavailable")
            elif freshness > STREAM_FRESHNESS_SECONDS:
                stream_readiness = "stale"
                blockers.append("stream.stale")
            else:
                stream_readiness = "ready"
        return MatchDetailView(
            item=item,
            current_map=stored.current_map,
            selected_map=selected_map,
            maps=maps,
            stream_status=stream_view,
            stream_readiness=stream_readiness,
            blockers=tuple(blockers),
            as_of=effective_as_of,
        )

    @staticmethod
    def _build_item(
        match: MatchSummary,
        odds: OddsGroup | None,
        as_of: datetime,
    ) -> MatchListItem:
        blockers: list[str] = []
        match_readiness = "ready"
        if not match.team_one or not match.team_two or not match.status:
            match_readiness = "blocked"
            blockers.append("match.core_fields_missing")

        latest_odds: LatestOdds | None = None
        if odds is None:
            odds_readiness = "missing"
            blockers.append("odds.complete_group_missing")
        else:
            freshness_seconds = max(0, int((as_of - odds.observed_at).total_seconds()))
            odds_readiness = (
                "ready"
                if freshness_seconds <= ODDS_FRESHNESS_SECONDS
                else "stale"
            )
            if odds_readiness == "stale":
                blockers.append("odds.stale")
            latest_odds = LatestOdds(
                group=odds,
                source="raybet",
                phase=match.phase,
                freshness_seconds=freshness_seconds,
            )
        return MatchListItem(
            match=match,
            source="raybet",
            latest_odds=latest_odds,
            readiness=Readiness(
                match=match_readiness,
                odds=odds_readiness,
                blockers=tuple(blockers),
            ),
        )
