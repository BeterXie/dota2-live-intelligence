"""Match contracts independent from storage and HTTP."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

MatchPhase = Literal["prematch", "live"]


@dataclass(frozen=True, slots=True)
class MatchSummary:
    raybet_match_id: str
    tournament: str | None
    team_one: str | None
    team_two: str | None
    scheduled_at: datetime | None
    best_of: int | None
    status: str | None
    updated_at: datetime
    raybet_team_one_id: int | None = None
    raybet_team_two_id: int | None = None
    phase: MatchPhase = "live"
    snapshot_id: int | None = None

    def __post_init__(self) -> None:
        for field_name in ("scheduled_at", "updated_at"):
            value = getattr(self, field_name)
            if value is not None and value.utcoffset() is None:
                raise ValueError(f"{field_name} must be timezone-aware")
        if any(
            value is not None and value <= 0
            for value in (self.raybet_team_one_id, self.raybet_team_two_id)
        ):
            raise ValueError("RayBet team IDs must be positive")


@dataclass(frozen=True, slots=True)
class RayBetMatchObservation:
    """One normalized, public-safe RayBet match-list observation."""

    raybet_match_id: str
    tournament: str | None
    team_one: str
    team_two: str
    raybet_team_one_id: int | None
    raybet_team_two_id: int | None
    scheduled_at: datetime | None
    best_of: int | None
    status: str
    current_map: int | None
    phase: MatchPhase
    raybet_match_type: int
    observed_at: datetime

    def __post_init__(self) -> None:
        for field_name in ("scheduled_at", "observed_at"):
            value = getattr(self, field_name)
            if value is not None and value.utcoffset() is None:
                raise ValueError(f"{field_name} must be timezone-aware")
        if self.phase == "prematch" and self.raybet_match_type != 3:
            raise ValueError("prematch observations require RayBet match type 3")
        if self.phase == "live" and self.raybet_match_type not in {1, 2}:
            raise ValueError("live observations require RayBet match type 1 or 2")


@dataclass(frozen=True, slots=True)
class StoredMatchDetail:
    match: MatchSummary
    current_map: int | None

    def __post_init__(self) -> None:
        if self.current_map is not None and self.current_map <= 0:
            raise ValueError("current_map must be positive")
