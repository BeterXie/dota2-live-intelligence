from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from typing import Literal, Protocol

from app.domain.live_context import LiveMatchContext
from app.domain.strategy import (
    DraftScalingRule,
    EconomyTimingRule,
    OddsValueRule,
    RoshDirectionRule,
    RuleSignal,
    StrategyRecommendation,
)
from app.domain.strategy.models import StrategyAction, StrategySide

STRATEGY_VERSION = "live-strategy/1.0.0"


class StrategyRule(Protocol):
    name: str

    def evaluate(self, context: LiveMatchContext) -> RuleSignal: ...


class StrategyEngine:
    def __init__(self, rules: Sequence[StrategyRule] | None = None) -> None:
        self._rules = (
            tuple(rules)
            if rules is not None
            else (
                OddsValueRule(),
                EconomyTimingRule(),
                DraftScalingRule(),
                RoshDirectionRule(),
            )
        )

    def evaluate(self, context: LiveMatchContext) -> StrategyRecommendation:
        signals = tuple(rule.evaluate(context) for rule in self._rules)
        directions = {
            signal.direction for signal in signals if signal.direction != "neutral"
        }
        blockers = context.readiness.blockers
        action: StrategyAction
        side: StrategySide | None
        risk: Literal["low", "medium", "high"]
        if blockers:
            action = "no_action"
            side = None
            risk = "high"
            headline = "Strategy input readiness is blocked."
        elif len(directions) > 1:
            action = "avoid"
            side = None
            risk = "high"
            headline = "Directional rules conflict; avoid acting on this context."
        elif directions:
            action = "observe"
            side = next(iter(directions))
            risk = "medium"
            headline = f"Signals support {side}, but no calibrated value edge exists."
        else:
            action = "no_action"
            side = None
            risk = "low"
            headline = "No directional strategy signal is strong enough."

        reasons = (
            headline,
            *(reason for signal in signals for reason in signal.reasons),
        )
        warnings = _unique(
            (
                *blockers,
                *(warning for signal in signals for warning in signal.warnings),
            )
        )
        observed_price = market_probability = None
        market_type = context.odds.market_type if context.odds is not None else None
        if side is not None:
            outcome_key = _outcome_key_for_side(context, side)
            if outcome_key is None:
                warnings = _unique((*warnings, "strategy.odds_side_mapping_missing"))
            elif context.odds is not None:
                outcome = next(
                    (
                        item
                        for item in context.odds.outcomes
                        if item.outcome_key == outcome_key
                    ),
                    None,
                )
                if outcome is not None:
                    observed_price = outcome.price
                    probabilities = dict(
                        next(
                            signal.market_probabilities
                            for signal in signals
                            if signal.rule == "odds_value"
                        )
                    )
                    market_probability = probabilities.get(outcome_key)
        directional_strengths = tuple(
            signal.strength for signal in signals if signal.direction != "neutral"
        )
        confidence = (
            sum(directional_strengths) / len(directional_strengths)
            if directional_strengths
            else 0.0
        )
        return StrategyRecommendation(
            recommendation_id=None,
            raybet_match_id=context.match.raybet_match_id,
            map_number=context.map_number,
            strategy_version=STRATEGY_VERSION,
            action=action,
            recommended_side=side,
            market_type=market_type,
            minimum_price=None,
            observed_price=observed_price,
            model_probability=None,
            market_probability=market_probability,
            edge=None,
            confidence=confidence,
            risk_level=risk,
            reasons=reasons,
            warnings=warnings,
            context_references=context.input_references,
            context_hash=_context_hash(context),
            decided_at=context.as_of,
        )


def _outcome_key_for_side(context: LiveMatchContext, side: str) -> str | None:
    draft = context.draft
    odds = context.odds
    if draft is None or odds is None:
        return None
    team_ids = {
        slot.canonical_team_id for slot in draft.slots if slot.side == side
    }
    if len(team_ids) != 1:
        return None
    team_id = next(iter(team_ids))
    if context.teams is None:
        return None
    outcome_side = (
        "team_one"
        if team_id == context.teams.team_one.canonical_team_id
        else "team_two"
        if team_id == context.teams.team_two.canonical_team_id
        else None
    )
    if outcome_side is None:
        return None
    matches = [
        outcome.outcome_key for outcome in odds.outcomes if outcome.side == outcome_side
    ]
    return matches[0] if len(matches) == 1 else None


def _context_hash(context: LiveMatchContext) -> str:
    payload = {
        "match_id": context.match.raybet_match_id,
        "map_number": context.map_number,
        "references": [
            {
                "type": reference.input_type,
                "id": reference.identifier,
                "observed_at": reference.observed_at.isoformat(),
            }
            for reference in context.input_references
        ],
        "blockers": list(context.readiness.blockers),
    }
    encoded = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _unique(values: Sequence[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(values))
