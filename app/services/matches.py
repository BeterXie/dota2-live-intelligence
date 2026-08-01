"""Application service for the operator-facing match list."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol

from app.domain.matches import MatchSummary
from app.domain.odds import OddsGroup

ODDS_FRESHNESS_SECONDS = 120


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


class OddsReader(Protocol):
    def latest_complete_groups(
        self,
        match_ids: tuple[str, ...],
        *,
        as_of: datetime,
    ) -> dict[str, OddsGroup]: ...


@dataclass(frozen=True, slots=True)
class Readiness:
    match: str
    odds: str
    blockers: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class LatestOdds:
    group: OddsGroup
    source: str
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


class MatchService:
    def __init__(self, matches: MatchReader, odds: OddsReader) -> None:
        self._matches = matches
        self._odds = odds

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
        odds_by_match = self._odds.latest_complete_groups(
            tuple(match.raybet_match_id for match in matches),
            as_of=effective_as_of,
        )
        items = tuple(
            self._build_item(
                match, odds_by_match.get(match.raybet_match_id), effective_as_of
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
