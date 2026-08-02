from __future__ import annotations

from datetime import UTC, datetime
from typing import Protocol

from app.domain.live_context import LiveMatchContext
from app.domain.strategy import StrategyRecommendation
from app.services.strategy_engine import StrategyEngine


class StrategyContextBuilder(Protocol):
    def build(
        self, match_id: str, map_number: int, *, as_of: datetime | None = None
    ) -> LiveMatchContext: ...


class StrategyStore(Protocol):
    def record(
        self, recommendation: StrategyRecommendation
    ) -> StrategyRecommendation: ...

    def latest(
        self, match_id: str, map_number: int, *, as_of: datetime
    ) -> StrategyRecommendation | None: ...

    def history(
        self,
        match_id: str,
        map_number: int,
        *,
        as_of: datetime,
        limit: int,
    ) -> tuple[StrategyRecommendation, ...]: ...

    def list_history(
        self, *, as_of: datetime, limit: int, offset: int
    ) -> tuple[StrategyRecommendation, ...]: ...


class StrategyService:
    def __init__(
        self,
        contexts: StrategyContextBuilder,
        engine: StrategyEngine,
        repository: StrategyStore,
    ) -> None:
        self._contexts = contexts
        self._engine = engine
        self._repository = repository

    def evaluate(
        self,
        match_id: str,
        map_number: int,
        *,
        as_of: datetime | None = None,
    ) -> StrategyRecommendation:
        context = self._contexts.build(match_id, map_number, as_of=as_of)
        return self._repository.record(self._engine.evaluate(context))

    def latest(
        self,
        match_id: str,
        map_number: int,
        *,
        as_of: datetime | None = None,
    ) -> StrategyRecommendation | None:
        return self._repository.latest(
            match_id, map_number, as_of=_effective_time(as_of)
        )

    def history(
        self,
        match_id: str,
        map_number: int,
        *,
        as_of: datetime | None = None,
        limit: int = 50,
    ) -> tuple[StrategyRecommendation, ...]:
        if not 1 <= limit <= 100:
            raise ValueError("strategy.history_limit_invalid")
        return self._repository.history(
            match_id,
            map_number,
            as_of=_effective_time(as_of),
            limit=limit,
        )

    def list_history(
        self,
        *,
        as_of: datetime | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[StrategyRecommendation, ...]:
        if not 1 <= limit <= 100:
            raise ValueError("strategy.history_limit_invalid")
        if not 0 <= offset <= 100_000:
            raise ValueError("strategy.history_offset_invalid")
        return self._repository.list_history(
            as_of=_effective_time(as_of), limit=limit, offset=offset
        )


def _effective_time(value: datetime | None) -> datetime:
    effective = value or datetime.now(UTC)
    if effective.utcoffset() is None:
        raise ValueError("as_of must be timezone-aware")
    return effective.astimezone(UTC)
