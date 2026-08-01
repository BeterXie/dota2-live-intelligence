from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class OddsQuote:
    snapshot_id: int
    raybet_match_id: str
    odds_group_id: str | None
    market_type: str
    period: str
    side: str | None
    outcome_key: str
    price: float
    status: str | None
    observed_at: datetime

    def __post_init__(self) -> None:
        if self.observed_at.utcoffset() is None:
            raise ValueError("observed_at must be timezone-aware")
        if self.price <= 1:
            raise ValueError("decimal price must be greater than one")


@dataclass(frozen=True, slots=True)
class OddsOutcome:
    side: str | None
    outcome_key: str
    price: float
    status: str | None

    def __post_init__(self) -> None:
        if self.price <= 1:
            raise ValueError("decimal price must be greater than one")


@dataclass(frozen=True, slots=True)
class OddsGroup:
    raybet_match_id: str
    odds_group_id: str
    market_type: str
    period: str
    observed_at: datetime
    outcomes: tuple[OddsOutcome, ...]

    def __post_init__(self) -> None:
        if self.observed_at.utcoffset() is None:
            raise ValueError("observed_at must be timezone-aware")
        if len(self.outcomes) < 2:
            raise ValueError("an odds group must contain at least two outcomes")
        if len({outcome.outcome_key for outcome in self.outcomes}) != len(
            self.outcomes
        ):
            raise ValueError("odds outcomes must be unique")
