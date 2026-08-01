from __future__ import annotations

import logging
from datetime import UTC, datetime

import pytest

from app.domain.odds import CollectedOddsGroup
from app.infrastructure.raybet import RayBetClientError, RayBetOddsResponse
from workers.odds_collector import RayBetOddsCollector, parse_args

NOW = datetime(2026, 8, 1, 12, 0, tzinfo=UTC)


def _result(match_id: str) -> dict[str, object]:
    return {
        "id": match_id,
        "game_id": 151,
        "team": [
            {"team_id": 1, "pos": 1},
            {"team_id": 2, "pos": 2},
        ],
        "odds": [
            {
                "odds_id": f"{match_id}-one",
                "odds_group_id": f"{match_id}-group",
                "team_id": 1,
                "match_stage": "r1",
                "group_short_name": "Winner",
                "tag": "win",
                "odds": 1.8,
                "token": "do-not-log-token",
            },
            {
                "odds_id": f"{match_id}-two",
                "odds_group_id": f"{match_id}-group",
                "team_id": 2,
                "match_stage": "r1",
                "group_short_name": "Winner",
                "tag": "win",
                "odds": 2.1,
            },
        ],
    }


class Matches:
    def list_phase_ids(
        self, *, phase: str, as_of: datetime, limit: int
    ) -> tuple[str, ...]:
        assert phase == "live"
        assert as_of.utcoffset() is not None
        assert limit == 100
        return "1001", "1002", "1003"


class Client:
    def match_odds(self, match_id: str) -> RayBetOddsResponse:
        if match_id == "1001":
            raise RayBetClientError("raybet_transport_error", retryable=True)
        if match_id == "1002":
            return RayBetOddsResponse(None, NOW)
        return RayBetOddsResponse(_result(match_id), NOW)


class Writer:
    def __init__(self) -> None:
        self.groups: list[CollectedOddsGroup] = []

    def insert_complete_group(self, group: CollectedOddsGroup) -> int:
        self.groups.append(group)
        return len(group.outcomes)


def test_odds_collection_isolates_matches_and_logs_no_payload(
    caplog: pytest.LogCaptureFixture,
) -> None:
    writer = Writer()
    with caplog.at_level(logging.INFO):
        summary = RayBetOddsCollector(
            Client(), Matches(), writer, phase="live"
        ).collect_once()

    assert summary.active_matches == 3
    assert summary.complete_groups == 1
    assert summary.snapshots == 2
    assert summary.incomplete_matches == 1
    assert summary.errors == 1
    assert writer.groups[0].raybet_match_id == "1003"
    assert "do-not-log-token" not in caplog.text
    assert "raybet_transport_error" in caplog.text


def test_odds_cli_supports_once_and_live_interval() -> None:
    arguments = parse_args(["--once", "--interval", "5"], environ={})

    assert arguments.once
    assert arguments.interval == 5.0
    assert arguments.prematch_interval == 60.0
