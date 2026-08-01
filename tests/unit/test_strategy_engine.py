from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime

import pytest

from app.domain.draft import DraftSlot, DraftVersion
from app.domain.live_context import (
    ContextReadiness,
    GameStateContext,
    InputReference,
    LiveMatchContext,
)
from app.domain.matches import MatchSummary
from app.domain.odds import OddsGroup, OddsOutcome
from app.domain.rosh import RoshAnalysis, RoshScoreResult
from app.domain.strategy import (
    DraftScalingRule,
    EconomyTimingRule,
    OddsValueRule,
    RoshDirectionRule,
    StrategyRecommendation,
)
from app.domain.streams import StreamStatus
from app.domain.teams import ProviderTeamIdentity, ProviderTeamPair
from app.services.strategy import StrategyService
from app.services.strategy_engine import STRATEGY_VERSION, StrategyEngine

NOW = datetime(2026, 8, 1, 17, tzinfo=UTC)


def _context(
    *,
    networth_lead: int = 5_000,
    rosh_score: float = 8.7,
    blockers: tuple[str, ...] = (),
    mapped: bool = True,
) -> LiveMatchContext:
    slots = tuple(
        DraftSlot(
            1 if side == "radiant" else 2,
            side,
            position,
            hero_id,
        )
        for hero_id, (side, position) in enumerate(
            (
                *(("radiant", value) for value in range(1, 6)),
                *(("dire", value) for value in range(1, 6)),
            ),
            start=1,
        )
    )
    draft = DraftVersion(
        "match-1", 1, 2, slots, "manual_correction", True, "operator", NOW
    )
    rosh = RoshAnalysis(
        4,
        "match-1",
        1,
        2,
        RoshScoreResult(
            rosh_score,
            None,
            None,
            "radiant" if rosh_score > 0 else "dire",
            0.8,
            "pure",
            0,
            1,
            1,
            NOW,
            (),
            (),
            "dematus-rosh/test",
            "b" * 64,
            "a" * 64,
        ),
        NOW,
    )
    readiness = ContextReadiness(
        match="ready",
        teams="ready",
        odds="ready",
        stream="ready",
        draft="ready",
        game_state="ready",
        rosh="ready",
        strategy="ready" if not blockers else "blocked",
        blockers=blockers,
    )
    teams = (
        ProviderTeamPair(
            ProviderTeamIdentity(1, 1, 11, 101, 1001, "manual", NOW),
            ProviderTeamIdentity(2, 2, 22, 202, 1002, "manual", NOW),
        )
        if mapped
        else None
    )
    return LiveMatchContext(
        match=MatchSummary(
            "match-1",
            "league",
            "A",
            "B",
            NOW,
            3,
            "live",
            NOW,
            11,
            22,
            "live",
            1,
        ),
        map_number=1,
        teams=teams,
        draft=draft,
        game_state=GameStateContext(
            600,
            20_000 + max(networth_lead, 0),
            20_000 + max(-networth_lead, 0),
            10,
            7,
            None,
            1.0,
            "manual_correction",
            NOW,
            "live_game_snapshots:1",
        ),
        odds=OddsGroup(
            "match-1",
            "winner-map-1",
            "winner",
            "map_1",
            NOW,
            (
                OddsOutcome("team_one", "one", 1.8, "open"),
                OddsOutcome("team_two", "two", 2.1, "open"),
            ),
        ),
        rosh=rosh,
        stream=StreamStatus("match-1", True, "raybet", NOW),
        readiness=readiness,
        input_references=(
            InputReference("match", "match-1", NOW),
            InputReference("odds", "winner-map-1", NOW),
            InputReference("draft", "match-1:1:2", NOW),
            InputReference("game_state", "live_game_snapshots:1", NOW),
            InputReference("rosh", "rosh_analyses_v2:4", NOW),
        ),
        as_of=NOW,
    )


def test_four_rules_are_deterministic_and_do_not_manufacture_probability() -> None:
    context = _context()
    odds = OddsValueRule().evaluate(context)
    economy = EconomyTimingRule().evaluate(context)
    draft = DraftScalingRule().evaluate(context)
    rosh = RoshDirectionRule().evaluate(context)

    assert sum(value for _, value in odds.market_probabilities) == pytest.approx(1)
    assert "strategy.model_probability_unavailable" in odds.warnings
    assert economy.direction == "radiant"
    assert draft.direction == "neutral"
    assert draft.warnings == ("draft.scaling_profile_unavailable",)
    assert rosh.direction == "radiant"


def test_aligned_signals_observe_with_market_price_but_no_model_edge() -> None:
    recommendation = StrategyEngine().evaluate(_context())

    assert recommendation.strategy_version == STRATEGY_VERSION
    assert recommendation.action == "observe"
    assert recommendation.recommended_side == "radiant"
    assert recommendation.observed_price == 1.8
    assert recommendation.market_probability is not None
    assert recommendation.model_probability is None
    assert recommendation.minimum_price is None
    assert recommendation.edge is None
    assert "strategy.model_probability_unavailable" in recommendation.warnings
    assert recommendation == StrategyEngine().evaluate(_context())


def test_conflict_avoids_and_missing_side_mapping_never_selects_price() -> None:
    conflict = StrategyEngine().evaluate(_context(rosh_score=-8.7))
    unmapped = StrategyEngine().evaluate(_context(mapped=False))

    assert conflict.action == "avoid"
    assert conflict.recommended_side is None
    assert conflict.risk_level == "high"
    assert unmapped.action == "observe"
    assert unmapped.observed_price is None
    assert "strategy.odds_side_mapping_missing" in unmapped.warnings


def test_readiness_blockers_produce_no_action_with_replayable_hash() -> None:
    context = _context(blockers=("odds.stale",))
    recommendation = StrategyEngine().evaluate(context)

    assert recommendation.action == "no_action"
    assert recommendation.recommended_side is None
    assert "odds.stale" in recommendation.warnings
    assert len(recommendation.context_hash) == 64


class Contexts:
    def __init__(self, context: LiveMatchContext) -> None:
        self.context = context

    def build(
        self, match_id: str, map_number: int, *, as_of: datetime | None = None
    ) -> LiveMatchContext:
        return self.context if as_of is None else replace(self.context, as_of=as_of)


class Recommendations:
    def __init__(self) -> None:
        self.values: list[StrategyRecommendation] = []

    def record(self, recommendation: StrategyRecommendation) -> StrategyRecommendation:
        existing = next(
            (
                value
                for value in self.values
                if value.context_hash == recommendation.context_hash
            ),
            None,
        )
        if existing is not None:
            return existing
        saved = replace(recommendation, recommendation_id=len(self.values) + 1)
        self.values.append(saved)
        return saved

    def latest(
        self, match_id: str, map_number: int, *, as_of: datetime
    ) -> StrategyRecommendation | None:
        return self.values[-1] if self.values else None

    def history(
        self,
        match_id: str,
        map_number: int,
        *,
        as_of: datetime,
        limit: int,
    ) -> tuple[StrategyRecommendation, ...]:
        return tuple(reversed(self.values[-limit:]))


def test_strategy_service_retries_are_idempotent_for_the_same_context() -> None:
    repository = Recommendations()
    service = StrategyService(Contexts(_context()), StrategyEngine(), repository)

    first = service.evaluate("match-1", 1)
    retry = service.evaluate("match-1", 1)

    assert first == retry
    assert first.recommendation_id == 1
    assert len(repository.values) == 1
