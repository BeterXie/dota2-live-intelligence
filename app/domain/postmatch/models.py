from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

PostmatchStatus = Literal["pending", "confirmed", "conflict"]
WinnerSide = Literal["radiant", "dire"]


@dataclass(frozen=True, slots=True)
class CoreMapResult:
    dota_match_id: int
    winner_side: WinnerSide
    duration_seconds: int
    radiant_kills: int
    dire_kills: int
    observed_at: datetime
    evidence_hash: str


@dataclass(frozen=True, slots=True)
class OpenDotaIdentity:
    opendota_team_one_id: int
    opendota_team_two_id: int
    league_id: int


@dataclass(frozen=True, slots=True)
class OpenDotaMatchObservation:
    match_id: int
    radiant_team_id: int
    dire_team_id: int
    league_id: int
    start_time: int
    radiant_win: bool
    duration_seconds: int
    radiant_kills: int
    dire_kills: int
    radiant_heroes: tuple[int, ...]
    dire_heroes: tuple[int, ...]
    observed_at: datetime
    evidence_hash: str


@dataclass(frozen=True, slots=True)
class PostmatchResult:
    result_id: int | None
    raybet_match_id: str
    map_number: int
    draft_version: int
    status: PostmatchStatus
    winner_side: WinnerSide | None
    raybet_winner_side: WinnerSide | None
    opendota_winner_side: WinnerSide | None
    dota_match_id: int | None
    duration_seconds: int | None
    radiant_kills: int | None
    dire_kills: int | None
    blockers: tuple[str, ...]
    raybet_evidence_hash: str
    opendota_evidence_hash: str | None
    input_hash: str
    observed_at: datetime

    def __post_init__(self) -> None:
        if not self.raybet_match_id or not 1 <= self.map_number <= 5:
            raise ValueError("postmatch.identity_invalid")
        if self.draft_version <= 0 or self.observed_at.utcoffset() is None:
            raise ValueError("postmatch.time_or_draft_invalid")
        for digest in (
            self.raybet_evidence_hash,
            self.opendota_evidence_hash,
            self.input_hash,
        ):
            if digest is not None and (
                len(digest) != 64
                or any(character not in "0123456789abcdef" for character in digest)
            ):
                raise ValueError("postmatch.evidence_hash_invalid")
        if self.status == "confirmed" and (
            self.winner_side is None
            or self.raybet_winner_side != self.winner_side
            or self.opendota_winner_side != self.winner_side
            or self.dota_match_id is None
        ):
            raise ValueError("postmatch.confirmed_result_incomplete")


@dataclass(frozen=True, slots=True)
class StrategyEvaluation:
    evaluation_id: int
    recommendation_id: int
    result_id: int
    dota_match_id: int
    final_winner_side: WinnerSide
    recommendation_correct: bool | None
    evaluated_at: datetime


@dataclass(frozen=True, slots=True)
class ReplayRecommendation:
    recommendation_id: int
    action: str
    recommended_side: WinnerSide | None
    confidence: float
    risk_level: str
    reasons: tuple[str, ...]
    warnings: tuple[str, ...]
    decided_at: datetime
    evaluation: StrategyEvaluation | None


@dataclass(frozen=True, slots=True)
class ReplayDetail:
    result: PostmatchResult
    recommendations: tuple[ReplayRecommendation, ...]
