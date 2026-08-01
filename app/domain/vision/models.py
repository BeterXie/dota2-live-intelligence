from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal


@dataclass(frozen=True, slots=True)
class VisionRecognizedState:
    game_time_seconds: int
    radiant_networth: int | None
    dire_networth: int | None
    radiant_kills: int | None
    dire_kills: int | None
    is_paused: bool | None
    confidence: float
    networth_advantage_side: Literal["radiant", "dire"] | None = None
    networth_advantage_min: int | None = None
    networth_advantage_max: int | None = None

    def __post_init__(self) -> None:
        if self.game_time_seconds < 0:
            raise ValueError("vision.clock_invalid")
        exact = self.radiant_networth is not None or self.dire_networth is not None
        bucket = any(
            value is not None
            for value in (
                self.networth_advantage_side,
                self.networth_advantage_min,
                self.networth_advantage_max,
            )
        )
        if exact == bucket:
            raise ValueError("vision.economy_evidence_invalid")
        if exact and (
            self.radiant_networth is None
            or self.dire_networth is None
            or self.radiant_networth < 0
            or self.dire_networth < 0
        ):
            raise ValueError("vision.networth_invalid")
        if bucket and (
            self.networth_advantage_side not in {"radiant", "dire"}
            or self.networth_advantage_min is None
            or self.networth_advantage_max is None
            or self.networth_advantage_min < 0
            or self.networth_advantage_max < self.networth_advantage_min
        ):
            raise ValueError("vision.networth_advantage_invalid")
        if any(
            kills is not None and kills < 0
            for kills in (self.radiant_kills, self.dire_kills)
        ):
            raise ValueError("vision.kills_invalid")
        if not 0 <= self.confidence <= 1:
            raise ValueError("vision.confidence_invalid")

    @property
    def has_exact_networth(self) -> bool:
        return self.radiant_networth is not None and self.dire_networth is not None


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
        if self.acceptance == "accepted" and not self.state.has_exact_networth:
            raise ValueError("vision.accepted_exact_networth_required")
