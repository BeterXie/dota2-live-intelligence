"""RayBet live-odds worker; it persists complete groups and triggers nothing."""

from __future__ import annotations

import argparse
import json
import logging
import os
import time
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Literal, Protocol

from app.domain.odds import CollectedOddsGroup
from app.infrastructure.database import build_engine, create_session_factory
from app.infrastructure.database.repositories import (
    HealthRepository,
    MatchRepository,
    OddsRepository,
    PrematchOddsRepository,
)
from app.infrastructure.database.schema_preflight import run_preflight
from app.infrastructure.raybet import (
    DEFAULT_RAYBET_BASE_URL,
    ExponentialBackoff,
    OddsNormalizationError,
    RayBetClient,
    RayBetClientError,
    RayBetOddsResponse,
    normalize_odds_response,
)
from app.settings import SettingsError
from workers.health import WorkerHealthReporter, WorkerLease

logger = logging.getLogger(__name__)


class OddsClient(Protocol):
    def match_odds(self, match_id: str) -> RayBetOddsResponse: ...


class PhaseMatchReader(Protocol):
    def list_phase_ids(
        self,
        *,
        phase: Literal["prematch", "live"],
        as_of: datetime,
        limit: int,
    ) -> tuple[str, ...]: ...


class OddsWriter(Protocol):
    def insert_complete_group(self, group: CollectedOddsGroup) -> int: ...


@dataclass(frozen=True, slots=True)
class OddsCollectionSummary:
    active_matches: int = 0
    requests: int = 0
    complete_groups: int = 0
    snapshots: int = 0
    unchanged_groups: int = 0
    incomplete_matches: int = 0
    errors: int = 0
    backoff_skipped: int = 0
    latest_observed_at: str | None = None


def _safe_error_code(error: Exception) -> str:
    if isinstance(error, (RayBetClientError, OddsNormalizationError)):
        return error.error_code
    return f"unexpected_{type(error).__name__}"[:100]


def _log(event: str, **fields: object) -> None:
    logger.info(
        json.dumps(
            {"component": "raybet_odds_collector", "event": event, **fields},
            sort_keys=True,
            separators=(",", ":"),
        )
    )


class RayBetOddsCollector:
    def __init__(
        self,
        client: OddsClient,
        matches: PhaseMatchReader,
        odds: OddsWriter,
        *,
        phase: Literal["prematch", "live"],
        match_limit: int = 100,
        backoff: ExponentialBackoff | None = None,
    ) -> None:
        if match_limit <= 0:
            raise ValueError("match_limit must be positive")
        self._client = client
        self._matches = matches
        self._odds = odds
        self._phase = phase
        self._match_limit = match_limit
        self._backoff = backoff or ExponentialBackoff()

    def collect_once(self) -> OddsCollectionSummary:
        cycle_at = datetime.now(UTC)
        match_ids = self._matches.list_phase_ids(
            phase=self._phase, as_of=cycle_at, limit=self._match_limit
        )
        requests = groups = snapshots = unchanged = incomplete = errors = skipped = 0
        latest_observed_at: datetime | None = None
        for match_id in match_ids:
            request_key = f"odds:{self._phase}:{match_id}"
            if self._backoff.blocked(request_key):
                skipped += 1
                _log(
                    "request_backoff",
                    raybet_match_id=match_id,
                    phase=self._phase,
                    retry_in_seconds=round(
                        self._backoff.retry_in_seconds(request_key), 3
                    ),
                    status="skipped",
                )
                continue
            requests += 1
            try:
                response = self._client.match_odds(match_id)
                if response.result is None:
                    self._backoff.record_success(request_key)
                    incomplete += 1
                    _log(
                        "odds_unavailable",
                        raybet_match_id=match_id,
                        phase=self._phase,
                        observed_at=response.received_at.isoformat(),
                        status="unavailable",
                    )
                    continue
                normalized = normalize_odds_response(
                    response.result,
                    expected_match_id=match_id,
                    observed_at=response.received_at,
                )
                self._backoff.record_success(request_key)
                if not normalized:
                    incomplete += 1
                    _log(
                        "complete_group_missing",
                        raybet_match_id=match_id,
                        phase=self._phase,
                        observed_at=response.received_at.isoformat(),
                        status="degraded",
                    )
                    continue
                for group in normalized:
                    inserted = self._odds.insert_complete_group(group)
                    groups += 1
                    snapshots += inserted
                    unchanged += int(inserted == 0)
                latest_observed_at = max(
                    latest_observed_at or response.received_at,
                    response.received_at,
                )
            except Exception as error:
                errors += 1
                self._backoff.record_failure(request_key, error)
                _log(
                    "match_failed",
                    raybet_match_id=match_id,
                    phase=self._phase,
                    error_code=_safe_error_code(error),
                    status="error",
                )
        summary = OddsCollectionSummary(
            active_matches=len(match_ids),
            requests=requests,
            complete_groups=groups,
            snapshots=snapshots,
            unchanged_groups=unchanged,
            incomplete_matches=incomplete,
            errors=errors,
            backoff_skipped=skipped,
            latest_observed_at=(
                latest_observed_at.isoformat()
                if latest_observed_at is not None
                else None
            ),
        )
        _log(
            "cycle_completed",
            phase=self._phase,
            **asdict(summary),
            status="degraded" if errors or skipped or incomplete else "ok",
        )
        return summary


def _positive_float(value: str) -> float:
    parsed = float(value)
    if parsed <= 0:
        raise argparse.ArgumentTypeError("value must be positive")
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
    parser = argparse.ArgumentParser(description="Collect complete RayBet live odds")
    parser.add_argument("--once", action="store_true")
    parser.add_argument(
        "--interval",
        type=_positive_float,
        default=_positive_float(source.get("COLLECTOR_LIVE_INTERVAL_SECONDS", "8")),
        help="seconds between live odds collection cycles",
    )
    parser.add_argument(
        "--prematch-interval",
        type=_positive_float,
        default=_positive_float(
            source.get("COLLECTOR_PREMATCH_INTERVAL_SECONDS", "60")
        ),
        help="seconds between pre-match odds collection cycles",
    )
    parser.add_argument(
        "--timeout",
        type=_positive_float,
        default=_positive_float(source.get("RAYBET_REQUEST_TIMEOUT_SECONDS", "10")),
    )
    parser.add_argument(
        "--match-limit",
        type=_positive_int,
        default=_positive_int(source.get("RAYBET_ODDS_MATCH_LIMIT", "100")),
    )
    parser.add_argument(
        "--base-url",
        default=source.get("RAYBET_BASE_URL", DEFAULT_RAYBET_BASE_URL),
    )
    parser.add_argument("--backoff-initial", type=_positive_float, default=3.0)
    parser.add_argument("--backoff-max", type=_positive_float, default=300.0)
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
    lease = WorkerLease.try_acquire(engine, "raybet_odds_collector")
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
        live_backoff = ExponentialBackoff(
            initial_seconds=arguments.backoff_initial,
            maximum_seconds=arguments.backoff_max,
        )
        prematch_backoff = ExponentialBackoff(
            initial_seconds=arguments.backoff_initial,
            maximum_seconds=arguments.backoff_max,
        )
        with RayBetClient(
            base_url=arguments.base_url,
            timeout_seconds=arguments.timeout,
        ) as client:
            live_collector = RayBetOddsCollector(
                client,
                matches,
                OddsRepository(factory),
                phase="live",
                match_limit=arguments.match_limit,
                backoff=live_backoff,
            )
            prematch_collector = RayBetOddsCollector(
                client,
                matches,
                PrematchOddsRepository(factory),
                phase="prematch",
                match_limit=arguments.match_limit,
                backoff=prematch_backoff,
            )
            next_prematch = 0.0
            while True:
                started = time.monotonic()
                live_summary = live_collector.collect_once()
                prematch_summary = OddsCollectionSummary()
                if arguments.once or started >= next_prematch:
                    prematch_summary = prematch_collector.collect_once()
                    next_prematch = started + arguments.prematch_interval
                total_errors = live_summary.errors + prematch_summary.errors
                total_backoff = (
                    live_summary.backoff_skipped
                    + prematch_summary.backoff_skipped
                )
                health.record(
                    "raybet_odds_collector",
                    degraded=total_errors > 0 or total_backoff > 0,
                    details={
                        "live_matches": live_summary.active_matches,
                        "prematch_matches": prematch_summary.active_matches,
                        "live_snapshots": live_summary.snapshots,
                        "prematch_snapshots": prematch_summary.snapshots,
                        "errors": total_errors,
                        "backoff_skipped": total_backoff,
                    },
                )
                if arguments.once:
                    return 1 if total_errors else 0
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
