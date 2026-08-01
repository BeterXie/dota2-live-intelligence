from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from math import isfinite
from typing import Literal

from app.domain.live_context import InputReference

StrategyAction = Literal["no_action", "observe", "consider_bet", "avoid"]
StrategySide = Literal["radiant", "dire"]


@dataclass(frozen=True, slots=True)
class RuleSignal:
    rule: str
    direction: Literal["radiant", "dire", "neutral"]
    strength: float
    reasons: tuple[str, ...]
    warnings: tuple[str, ...] = ()
    market_probabilities: tuple[tuple[str, float], ...] = ()

    def __post_init__(self) -> None:
        if not self.rule.strip():
            raise ValueError("strategy.rule_required")
        if not 0 <= self.strength <= 1 or not isfinite(self.strength):
            raise ValueError("strategy.signal_strength_invalid")
        if any(
            not 0 <= probability <= 1 or not isfinite(probability)
            for _, probability in self.market_probabilities
        ):
            raise ValueError("strategy.market_probability_invalid")


@dataclass(frozen=True, slots=True)
class StrategyRecommendation:
    recommendation_id: int | None
    raybet_match_id: str
    map_number: int
    strategy_version: str
    action: StrategyAction
    recommended_side: StrategySide | None
    market_type: str | None
    minimum_price: float | None
    observed_price: float | None
    model_probability: float | None
    market_probability: float | None
    edge: float | None
    confidence: float
    risk_level: Literal["low", "medium", "high"]
    reasons: tuple[str, ...]
    warnings: tuple[str, ...]
    context_references: tuple[InputReference, ...]
    context_hash: str
    decided_at: datetime

    def __post_init__(self) -> None:
        if not self.raybet_match_id.strip():
            raise ValueError("strategy.match_id_required")
        if not 1 <= self.map_number <= 5:
            raise ValueError("strategy.map_invalid")
        if not self.strategy_version.strip():
            raise ValueError("strategy.version_required")
        if not 0 <= self.confidence <= 1 or not isfinite(self.confidence):
            raise ValueError("strategy.confidence_invalid")
        for value in (
            self.minimum_price,
            self.observed_price,
            self.model_probability,
            self.market_probability,
            self.edge,
        ):
            if value is not None and not isfinite(value):
                raise ValueError("strategy.numeric_value_invalid")
        if self.minimum_price is not None and self.minimum_price <= 1:
            raise ValueError("strategy.minimum_price_invalid")
        if self.observed_price is not None and self.observed_price <= 1:
            raise ValueError("strategy.observed_price_invalid")
        if any(
            value is not None and not 0 <= value <= 1
            for value in (self.model_probability, self.market_probability)
        ):
            raise ValueError("strategy.probability_invalid")
        if (
            len(self.context_hash) != 64
            or self.context_hash != self.context_hash.casefold()
            or any(
                character not in "0123456789abcdef" for character in self.context_hash
            )
        ):
            raise ValueError("strategy.context_hash_invalid")
        if self.decided_at.utcoffset() is None:
            raise ValueError("decided_at must be timezone-aware")
