from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from app.domain.draft import DraftVersion
from app.domain.matches import MatchSummary
from app.domain.odds import OddsGroup
from app.domain.rosh import RoshAnalysis
from app.domain.streams import StreamStatus
from app.domain.teams import ProviderTeamPair


@dataclass(frozen=True, slots=True)
class InputReference:
    input_type: str
    identifier: str
    observed_at: datetime

    def __post_init__(self) -> None:
        if self.observed_at.utcoffset() is None:
            raise ValueError("observed_at must be timezone-aware")


@dataclass(frozen=True, slots=True)
class GameStateContext:
    game_time_seconds: int
    radiant_networth: int
    dire_networth: int
    radiant_kills: int | None
    dire_kills: int | None
    is_paused: bool | None
    confidence: float
    source: Literal["manual_correction", "vision"]
    captured_at: datetime
    source_reference: str

    @property
    def networth_lead(self) -> int:
        return self.radiant_networth - self.dire_networth


@dataclass(frozen=True, slots=True)
class ContextReadiness:
    match: str
    teams: str
    odds: str
    stream: str
    draft: str
    game_state: str
    rosh: str
    strategy: str
    blockers: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class LiveMatchContext:
    match: MatchSummary
    map_number: int
    teams: ProviderTeamPair | None
    draft: DraftVersion | None
    game_state: GameStateContext | None
    odds: OddsGroup | None
    rosh: RoshAnalysis | None
    stream: StreamStatus | None
    readiness: ContextReadiness
    input_references: tuple[InputReference, ...]
    as_of: datetime

    def __post_init__(self) -> None:
        if self.as_of.utcoffset() is None:
            raise ValueError("as_of must be timezone-aware")
