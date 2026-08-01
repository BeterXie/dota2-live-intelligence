from __future__ import annotations

import argparse
import json
import logging
import os
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from math import isfinite
from typing import Protocol

from app.domain.matches import StoredMatchDetail
from app.domain.strategy import StrategyRecommendation
from app.infrastructure.database import build_engine, create_session_factory
from app.infrastructure.database.repositories import (
    DraftRepository,
    GameStateRepository,
    HealthRepository,
    MatchRepository,
    OddsRepository,
    RoshAnalysisRepository,
    StrategyRecommendationRepository,
    StreamRepository,
    TeamIdentityRepository,
    VisionObservationRepository,
)
from app.infrastructure.database.schema_preflight import run_preflight
from app.services.live_context import LiveMatchContextBuilder
from app.services.strategy import StrategyService
from app.services.strategy_engine import StrategyEngine
from app.settings import SettingsError
from workers.health import WorkerHealthReporter, WorkerLease

logger = logging.getLogger(__name__)


class LiveMatchReader(Protocol):
    def list_live_ids(self, *, as_of: datetime, limit: int) -> tuple[str, ...]: ...

    def get_detail(
        self, match_id: str, *, as_of: datetime
    ) -> StoredMatchDetail | None: ...


class RecommendationEvaluator(Protocol):
    def evaluate(
        self,
        match_id: str,
        map_number: int,
        *,
        as_of: datetime | None = None,
    ) -> StrategyRecommendation: ...


@dataclass(frozen=True, slots=True)
class StrategyCycleSummary:
    active_matches: int = 0
    evaluated: int = 0
    no_action: int = 0
    observe: int = 0
    avoid: int = 0
    consider_bet: int = 0
    missing_map: int = 0
    errors: int = 0


def _log(event: str, **fields: object) -> None:
    logger.info(
        json.dumps(
            {"component": "strategy_worker", "event": event, **fields},
            sort_keys=True,
            separators=(",", ":"),
        )
    )


class StrategyWorker:
    def __init__(
        self,
        matches: LiveMatchReader,
        evaluator: RecommendationEvaluator,
        *,
        match_limit: int = 100,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        if match_limit <= 0:
            raise ValueError("match_limit must be positive")
        self._matches = matches
        self._evaluator = evaluator
        self._match_limit = match_limit
        self._clock = clock or (lambda: datetime.now(UTC))

    def collect_once(self) -> StrategyCycleSummary:
        as_of = self._clock()
        if as_of.utcoffset() is None:
            raise ValueError("Strategy worker clock must be timezone-aware")
        as_of = as_of.astimezone(UTC)
        match_ids = self._matches.list_live_ids(as_of=as_of, limit=self._match_limit)
        counts = {
            "no_action": 0,
            "observe": 0,
            "avoid": 0,
            "consider_bet": 0,
        }
        evaluated = missing_map = errors = 0
        for match_id in match_ids:
            detail = self._matches.get_detail(match_id, as_of=as_of)
            map_number = detail.current_map if detail is not None else None
            if map_number is None or not 1 <= map_number <= 5:
                missing_map += 1
                _log(
                    "match_skipped",
                    raybet_match_id=match_id,
                    error_code="strategy.map_missing",
                    status="degraded",
                )
                continue
            try:
                recommendation = self._evaluator.evaluate(
                    match_id, map_number, as_of=as_of
                )
            except Exception as error:
                errors += 1
                _log(
                    "match_failed",
                    raybet_match_id=match_id,
                    map_number=map_number,
                    error_code=f"strategy.{type(error).__name__}"[:100],
                    status="error",
                )
                continue
            evaluated += 1
            counts[recommendation.action] += 1
            _log(
                "recommendation_recorded",
                raybet_match_id=match_id,
                map_number=map_number,
                recommendation_id=recommendation.recommendation_id,
                action=recommendation.action,
                status="ok",
            )
        summary = StrategyCycleSummary(
            active_matches=len(match_ids),
            evaluated=evaluated,
            no_action=counts["no_action"],
            observe=counts["observe"],
            avoid=counts["avoid"],
            consider_bet=counts["consider_bet"],
            missing_map=missing_map,
            errors=errors,
        )
        _log(
            "cycle_completed",
            **asdict(summary),
            status="degraded" if errors or missing_map else "ok",
        )
        return summary


def _positive_float(value: str) -> float:
    parsed = float(value)
    if parsed <= 0 or not isfinite(parsed):
        raise argparse.ArgumentTypeError("value must be a positive finite number")
    return parsed


def _positive_int(value: str) -> int:
    parsed = int(value)
    if parsed <= 0:
        raise argparse.ArgumentTypeError("value must be positive")
    return parsed


def parse_args(
    argv: Sequence[str] | None = None,
    *,
    environ: Mapping[str, str] | None = None,
) -> argparse.Namespace:
    source = os.environ if environ is None else environ
    parser = argparse.ArgumentParser(
        description="Evaluate persisted causal live contexts"
    )
    parser.add_argument("--once", action="store_true")
    parser.add_argument(
        "--interval",
        type=_positive_float,
        default=_positive_float(source.get("STRATEGY_POLL_INTERVAL_SECONDS", "5")),
    )
    parser.add_argument(
        "--match-limit",
        type=_positive_int,
        default=_positive_int(source.get("STRATEGY_MATCH_LIMIT", "100")),
    )
    return parser.parse_args(argv)


def run(arguments: argparse.Namespace) -> int:
    try:
        engine = build_engine()
    except (SettingsError, ValueError):
        _log(
            "startup_failed",
            error_code="database_configuration_invalid",
            status="error",
        )
        return 2
    lease = WorkerLease.try_acquire(engine, "strategy")
    if lease is None:
        _log("startup_failed", error_code="worker.already_running", status="error")
        engine.dispose()
        return 2
    try:
        report = run_preflight(engine)
        if not report.ready:
            _log(
                "startup_failed",
                error_code="database_preflight_failed",
                failed_checks=[
                    check.code for check in report.checks if check.status == "fail"
                ],
                status="error",
            )
            return 2
        factory = create_session_factory(engine)
        health = WorkerHealthReporter(HealthRepository(factory))
        matches = MatchRepository(factory)
        service = StrategyService(
            LiveMatchContextBuilder(
                matches,
                OddsRepository(factory),
                DraftRepository(factory),
                GameStateRepository(factory),
                VisionObservationRepository(factory),
                StreamRepository(factory),
                TeamIdentityRepository(factory),
                RoshAnalysisRepository(factory),
            ),
            StrategyEngine(),
            StrategyRecommendationRepository(factory),
        )
        worker = StrategyWorker(matches, service, match_limit=arguments.match_limit)
        while True:
            started = time.monotonic()
            summary = worker.collect_once()
            health.record(
                "strategy",
                degraded=summary.errors > 0,
                details=asdict(summary),
            )
            if arguments.once:
                return 1 if summary.errors else 0
            delay = max(0.0, arguments.interval - (time.monotonic() - started))
            time.sleep(delay)
    finally:
        lease.close()
        engine.dispose()


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    return run(parse_args())


if __name__ == "__main__":
    raise SystemExit(main())
