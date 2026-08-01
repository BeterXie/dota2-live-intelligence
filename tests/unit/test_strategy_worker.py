from __future__ import annotations

import logging
from datetime import UTC, datetime

import pytest

from app.domain.live_context import InputReference
from app.domain.matches import MatchSummary, StoredMatchDetail
from app.domain.strategy import StrategyRecommendation
from workers.strategy import StrategyWorker, parse_args

NOW = datetime(2026, 8, 1, 17, tzinfo=UTC)


class Matches:
    def list_live_ids(self, *, as_of: datetime, limit: int) -> tuple[str, ...]:
        return ("41", "42", "43")[:limit]

    def get_detail(self, match_id: str, *, as_of: datetime) -> StoredMatchDetail | None:
        return StoredMatchDetail(
            MatchSummary(match_id, None, "A", "B", None, 3, "live", NOW),
            None if match_id == "43" else 1,
        )


class Evaluator:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def evaluate(
        self,
        match_id: str,
        map_number: int,
        *,
        as_of: datetime | None = None,
    ) -> StrategyRecommendation:
        self.calls.append(match_id)
        if match_id == "41":
            raise ValueError("input failure details")
        assert as_of is not None
        return StrategyRecommendation(
            1,
            match_id,
            map_number,
            "live-strategy/1.0.0",
            "no_action",
            None,
            "winner",
            None,
            None,
            None,
            None,
            None,
            0.0,
            "high",
            ("Strategy input readiness is blocked.",),
            ("game_state.accepted_missing",),
            (InputReference("match", match_id, as_of),),
            "c" * 64,
            as_of,
        )


def test_strategy_worker_isolates_matches_and_records_blocked_recommendations(
    caplog: pytest.LogCaptureFixture,
) -> None:
    evaluator = Evaluator()
    caplog.set_level(logging.INFO)

    summary = StrategyWorker(Matches(), evaluator, clock=lambda: NOW).collect_once()

    assert summary.active_matches == 3
    assert summary.evaluated == 1 and summary.no_action == 1
    assert summary.errors == 1 and summary.missing_map == 1
    assert evaluator.calls == ["41", "42"]
    assert "input failure details" not in caplog.text
    assert "strategy.ValueError" in caplog.text


def test_strategy_cli_supports_once_and_explicit_interval() -> None:
    arguments = parse_args(
        ["--once"],
        environ={
            "STRATEGY_POLL_INTERVAL_SECONDS": "7",
            "STRATEGY_MATCH_LIMIT": "25",
        },
    )

    assert arguments.once
    assert arguments.interval == 7
    assert arguments.match_limit == 25
