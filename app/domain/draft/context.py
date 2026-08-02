from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from app.domain.heroes import Hero


@dataclass(frozen=True, slots=True)
class DraftCandidatePlayer:
    player_id: int
    player_name: str | None
    position: int
    confidence: float
    position_source: str

    def __post_init__(self) -> None:
        if self.player_id <= 0:
            raise ValueError("draft_context.player_id_invalid")
        if not 1 <= self.position <= 5:
            raise ValueError("draft_context.position_invalid")
        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError("draft_context.confidence_invalid")
        if not self.position_source.strip():
            raise ValueError("draft_context.position_source_required")


@dataclass(frozen=True, slots=True)
class TeamRosterCandidate:
    canonical_team_id: int
    team_name: str | None
    roster_match_id: int | None
    players: tuple[DraftCandidatePlayer, ...]

    def __post_init__(self) -> None:
        if self.canonical_team_id <= 0:
            raise ValueError("draft_context.canonical_team_id_invalid")
        if self.roster_match_id is not None and self.roster_match_id <= 0:
            raise ValueError("draft_context.roster_match_id_invalid")
        if len({player.player_id for player in self.players}) != len(self.players):
            raise ValueError("draft_context.player_duplicate")
        if len({player.position for player in self.players}) != len(self.players):
            raise ValueError("draft_context.position_duplicate")


@dataclass(frozen=True, slots=True)
class DraftContextTeam:
    match_side: Literal["team_one", "team_two"]
    canonical_team_id: int
    team_name: str | None
    roster_match_id: int | None
    players: tuple[DraftCandidatePlayer, ...]


@dataclass(frozen=True, slots=True)
class DraftPreparation:
    status: Literal["ready", "unavailable"]
    reason: str
    source: Literal["provider_identity_crosswalk"]
    teams: tuple[DraftContextTeam, ...]
    heroes: tuple[Hero, ...]
    as_of: datetime

    def __post_init__(self) -> None:
        if not self.reason.strip():
            raise ValueError("draft_context.reason_required")
        if self.as_of.utcoffset() is None:
            raise ValueError("draft_context.as_of_naive")
        if self.status == "ready" and len(self.teams) != 2:
            raise ValueError("draft_context.teams_incomplete")
        if self.status == "unavailable" and self.teams:
            raise ValueError("draft_context.unavailable_teams_present")
