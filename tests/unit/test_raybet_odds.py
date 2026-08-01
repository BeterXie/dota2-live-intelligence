from __future__ import annotations

from datetime import UTC, datetime

from app.infrastructure.raybet.odds import normalize_odds_response

OBSERVED_AT = datetime(2026, 8, 1, 12, 0, tzinfo=UTC)


def _result() -> dict[str, object]:
    return {
        "id": "1001",
        "game_id": 151,
        "team": [
            {"team_id": 11, "pos": 1, "team_name": "One"},
            {"team_id": 22, "pos": 2, "team_name": "Two"},
        ],
        "odds": [
            {
                "odds_id": "winner-one",
                "odds_group_id": "winner-map-1",
                "team_id": 11,
                "match_stage": "r1",
                "group_short_name": "Winner",
                "tag": "win",
                "odds": "1.80",
                "status": 1,
                "last_update": "2026-08-01 20:00:00",
                "authorization": "must-not-survive",
            },
            {
                "odds_id": "winner-two",
                "odds_group_id": "winner-map-1",
                "team_id": 22,
                "match_stage": "r1",
                "group_short_name": "Winner",
                "tag": "win",
                "odds": "2.10",
                "status": 1,
                "last_update": "2026-08-01T12:00:01Z",
            },
            {
                "odds_id": "incomplete-over",
                "odds_group_id": "total-map-1",
                "match_stage": "r1",
                "group_short_name": "Total Kills",
                "tag": "ou",
                "value": "Over 45.5",
                "odds": 1.9,
            },
        ],
        "cookie": "must-not-survive",
    }


def test_normalize_odds_keeps_only_complete_supported_groups_and_source_time() -> None:
    groups = normalize_odds_response(
        _result(), expected_match_id="1001", observed_at=OBSERVED_AT
    )

    assert len(groups) == 1
    group = groups[0]
    assert group.odds_group_id == "winner-map-1"
    assert group.market_type == "winner"
    assert group.period == "map_1"
    assert [outcome.outcome_key for outcome in group.outcomes] == [
        "team_one",
        "team_two",
    ]
    assert group.outcomes[0].source_observed_at == datetime(
        2026, 8, 1, 12, 0, tzinfo=UTC
    )
    assert group.outcomes[1].source_observed_at == datetime(
        2026, 8, 1, 12, 0, 1, tzinfo=UTC
    )


def test_duplicate_outcome_invalidates_the_whole_group() -> None:
    result = _result()
    odds = result["odds"]
    assert isinstance(odds, list)
    odds.append(dict(odds[0]))

    assert not normalize_odds_response(
        result, expected_match_id="1001", observed_at=OBSERVED_AT
    )
