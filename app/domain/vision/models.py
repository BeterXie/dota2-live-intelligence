from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal


@dataclass(frozen=True, slots=True)
class VisionRecognizedState:
    game_time_seconds: int
    radiant_networth: int
    dire_networth: int
    radiant_kills: int | None
    dire_kills: int | None
    is_paused: bool | None
    confidence: float

    def __post_init__(self) -> None:
        if self.game_time_seconds < 0:
            raise ValueError("vision.clock_invalid")
        if self.radiant_networth < 0 or self.dire_networth < 0:
            raise ValueError("vision.networth_invalid")
        if any(
            kills is not None and kills < 0
            for kills in (self.radiant_kills, self.dire_kills)
        ):
            raise ValueError("vision.kills_invalid")
        if not 0 <= self.confidence <= 1:
            raise ValueError("vision.confidence_invalid")


@dataclass(frozen=True, slots=True)
class VisionObservation:
    observation_id: int | None
    raybet_match_id: str
    map_number: int
    state: VisionRecognizedState
    acceptance: Literal["accepted", "display_only"]
    frame_sha256: str
    captured_at: datetime

    def __post_init__(self) -> None:
        if not self.raybet_match_id.strip():
            raise ValueError("vision.match_id_required")
        if not 1 <= self.map_number <= 5:
            raise ValueError("vision.map_invalid")
        if (
            len(self.frame_sha256) != 64
            or self.frame_sha256 != self.frame_sha256.casefold()
            or any(
                character not in "0123456789abcdef" for character in self.frame_sha256
            )
        ):
            raise ValueError("vision.frame_digest_invalid")
        if self.captured_at.utcoffset() is None:
            raise ValueError("captured_at must be timezone-aware")
