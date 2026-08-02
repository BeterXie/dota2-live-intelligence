from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal, Protocol

from app.domain.draft import (
    DraftContextTeam,
    DraftPreparation,
    TeamRosterCandidate,
)
from app.domain.heroes import Hero
from app.domain.matches import StoredMatchDetail
from app.domain.teams import ProviderTeamPair


class MatchStateReader(Protocol):
    def get_detail(
        self, match_id: str, *, as_of: datetime
    ) -> StoredMatchDetail | None: ...


class TeamIdentityReader(Protocol):
    def latest_pair_for_raybet(
        self,
        raybet_team_one_id: int,
        raybet_team_two_id: int,
        *,
        as_of: datetime,
    ) -> ProviderTeamPair | None: ...


class RosterReader(Protocol):
    def latest(
        self, canonical_team_id: int, *, as_of: datetime
    ) -> TeamRosterCandidate: ...


class HeroReader(Protocol):
    def list(self, *, limit: int = 200, offset: int = 0) -> tuple[Hero, ...]: ...


class DraftContextService:
    def __init__(
        self,
        matches: MatchStateReader,
        identities: TeamIdentityReader,
        rosters: RosterReader,
        heroes: HeroReader,
    ) -> None:
        self._matches = matches
        self._identities = identities
        self._rosters = rosters
        self._heroes = heroes

    def prepare(
        self, match_id: str, *, as_of: datetime | None
    ) -> DraftPreparation:
        effective_as_of = as_of or datetime.now(UTC)
        if effective_as_of.utcoffset() is None:
            raise ValueError("as_of must be timezone-aware")
        effective_as_of = effective_as_of.astimezone(UTC)
        heroes = self._heroes.list(limit=200)
        stored = self._matches.get_detail(match_id, as_of=effective_as_of)
        if stored is None:
            return self._unavailable(
                "draft_context.match_missing", heroes, effective_as_of
            )
        match = stored.match
        if (
            match.raybet_team_one_id is None
            or match.raybet_team_two_id is None
        ):
            return self._unavailable(
                "draft_context.raybet_team_ids_missing", heroes, effective_as_of
            )
        pair = self._identities.latest_pair_for_raybet(
            match.raybet_team_one_id,
            match.raybet_team_two_id,
            as_of=effective_as_of,
        )
        if pair is None:
            return self._unavailable(
                "draft_context.team_identity_missing", heroes, effective_as_of
            )
        first = self._rosters.latest(
            pair.team_one.canonical_team_id, as_of=effective_as_of
        )
        second = self._rosters.latest(
            pair.team_two.canonical_team_id, as_of=effective_as_of
        )
        return DraftPreparation(
            status="ready",
            reason="draft_context.ready",
            source="provider_identity_crosswalk",
            teams=(
                _team("team_one", first, match.team_one),
                _team("team_two", second, match.team_two),
            ),
            heroes=heroes,
            as_of=effective_as_of,
        )

    @staticmethod
    def _unavailable(
        reason: str, heroes: tuple[Hero, ...], as_of: datetime
    ) -> DraftPreparation:
        return DraftPreparation(
            status="unavailable",
            reason=reason,
            source="provider_identity_crosswalk",
            teams=(),
            heroes=heroes,
            as_of=as_of,
        )


def _team(
    match_side: Literal["team_one", "team_two"],
    roster: TeamRosterCandidate,
    fallback_name: str | None,
) -> DraftContextTeam:
    return DraftContextTeam(
        match_side=match_side,
        canonical_team_id=roster.canonical_team_id,
        team_name=roster.team_name or fallback_name,
        roster_match_id=roster.roster_match_id,
        players=roster.players,
    )
