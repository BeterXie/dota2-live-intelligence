"""RayBet match discovery worker; it never fetches odds or runs strategy."""

from __future__ import annotations

import argparse
import json
import logging
import os
import time
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from typing import Protocol

from app.domain.matches import RayBetMatchObservation
from app.infrastructure.database import build_engine, create_session_factory
from app.infrastructure.database.repositories import HealthRepository, MatchRepository
from app.infrastructure.database.schema_preflight import run_preflight
from app.infrastructure.raybet import (
    DEFAULT_RAYBET_BASE_URL,
    OPEN_MATCH_TYPES,
    ExponentialBackoff,
    MatchNormalizationError,
    RayBetClient,
    RayBetClientError,
    RayBetMatchPage,
    normalize_match,
)
from app.infrastructure.raybet.matches import DOTA2_GAME_ID
from app.settings import SettingsError
from workers.health import WorkerHealthReporter, WorkerLease

logger = logging.getLogger(__name__)


class MatchPageClient(Protocol):
    def match_page(self, match_type: int, page: int) -> RayBetMatchPage: ...


class MatchWriter(Protocol):
    def upsert_observation(self, observation: RayBetMatchObservation) -> bool: ...


@dataclass(frozen=True, slots=True)
class CollectionSummary:
    requests: int = 0
    listed: int = 0
    persisted: int = 0
    stale: int = 0
    ignored_non_dota: int = 0
    errors: int = 0
    backoff_skipped: int = 0


def _safe_error_code(error: Exception) -> str:
    if isinstance(error, (RayBetClientError, MatchNormalizationError)):
        return error.error_code
    return f"unexpected_{type(error).__name__}"[:100]


def _safe_match_id(row: object) -> str | None:
    if not isinstance(row, Mapping):
        return None
    value = str(row.get("id") or "")
    return value if value.isdigit() else None


def _explicit_non_dota_game(row: object) -> bool:
    if not isinstance(row, Mapping):
        return False
    value = row.get("game_id")
    if type(value) is int and value > 0:
        return value != DOTA2_GAME_ID
    if isinstance(value, str) and value.isdigit() and int(value) > 0:
        return int(value) != DOTA2_GAME_ID
    return False


def _log(event: str, **fields: object) -> None:
    logger.info(
        json.dumps(
            {"component": "raybet_match_collector", "event": event, **fields},
            sort_keys=True,
            separators=(",", ":"),
        )
    )


class RayBetMatchCollector:
    def __init__(
        self,
        client: MatchPageClient,
        repository: MatchWriter,
        *,
        max_pages: int = 10,
        backoff: ExponentialBackoff | None = None,
    ) -> None:
        if max_pages <= 0:
            raise ValueError("max_pages must be positive")
        self._client = client
        self._repository = repository
        self._max_pages = max_pages
        self._backoff = backoff or ExponentialBackoff()

    def collect_once(self) -> CollectionSummary:
        requests = listed = persisted = stale = ignored_non_dota = errors = 0
        backoff_skipped = 0
        seen: set[str] = set()
        for match_type in OPEN_MATCH_TYPES:
            for page_number in range(1, self._max_pages + 1):
                request_key = f"match:{match_type}:{page_number}"
                if self._backoff.blocked(request_key):
                    backoff_skipped += 1
                    _log(
                        "request_backoff",
                        match_type=match_type,
                        page=page_number,
                        retry_in_seconds=round(
                            self._backoff.retry_in_seconds(request_key), 3
                        ),
                        status="skipped",
                    )
                    break
                try:
                    result = self._client.match_page(match_type, page_number)
                    requests += 1
                    self._backoff.record_success(request_key)
                except Exception as error:
                    requests += 1
                    errors += 1
                    self._backoff.record_failure(request_key, error)
                    _log(
                        "request_failed",
                        match_type=match_type,
                        page=page_number,
                        error_code=_safe_error_code(error),
                        status="error",
                    )
                    break
                if not result.rows:
                    break
                listed += len(result.rows)
                for row in result.rows:
                    if _explicit_non_dota_game(row):
                        ignored_non_dota += 1
                        continue
                    match_id = _safe_match_id(row)
                    if match_id is not None and match_id in seen:
                        continue
                    try:
                        observation = normalize_match(
                            row,
                            match_type=match_type,
                            observed_at=result.received_at,
                        )
                        changed = self._repository.upsert_observation(observation)
                    except Exception as error:
                        errors += 1
                        _log(
                            "match_failed",
                            raybet_match_id=match_id,
                            error_code=_safe_error_code(error),
                            status="error",
                        )
                        continue
                    seen.add(observation.raybet_match_id)
                    if changed:
                        persisted += 1
                    else:
                        stale += 1
        summary = CollectionSummary(
            requests=requests,
            listed=listed,
            persisted=persisted,
            stale=stale,
            ignored_non_dota=ignored_non_dota,
            errors=errors,
            backoff_skipped=backoff_skipped,
        )
        _log(
            "cycle_completed",
            **asdict(summary),
            status="degraded" if errors or backoff_skipped else "ok",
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
    parser = argparse.ArgumentParser(description="Collect RayBet Dota 2 matches")
    parser.add_argument("--once", action="store_true")
    parser.add_argument(
        "--interval",
        type=_positive_float,
        default=_positive_float(source.get("COLLECTOR_MATCH_INTERVAL_SECONDS", "30")),
        help="seconds between match-list collection cycles",
    )
    parser.add_argument(
        "--timeout",
        type=_positive_float,
        default=_positive_float(source.get("RAYBET_REQUEST_TIMEOUT_SECONDS", "10")),
    )
    parser.add_argument(
        "--max-pages",
        type=_positive_int,
        default=_positive_int(source.get("RAYBET_MATCH_MAX_PAGES", "10")),
    )
    parser.add_argument(
        "--base-url",
        default=source.get("RAYBET_BASE_URL", DEFAULT_RAYBET_BASE_URL),
    )
    parser.add_argument(
        "--backoff-initial",
        type=_positive_float,
        default=3.0,
    )
    parser.add_argument(
        "--backoff-max",
        type=_positive_float,
        default=300.0,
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
    lease = WorkerLease.try_acquire(engine, "raybet_match_collector")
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
        repository = MatchRepository(factory)
        health = WorkerHealthReporter(HealthRepository(factory))
        backoff = ExponentialBackoff(
            initial_seconds=arguments.backoff_initial,
            maximum_seconds=arguments.backoff_max,
        )
        with RayBetClient(
            base_url=arguments.base_url,
            timeout_seconds=arguments.timeout,
        ) as client:
            collector = RayBetMatchCollector(
                client,
                repository,
                max_pages=arguments.max_pages,
                backoff=backoff,
            )
            while True:
                started = time.monotonic()
                summary = collector.collect_once()
                health.record(
                    "raybet_match_collector",
                    degraded=summary.errors > 0 or summary.backoff_skipped > 0,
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
