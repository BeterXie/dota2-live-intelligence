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


@dataclass(frozen=True, slots=True)
class CollectedOddsOutcome:
    odds_id: str
    side: str | None
    line: float | None
    outcome_key: str
    price: float
    status: str | None
    source_observed_at: datetime | None

    def __post_init__(self) -> None:
        if self.price <= 1:
            raise ValueError("decimal price must be greater than one")
        if (
            self.source_observed_at is not None
            and self.source_observed_at.utcoffset() is None
        ):
            raise ValueError("source_observed_at must be timezone-aware")


@dataclass(frozen=True, slots=True)
class CollectedOddsGroup:
    raybet_match_id: str
    odds_group_id: str
    market_type: str
    period: str
    observed_at: datetime
    outcomes: tuple[CollectedOddsOutcome, ...]

    def __post_init__(self) -> None:
        if self.observed_at.utcoffset() is None:
            raise ValueError("observed_at must be timezone-aware")
        if len(self.outcomes) < 2:
            raise ValueError("a collected odds group must be complete")
        if len({outcome.outcome_key for outcome in self.outcomes}) != len(
            self.outcomes
        ):
            raise ValueError("collected outcomes must be unique")
