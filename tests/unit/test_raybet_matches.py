from __future__ import annotations

from datetime import UTC, datetime

import pytest

from app.infrastructure.raybet.matches import (
    MatchNormalizationError,
    normalize_match,
)

OBSERVED_AT = datetime(2026, 8, 1, 12, 0, tzinfo=UTC)


def _row() -> dict[str, object]:
    return {
        "id": "1001",
        "game_id": 151,
        "tournament_name": "  Test   Cup  ",
        "start_time": "2026-08-01 20:30:00",
        "round": "bo3",
        "status": 2,
        "match_stage": "r2",
        "team": [
            {"team_id": 22, "pos": 2, "team_name": "Dire"},
            {"team_id": 11, "pos": 1, "team_name": "Radiant"},
        ],
        "authorization": "must-not-survive",
        "live_url": "https://stream.example/live.m3u8?token=secret",
    }


def test_normalize_match_uses_exact_team_order_and_utc_schedule() -> None:
    observation = normalize_match(
        _row(), match_type=1, observed_at=OBSERVED_AT
    )

    assert observation.raybet_match_id == "1001"
    assert (observation.team_one, observation.team_two) == ("Radiant", "Dire")
    assert (
        observation.raybet_team_one_id,
        observation.raybet_team_two_id,
    ) == (11, 22)
    assert observation.phase == "live"
    assert observation.tournament == "Test Cup"
    assert observation.scheduled_at == datetime(2026, 8, 1, 12, 30, tzinfo=UTC)
    assert observation.best_of == 3
    assert observation.current_map == 2
    assert observation.status == "2"


@pytest.mark.parametrize(
    ("change", "error_code"),
    [
        ({"id": "not-numeric"}, "raybet_match_id_invalid"),
        ({"game_id": 570}, "raybet_game_id_invalid"),
        ({"match_short_name": "Outright"}, "raybet_head_to_head_required"),
        (
            {
                "team": [
                    {"pos": 1, "team_name": "Same"},
                    {"pos": 2, "team_name": "same"},
                ]
            },
            "raybet_team_identity_conflict",
        ),
        ({"current_map": 4}, "raybet_current_map_invalid"),
    ],
)
def test_normalize_match_fails_closed(
    change: dict[str, object], error_code: str
) -> None:
    row = _row()
    row.update(change)

    with pytest.raises(MatchNormalizationError) as raised:
        normalize_match(row, match_type=1, observed_at=OBSERVED_AT)

    assert raised.value.error_code == error_code
