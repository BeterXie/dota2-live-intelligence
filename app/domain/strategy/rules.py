from __future__ import annotations

from typing import Literal

from app.domain.live_context import LiveMatchContext
from app.domain.strategy.models import RuleSignal


class OddsValueRule:
    name = "odds_value"

    def evaluate(self, context: LiveMatchContext) -> RuleSignal:
        group = context.odds
        if group is None:
            return RuleSignal(
                self.name,
                "neutral",
                0.0,
                ("A complete odds group is unavailable.",),
                ("odds.complete_group_missing",),
            )
        inverse = tuple(1 / outcome.price for outcome in group.outcomes)
        total = sum(inverse)
        probabilities = tuple(
            (outcome.outcome_key, implied / total)
            for outcome, implied in zip(group.outcomes, inverse, strict=True)
        )
        overround = max(0.0, total - 1)
        return RuleSignal(
            self.name,
            "neutral",
            1.0,
            (
                f"Complete {len(group.outcomes)}-outcome {group.market_type} market.",
                f"Market overround is {overround * 100:.2f}%.",
            ),
            ("strategy.model_probability_unavailable",),
            probabilities,
        )


class EconomyTimingRule:
    name = "economy_timing"

    def evaluate(self, context: LiveMatchContext) -> RuleSignal:
        state = context.game_state
        if state is None:
            return RuleSignal(
                self.name,
                "neutral",
                0.0,
                ("Accepted game-state evidence is unavailable.",),
                ("game_state.accepted_missing",),
            )
        threshold = max(1_500, min(8_000, state.game_time_seconds * 4))
        lead = state.networth_lead
        if abs(lead) < threshold:
            return RuleSignal(
                self.name,
                "neutral",
                min(1.0, abs(lead) / threshold),
                (f"Net-worth lead {lead:+d} is inside the {threshold} timing band.",),
            )
        direction: Literal["radiant", "dire"] = "radiant" if lead > 0 else "dire"
        return RuleSignal(
            self.name,
            direction,
            min(1.0, abs(lead) / (threshold * 2)),
            (
                f"{direction.title()} net-worth lead {lead:+d} exceeds the "
                f"{threshold} timing band at {state.game_time_seconds}s.",
            ),
            ("game_state.paused",) if state.is_paused else (),
        )


class DraftScalingRule:
    name = "draft_scaling"

    def evaluate(self, context: LiveMatchContext) -> RuleSignal:
        draft = context.draft
        if draft is None or not draft.is_locked:
            return RuleSignal(
                self.name,
                "neutral",
                0.0,
                ("A locked ten-slot draft is unavailable.",),
                ("draft.locked_missing",),
            )
        player_coverage = sum(slot.player_id is not None for slot in draft.slots)
        return RuleSignal(
            self.name,
            "neutral",
            0.0,
            (
                "Locked draft has complete positions 1-5 for both sides.",
                f"Player identity coverage is {player_coverage}/10.",
            ),
            ("draft.scaling_profile_unavailable",),
        )


class RoshDirectionRule:
    name = "rosh_direction"
    minimum_direction_score = 2.0

    def evaluate(self, context: LiveMatchContext) -> RuleSignal:
        analysis = context.rosh
        if analysis is None or analysis.result.relative_advantage_score is None:
            return RuleSignal(
                self.name,
                "neutral",
                0.0,
                ("R.O.S.H. relative lineup score is unavailable.",),
                ("rosh.analysis_missing",),
            )
        score = analysis.result.relative_advantage_score
        if abs(score) < self.minimum_direction_score:
            return RuleSignal(
                self.name,
                "neutral",
                analysis.result.confidence,
                (f"R.O.S.H. relative score {score:+.1f} is inside the neutral band.",),
            )
        direction: Literal["radiant", "dire"] = "radiant" if score > 0 else "dire"
        return RuleSignal(
            self.name,
            direction,
            min(1.0, abs(score) / 15) * analysis.result.confidence,
            (f"R.O.S.H. relative score {score:+.1f} supports {direction}.",),
            ("rosh.player_adjustment_unavailable",)
            if analysis.result.scoring_mode == "pure"
            else (),
        )
