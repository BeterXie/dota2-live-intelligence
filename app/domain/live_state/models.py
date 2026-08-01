from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class GameStateSnapshot:
    snapshot_id: int | None
    raybet_match_id: str
    map_number: int
    game_time_seconds: int
    radiant_networth: int
    dire_networth: int
    radiant_kills: int | None
    dire_kills: int | None
    source: str
    confidence: float
    captured_at: datetime
    created_by: str | None

    def __post_init__(self) -> None:
        if not 1 <= self.map_number <= 5:
            raise ValueError("game_state.map_invalid")
        if not 0 <= self.game_time_seconds <= 21_600:
            raise ValueError("game_state.clock_invalid")
        if self.radiant_networth < 0 or self.dire_networth < 0:
            raise ValueError("game_state.networth_invalid")
        if any(
            kills is not None and kills < 0
            for kills in (self.radiant_kills, self.dire_kills)
        ):
            raise ValueError("game_state.kills_invalid")
        if self.source not in {"manual_correction", "vision"}:
            raise ValueError("game_state.source_invalid")
        if not 0 <= self.confidence <= 1:
            raise ValueError("game_state.confidence_invalid")
        if self.captured_at.utcoffset() is None:
            raise ValueError("captured_at must be timezone-aware")
        if self.source == "manual_correction" and not (self.created_by or "").strip():
            raise ValueError("game_state.actor_required")

    @property
    def networth_lead(self) -> int:
        return self.radiant_networth - self.dire_networth
