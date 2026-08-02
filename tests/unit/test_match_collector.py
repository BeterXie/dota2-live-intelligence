from __future__ import annotations

import logging
from datetime import UTC, datetime

import pytest

from app.domain.matches import RayBetMatchObservation
from app.infrastructure.raybet import (
    ExponentialBackoff,
    RayBetClientError,
    RayBetMatchPage,
)
from workers.match_collector import RayBetMatchCollector, parse_args

NOW = datetime(2026, 8, 1, 12, 0, tzinfo=UTC)


def _row(match_id: str) -> dict[str, object]:
    return {
        "id": match_id,
        "game_id": 151,
        "tournament_name": "Cup",
        "start_time": "2026-08-01T13:00:00Z",
        "round": "bo3",
        "status": 2,
        "team": [
            {"team_id": 1, "pos": 1, "team_name": "One"},
            {"team_id": 2, "pos": 2, "team_name": "Two"},
        ],
        "token": "do-not-log-this-token",
        "live_url": "https://example.test/live.m3u8?sig=do-not-log-this-sig",
    }


class Client:
    def match_page(self, match_type: int, page: int) -> RayBetMatchPage:
        if match_type == 3:
            raise RayBetClientError("raybet_http_error", retryable=True)
        if page > 1:
            return RayBetMatchPage((), NOW)
        if match_type == 1:
            non_dota = _row("1999")
            non_dota["game_id"] = 999
            return RayBetMatchPage(
                (_row("1001"), non_dota, {"id": "invalid"}), NOW
            )
        return RayBetMatchPage((_row("1002"),), NOW)


class Repository:
    def __init__(self) -> None:
        self.observations: list[RayBetMatchObservation] = []

    def upsert_observation(self, observation: RayBetMatchObservation) -> bool:
        self.observations.append(observation)
        return True


def test_collection_isolates_request_and_match_errors_without_secret_logs(
    caplog: pytest.LogCaptureFixture,
) -> None:
    repository = Repository()
    with caplog.at_level(logging.INFO):
        summary = RayBetMatchCollector(Client(), repository).collect_once()

    assert [row.raybet_match_id for row in repository.observations] == ["1001", "1002"]
    assert summary.persisted == 2
    assert summary.ignored_non_dota == 1
    assert summary.errors == 2
    logs = caplog.text
    assert "do-not-log-this-token" not in logs
    assert "do-not-log-this-sig" not in logs
    assert "raybet_http_error" in logs
    assert "raybet_match_id_invalid" in logs


def test_backoff_is_exponential_bounded_and_success_clears() -> None:
    clock = [10.0]
    backoff = ExponentialBackoff(
        initial_seconds=3.0, maximum_seconds=10.0, clock=lambda: clock[0]
    )
    error = RayBetClientError("raybet_transport_error", retryable=True)

    assert backoff.record_failure("request", error)
    assert backoff.retry_in_seconds("request") == 3.0
    clock[0] += 3.0
    assert backoff.record_failure("request", error)
    assert backoff.retry_in_seconds("request") == 6.0
    clock[0] += 6.0
    assert backoff.record_failure("request", error)
    assert backoff.retry_in_seconds("request") == 10.0
    backoff.record_success("request")
    assert not backoff.blocked("request")


def test_cli_supports_once_and_explicit_interval() -> None:
    arguments = parse_args(["--once", "--interval", "12.5"], environ={})

    assert arguments.once
    assert arguments.interval == 12.5
