from __future__ import annotations

from datetime import UTC, datetime

from app.domain.draft import DraftCandidatePlayer, TeamRosterCandidate
from app.domain.heroes import Hero
from app.domain.matches import MatchSummary, StoredMatchDetail
from app.domain.teams import ProviderTeamIdentity, ProviderTeamPair
from app.services.draft_context import DraftContextService

AS_OF = datetime(2026, 8, 1, 12, tzinfo=UTC)


class Matches:
    def get_detail(
        self, match_id: str, *, as_of: datetime
    ) -> StoredMatchDetail | None:
        return StoredMatchDetail(
            MatchSummary(
                raybet_match_id=match_id,
                tournament="Test Cup",
                team_one="Alpha",
                team_two="Beta",
                scheduled_at=AS_OF,
                best_of=3,
                status="2",
                updated_at=AS_OF,
                raybet_team_one_id=101,
                raybet_team_two_id=202,
            ),
            current_map=1,
        )


class Identities:
    pair: ProviderTeamPair | None = ProviderTeamPair(
        ProviderTeamIdentity(None, 11, 101, None, None, "manual", AS_OF),
        ProviderTeamIdentity(None, 22, 202, None, None, "manual", AS_OF),
    )

    def latest_pair_for_raybet(
        self,
        raybet_team_one_id: int,
        raybet_team_two_id: int,
        *,
        as_of: datetime,
    ) -> ProviderTeamPair | None:
        return self.pair


class Rosters:
    def latest(
        self, canonical_team_id: int, *, as_of: datetime
    ) -> TeamRosterCandidate:
        return TeamRosterCandidate(
            canonical_team_id=canonical_team_id,
            team_name="Alpha" if canonical_team_id == 11 else "Beta",
            roster_match_id=9000 + canonical_team_id,
            players=tuple(
                DraftCandidatePlayer(
                    player_id=canonical_team_id * 100 + position,
                    player_name=f"Player {position}",
                    position=position,
                    confidence=0.8,
                    position_source="historical_pattern",
                )
                for position in range(1, 6)
            ),
        )


class Heroes:
    def list(self, *, limit: int = 200, offset: int = 0) -> tuple[Hero, ...]:
        return (Hero(1, "Anti-Mage", "agi", "Melee", "Carry", "antimage"),)


def test_context_uses_explicit_provider_pair_and_positioned_rosters() -> None:
    result = DraftContextService(
        Matches(), Identities(), Rosters(), Heroes()
    ).prepare("match-1", as_of=AS_OF)

    assert result.status == "ready"
    assert [team.canonical_team_id for team in result.teams] == [11, 22]
    assert [player.position for player in result.teams[0].players] == [1, 2, 3, 4, 5]
    assert result.heroes[0].hero_key == "antimage"


def test_context_fails_closed_when_provider_pair_is_missing() -> None:
    identities = Identities()
    identities.pair = None

    result = DraftContextService(
        Matches(), identities, Rosters(), Heroes()
    ).prepare("match-1", as_of=AS_OF)

    assert result.status == "unavailable"
    assert result.reason == "draft_context.team_identity_missing"
    assert result.teams == ()
    assert result.heroes
