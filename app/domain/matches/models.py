"""Match contracts independent from storage and HTTP."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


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
    team_one_id: int | None = None
    team_two_id: int | None = None

    def __post_init__(self) -> None:
        for field_name in ("scheduled_at", "updated_at"):
            value = getattr(self, field_name)
            if value is not None and value.utcoffset() is None:
                raise ValueError(f"{field_name} must be timezone-aware")
        if any(
            value is not None and value <= 0
            for value in (self.team_one_id, self.team_two_id)
        ):
            raise ValueError("team IDs must be positive")


@dataclass(frozen=True, slots=True)
class RayBetMatchObservation:
    """One normalized, public-safe RayBet match-list observation."""

    raybet_match_id: str
    tournament: str | None
    team_one: str
    team_two: str
    team_one_id: int | None
    team_two_id: int | None
    scheduled_at: datetime | None
    best_of: int | None
    status: str
    current_map: int | None
    observed_at: datetime

    def __post_init__(self) -> None:
        for field_name in ("scheduled_at", "observed_at"):
            value = getattr(self, field_name)
            if value is not None and value.utcoffset() is None:
                raise ValueError(f"{field_name} must be timezone-aware")


@dataclass(frozen=True, slots=True)
class StoredMatchDetail:
    match: MatchSummary
    current_map: int | None

    def __post_init__(self) -> None:
        if self.current_map is not None and self.current_map <= 0:
            raise ValueError("current_map must be positive")
