from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from math import isfinite
from typing import Literal


def _valid_digest(value: str) -> bool:
    return (
        len(value) == 64
        and value == value.casefold()
        and all(character in "0123456789abcdef" for character in value)
    )


@dataclass(frozen=True, slots=True)
class RoshScoreResult:
    relative_advantage_score: float | None
    radiant_score: float | None
    dire_score: float | None
    advantage_side: Literal["radiant", "dire", "even", "unknown"]
    confidence: float
    scoring_mode: Literal["pure", "player_adjusted"]
    player_coverage_count: int
    source_week: int
    cache_week_start: int
    source_observed_at: datetime
    factors: tuple[str, ...]
    source_references: tuple[tuple[str, str], ...]
    formula_version: str
    evidence_hash: str
    input_hash: str

    def __post_init__(self) -> None:
        if not 0 <= self.confidence <= 1:
            raise ValueError("rosh.confidence_invalid")
        if not self.formula_version.strip():
            raise ValueError("rosh.formula_version_required")
        if not 0 <= self.player_coverage_count <= 10:
            raise ValueError("rosh.player_coverage_invalid")
        if self.scoring_mode == "player_adjusted" and self.player_coverage_count != 10:
            raise ValueError("rosh.player_adjustment_full_coverage_required")
        if any(
            value is not None and not isfinite(value)
            for value in (
                self.relative_advantage_score,
                self.radiant_score,
                self.dire_score,
            )
        ):
            raise ValueError("rosh.score_invalid")
        if self.source_observed_at.utcoffset() is None:
            raise ValueError("source_observed_at must be timezone-aware")
        if not _valid_digest(self.evidence_hash):
            raise ValueError("rosh.evidence_hash_invalid")
        if not _valid_digest(self.input_hash):
            raise ValueError("rosh.input_hash_invalid")


@dataclass(frozen=True, slots=True)
class RoshAnalysis:
    analysis_id: int | None
    raybet_match_id: str
    map_number: int
    draft_version: int
    result: RoshScoreResult
    analyzed_at: datetime

    def __post_init__(self) -> None:
        if not self.raybet_match_id.strip():
            raise ValueError("rosh.match_id_required")
        if not 1 <= self.map_number <= 5:
            raise ValueError("rosh.map_invalid")
        if self.draft_version <= 0:
            raise ValueError("rosh.draft_version_invalid")
        if self.analyzed_at.utcoffset() is None:
            raise ValueError("analyzed_at must be timezone-aware")
