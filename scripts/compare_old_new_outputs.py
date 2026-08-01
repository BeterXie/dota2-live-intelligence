from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from datetime import UTC, datetime

from app.infrastructure.database import build_engine, create_session_factory
from app.infrastructure.database.repositories import (
    DraftRepository,
    GameStateRepository,
    MatchRepository,
    OddsRepository,
    PostmatchRepository,
    RoshAnalysisRepository,
    StrategyRecommendationRepository,
    StreamRepository,
    TeamIdentityRepository,
    VisionObservationRepository,
)
from app.infrastructure.database.schema_preflight import assert_runtime_schema
from app.services.live_context import LiveMatchContextBuilder


def _aware_datetime(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.utcoffset() is None:
        raise argparse.ArgumentTypeError("as-of must be timezone-aware")
    return parsed.astimezone(UTC)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Compare reused legacy observations with the DLI causal projection"
    )
    parser.add_argument("--match-id", required=True)
    parser.add_argument("--map-number", required=True, type=int, choices=range(1, 6))
    parser.add_argument("--as-of", required=True, type=_aware_datetime)
    return parser.parse_args(argv)


def run(arguments: argparse.Namespace) -> int:
    engine = build_engine()
    try:
        assert_runtime_schema(engine)
        factory = create_session_factory(engine)
        matches = MatchRepository(factory)
        odds = OddsRepository(factory)
        drafts = DraftRepository(factory)
        game_states = GameStateRepository(factory)
        vision = VisionObservationRepository(factory)
        streams = StreamRepository(factory)
        rosh = RoshAnalysisRepository(factory)
        context = LiveMatchContextBuilder(
            matches,
            odds,
            drafts,
            game_states,
            vision,
            streams,
            TeamIdentityRepository(factory),
            rosh,
        ).build(arguments.match_id, arguments.map_number, as_of=arguments.as_of)
        recommendation = StrategyRecommendationRepository(factory).latest(
            arguments.match_id, arguments.map_number, as_of=arguments.as_of
        )
        result = PostmatchRepository(factory).latest(
            arguments.match_id, arguments.map_number
        )
        payload = {
            "match_id": arguments.match_id,
            "map_number": arguments.map_number,
            "as_of": arguments.as_of.isoformat(),
            "legacy_reused_projection": {
                "draft_version": context.draft.version if context.draft else None,
                "game_state_source": context.game_state.source
                if context.game_state
                else None,
                "odds_group_id": context.odds.odds_group_id if context.odds else None,
                "rosh_advantage_side": context.rosh.result.advantage_side
                if context.rosh
                else None,
            },
            "dli_projection": {
                "blockers": list(context.readiness.blockers),
                "input_references": [
                    {
                        "type": reference.input_type,
                        "id": reference.identifier,
                        "observed_at": reference.observed_at.isoformat(),
                    }
                    for reference in context.input_references
                ],
                "strategy_action": recommendation.action
                if recommendation is not None
                else None,
                "strategy_side": recommendation.recommended_side
                if recommendation is not None
                else None,
                "postmatch_status": result.status if result is not None else None,
            },
        }
        print(json.dumps(payload, sort_keys=True, separators=(",", ":")))
        return 0
    finally:
        engine.dispose()


def main() -> int:
    return run(parse_args())


if __name__ == "__main__":
    raise SystemExit(main())
